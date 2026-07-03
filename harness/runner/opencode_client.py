"""Async client for the opencode server API.

=====================================================================
ASSUMPTIONS / TODO (verify against a live opencode server before prod)
=====================================================================
Coded against https://opencode.ai/docs/server/ and the SDK type defs
(packages/sdk/js/src/gen/types.gen.ts). Endpoints used:

  POST /session                      -> create session, returns {id, ...}
  POST /session/:id/message          -> send prompt, await full assistant
                                        reply (blocking). Body:
                                        {model, agent?, parts:[{type:"text",
                                         text:...}]}
  GET  /event                        -> SSE bus. Events used:
        message.part.updated  -> {properties:{part:{type:"text",text,
                                   messageID,sessionID}, delta?}}
        session.idle          -> {properties:{sessionID}} (turn finished)

Open assumptions:
  * `model` in the message body is the "provider/model" ref (config.model_ref).
    If opencode expects split {providerID, modelID}, adjust _message_body().
  * Text streaming read from `part.text` (full snapshot). `delta` is used if
    present, else we diff against the last snapshot for this part.
  * session.idle with matching sessionID marks end-of-turn. If your build
    emits a different terminal event, adjust _is_idle().
  * SSE payloads are JSON objects on `data:` lines; `type` is the event kind
    (falls back to a top-level "type" or "properties" wrapper).
=====================================================================
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import AsyncIterator, Callable

import httpx


class OpencodeError(RuntimeError):
    """opencode API returned an error or behaved unexpectedly."""


@dataclass
class StreamChunk:
    """A text delta relayed from a running session."""

    text: str
    session_id: str


class OpencodeClient:
    """Thin async wrapper over the opencode HTTP/SSE API."""

    def __init__(self, base_url: str, model_ref: str, *, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_ref = model_ref
        self._timeout = timeout

    # --- sessions -----------------------------------------------------
    async def create_session(self, title: str | None = None) -> str:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self.base_url}/session",
                json={"title": title} if title else {},
            )
            self._raise_for_status(resp, "create_session")
            data = resp.json()
        sid = data.get("id")
        if not sid:
            raise OpencodeError(f"create_session: no id in response: {data}")
        return sid

    async def delete_session(self, session_id: str) -> None:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.delete(f"{self.base_url}/session/{session_id}")
            # 404 is fine — already gone.
            if resp.status_code not in (200, 204, 404):
                self._raise_for_status(resp, "delete_session")

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.base_url}/global/health")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    # --- prompting ----------------------------------------------------
    def _message_body(self, prompt: str, agent: str | None) -> dict:
        provider_id, _, model_id = self.model_ref.partition("/")
        body: dict = {
            "model": {"providerID": provider_id, "modelID": model_id},
            "parts": [{"type": "text", "text": prompt}],
        }
        if agent:
            body["agent"] = agent
        return body

    async def send_prompt(
        self, session_id: str, prompt: str, *, agent: str | None = None
    ) -> str:
        """Send a prompt and block until the assistant reply completes.

        Returns the concatenated assistant text. Use this when live streaming
        is not needed; the harness pairs it with `stream_events` when it is.
        """
        async with httpx.AsyncClient(timeout=None) as client:
            resp = await client.post(
                f"{self.base_url}/session/{session_id}/message",
                json=self._message_body(prompt, agent),
            )
            self._raise_for_status(resp, "send_prompt")
            data = resp.json()
        return self._extract_text(data)

    async def send_prompt_async(
        self, session_id: str, prompt: str, *, agent: str | None = None
    ) -> None:
        """Fire a prompt without waiting (204). Pair with `stream_events`."""
        async with httpx.AsyncClient(timeout=None) as client:
            resp = await client.post(
                f"{self.base_url}/session/{session_id}/prompt_async",
                json=self._message_body(prompt, agent),
            )
            if resp.status_code not in (200, 202, 204):
                self._raise_for_status(resp, "send_prompt_async")

    # --- event stream -------------------------------------------------
    async def stream_events(
        self,
        session_id: str,
        *,
        on_text: Callable[[StreamChunk], None] | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """Yield text chunks for `session_id` until the session goes idle.

        Reads the global /event SSE bus, filters to this session, converts
        part updates into text deltas, and stops on session.idle.
        """
        last_snapshot: dict[str, str] = {}  # partID -> last full text
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("GET", f"{self.base_url}/event") as resp:
                self._raise_for_status(resp, "stream_events")
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[len("data:") :].strip()
                    if not raw:
                        continue
                    try:
                        event = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    etype = event.get("type", "")
                    props = event.get("properties", event)

                    if etype == "session.idle":
                        if props.get("sessionID") in (session_id, None):
                            return
                        continue

                    if etype == "message.part.updated":
                        part = props.get("part", {})
                        if part.get("sessionID") not in (session_id, None):
                            continue
                        if part.get("type") != "text":
                            continue
                        text = self._delta_from_part(part, props, last_snapshot)
                        if not text:
                            continue
                        chunk = StreamChunk(text=text, session_id=session_id)
                        if on_text:
                            on_text(chunk)
                        yield chunk

    @staticmethod
    def _delta_from_part(
        part: dict, props: dict, last_snapshot: dict[str, str]
    ) -> str:
        """Extract just the newly-added text for a part update."""
        if props.get("delta"):
            return str(props["delta"])
        pid = part.get("id", "")
        full = str(part.get("text", ""))
        prev = last_snapshot.get(pid, "")
        last_snapshot[pid] = full
        if full.startswith(prev):
            return full[len(prev) :]
        return full  # snapshot reset; emit whole thing

    # --- helpers ------------------------------------------------------
    @staticmethod
    def _extract_text(data: dict) -> str:
        """Pull assistant text out of a POST /message response."""
        parts = data.get("parts")
        if parts is None and isinstance(data.get("info"), dict):
            parts = data.get("parts")
        if isinstance(parts, list):
            return "".join(
                str(p.get("text", ""))
                for p in parts
                if isinstance(p, dict) and p.get("type") == "text"
            )
        return ""

    @staticmethod
    def _raise_for_status(resp: httpx.Response, where: str) -> None:
        if resp.status_code >= 400:
            body = ""
            try:
                body = resp.text
            except Exception:  # noqa: BLE001 - streaming body may be unread
                body = "<unreadable>"
            raise OpencodeError(f"{where}: HTTP {resp.status_code}: {body[:500]}")
