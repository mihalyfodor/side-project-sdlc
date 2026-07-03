"""FastAPI app: serves the UI and the JSON/SSE API.

State is intentionally in-memory + derived from the worktree's .md files and
git; there is no database. One feature is active at a time.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import time
from collections import deque
from pathlib import Path

import httpx
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import artifacts, checkpoint
from .config import Config, load_config
from .flow import FeatureFlow, FeatureState, Phase
from .gitops import GitOps
from .opencode_client import OpencodeClient

log = logging.getLogger("harness")

UI_DIR = Path(__file__).resolve().parent.parent / "ui"


# --- request models ---------------------------------------------------
class NewFeature(BaseModel):
    name: str
    ticket: str
    repo: str | None = None  # target git repo path; falls back to TARGET_REPO


class ExploreReq(BaseModel):
    feedback: str | None = None


class FileEdit(BaseModel):
    path: str
    content: str


class Broadcaster:
    """Fan-out of SSE messages to all connected clients."""

    def __init__(self, buffer_size: int = 500) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()
        # Ring buffer of the most recent output payloads, so a browser that
        # refreshes mid-implement replays the tail instead of losing it.
        self._buffer: deque[str] = deque(maxlen=buffer_size)

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=1000)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subscribers.discard(q)

    def history(self) -> list[str]:
        """Buffered output payloads, oldest first (for SSE replay on connect)."""
        return list(self._buffer)

    def publish(self, event: str, data: Any) -> None:
        payload = f"event: {event}\ndata: {json.dumps(data)}\n\n"
        if event == "output":
            self._buffer.append(payload)
        for q in list(self._subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass


class Harness:
    """Holds the single active feature and its collaborators."""

    def __init__(self, config: Config) -> None:
        self.config = config
        # Without an explicit TARGET_REPO env the repo must come from the UI;
        # never silently default to the runner's own cwd.
        self.git = (
            GitOps(config.target_repo, config.work_dir)
            if os.environ.get("TARGET_REPO")
            else None
        )
        self.client = OpencodeClient(config.opencode_base_url, config.model_ref)
        self.bus = Broadcaster()
        self.state: FeatureState | None = None
        self.flow: FeatureFlow | None = None
        self._lock = asyncio.Lock()  # serialize mutating opencode operations

    # --- sandbox lifecycle -------------------------------------------
    def _compose(self, *args: str, workspace: Path | None = None) -> None:
        env = dict(os.environ)
        if workspace is not None:
            env["WORKSPACE_DIR"] = str(workspace)
        proc = subprocess.run(
            ["docker", "compose", "-f", str(self.config.compose_file), *args],
            capture_output=True,
            text=True,
            env=env,
        )
        if proc.returncode != 0:
            raise HTTPException(
                500, f"docker compose {' '.join(args)} failed: {proc.stderr.strip()}"
            )

    def sandbox_up(self, workspace: Path) -> None:
        self._last_workspace = workspace
        self._compose("up", "-d", workspace=workspace)
        # opencode needs a few seconds to boot; sessions fail until it answers.
        deadline = time.monotonic() + 60
        url = f"{self.config.opencode_base_url}/config"
        while time.monotonic() < deadline:
            try:
                if httpx.get(url, timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise HTTPException(500, "opencode server did not become ready within 60s")

    def sandbox_down(self) -> None:
        try:
            # Compose interpolates WORKSPACE_DIR even for `down`.
            self._compose("down", workspace=getattr(self, "_last_workspace", Path("/tmp")))
        except HTTPException:
            pass  # best effort on teardown

    # --- flow wiring --------------------------------------------------
    def _make_flow(self) -> FeatureFlow:
        assert self.state is not None
        return FeatureFlow(
            self.config,
            self.state,
            self.git,
            self.client,
            on_text=lambda t: self.bus.publish("output", {"text": t}),
            on_phase=self._publish_state,
        )

    def _publish_state(self) -> None:
        self.bus.publish("state", self.snapshot())

    def snapshot(self) -> dict:
        if self.state is None:
            return {"phase": None}
        name = self.state.name
        wt = self.state.worktree
        tasks = artifacts.list_tasks(wt, name) if wt else []
        commits = []
        try:
            commits = [c.__dict__ for c in self.git.list_commits(name)]
        except Exception:  # noqa: BLE001
            commits = []
        return {
            "name": name,
            "ticket": self.state.ticket,
            "phase": self.state.phase.value,
            "tasks": [
                {
                    "number": t.number,
                    "slug": t.slug,
                    "title": t.title,
                    "status": t.status,
                    "verify": t.verify,
                    "file": t.path.name if t.path else None,
                }
                for t in tasks
            ],
            "commits": commits,
            "escalations": [e.__dict__ for e in self.state.escalations],
            "has_spec": bool(artifacts.read_spec(wt, name)) if wt else False,
        }


config = load_config()
harness = Harness(config)


def _rehydrate() -> None:
    """Resume a mid-feature checkpoint on startup, if one exists.

    Keeps the "no hidden DB" promise: state is reconstructed from the tiny
    JSON checkpoint plus the still-present worktree. The sandbox is NOT
    restarted here — it comes up lazily on the next session use. Stale
    checkpoints whose worktree has vanished are ignored (and left for the
    user to clean up).
    """
    for path in checkpoint.find_checkpoints(config.work_dir):
        data = checkpoint.read_checkpoint(path)
        if not data:
            continue
        worktree = Path(data.get("worktree", ""))
        repo = Path(data.get("repo", ""))
        if not worktree.exists() or not repo.exists():
            continue
        try:
            phase = Phase(data["phase"])
        except (KeyError, ValueError):
            continue
        harness.git = GitOps(repo, config.work_dir)
        harness.state = FeatureState(
            name=data["name"],
            ticket=data.get("ticket", ""),
            phase=phase,
            worktree=worktree,
            test_baseline=data.get("test_baseline", {}),
        )
        harness.flow = harness._make_flow()
        log.info("rehydrated feature %r at phase %s", data["name"], phase.value)
        return  # single active feature at a time


# Model config lives in two places (finding 8): this runner's Config and the
# sandbox's opencode.json. They cannot be fully unified. Log the active ref so
# a mismatch is obvious at a glance.
logging.basicConfig(level=logging.INFO)
log.info("active model_ref = %s", config.model_ref)
_rehydrate()

app = FastAPI(title="Harness Runner")


# --- static UI --------------------------------------------------------
@app.get("/")
async def index() -> FileResponse:
    return FileResponse(UI_DIR / "index.html")


# --- feature lifecycle -----------------------------------------------
@app.post("/api/feature")
async def create_feature(req: NewFeature) -> dict:
    if harness.state is not None and harness.state.phase not in (
        Phase.DONE,
        Phase.HALTED,
    ):
        raise HTTPException(409, "a feature is already active")
    name = req.name.strip()
    if not name or "/" in name or ".." in name:
        raise HTTPException(400, "invalid feature name")

    if req.repo:
        repo = Path(req.repo).expanduser().resolve()
        if not repo.is_dir():
            raise HTTPException(400, f"not a directory: {repo}")
        if not (repo / ".git").exists():
            raise HTTPException(400, f"not a git repository: {repo}")
        harness.git = GitOps(repo, harness.config.work_dir)
    if harness.git is None:
        raise HTTPException(400, "no target repo: set one in the form (or TARGET_REPO env)")

    worktree = harness.git.create_worktree(name)
    state = FeatureState(name=name, ticket=req.ticket, worktree=worktree)
    harness.state = state
    harness.flow = harness._make_flow()
    # Snapshot pre-existing tests + persist an initial checkpoint before any
    # long-running work, so an early crash still leaves a resumable record.
    harness.flow.capture_test_baseline()
    harness.flow.write_checkpoint()

    # compose up + readiness poll are blocking; keep the event loop free
    await asyncio.to_thread(harness.sandbox_up, worktree)
    harness._publish_state()
    return harness.snapshot()


@app.post("/api/explore")
async def explore(req: ExploreReq) -> dict:
    flow = _require_flow()
    async with harness._lock:
        await flow.explore(req.feedback)
    return harness.snapshot()


@app.post("/api/approve-spec")
async def approve_spec() -> dict:
    flow = _require_flow()
    flow.approve_spec()
    harness._publish_state()
    return harness.snapshot()


@app.post("/api/breakdown")
async def breakdown() -> dict:
    flow = _require_flow()
    async with harness._lock:
        await flow.breakdown()
    return harness.snapshot()


@app.post("/api/approve-tasks")
async def approve_tasks() -> dict:
    flow = _require_flow()
    flow.approve_tasks()
    harness._publish_state()
    return harness.snapshot()


@app.post("/api/implement")
async def implement() -> dict:
    flow = _require_flow()

    async def run() -> None:
        async with harness._lock:
            try:
                await flow.implement()
            except Exception as exc:  # noqa: BLE001 - never leave IMPLEMENTING silent
                # flow.implement() already guards itself, but belt-and-braces:
                # any escape still halts + surfaces rather than dying quietly.
                log.exception("implement() failed")
                if harness.state:
                    from .flow import Escalation

                    harness.state.escalations.append(
                        Escalation(0, "implementation error", str(exc))
                    )
                    harness.state.phase = Phase.HALTED
            finally:
                if harness.state and harness.state.phase in (Phase.DONE, Phase.HALTED):
                    harness.sandbox_down()
                    checkpoint.delete_checkpoint(
                        harness.config.work_dir, harness.state.name
                    )
                    harness._publish_state()

    asyncio.create_task(run())
    return harness.snapshot()


@app.delete("/api/feature")
async def delete_feature() -> dict:
    """Abort the active feature from any phase: tear everything down.

    Stops the sandbox, removes the worktree + deletes the feature branch
    (never main/current), drops in-memory state and the checkpoint.
    """
    if harness.state is None:
        raise HTTPException(400, "no active feature")
    name = harness.state.name
    harness.sandbox_down()
    if harness.git is not None:
        try:
            await asyncio.to_thread(harness.git.remove_feature, name)
        except Exception as exc:  # noqa: BLE001 - report but still clear state
            log.warning("remove_feature(%s) failed: %s", name, exc)
    checkpoint.delete_checkpoint(harness.config.work_dir, name)
    harness.state = None
    harness.flow = None
    harness._publish_state()
    return harness.snapshot()


# --- state / files ----------------------------------------------------
@app.get("/api/state")
async def get_state() -> dict:
    return harness.snapshot()


def _safe_feature_path(rel: str) -> Path:
    """Resolve a path, confined to docs/feature/<name>/ in the worktree."""
    if harness.state is None or harness.state.worktree is None:
        raise HTTPException(400, "no active feature")
    base = (
        harness.state.worktree / "docs" / "feature" / harness.state.name
    ).resolve()
    target = (harness.state.worktree / rel).resolve()
    if base not in target.parents and target != base:
        raise HTTPException(403, "path outside feature directory")
    return target


@app.get("/api/file")
async def read_file(path: str) -> dict:
    target = _safe_feature_path(path)
    if not target.exists():
        raise HTTPException(404, "file not found")
    return {"path": path, "content": target.read_text(encoding="utf-8")}


@app.put("/api/file")
async def write_file(req: FileEdit) -> dict:
    target = _safe_feature_path(req.path)
    if target.suffix != ".md":
        raise HTTPException(400, "only .md files are editable")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(req.content, encoding="utf-8")
    harness._publish_state()
    return {"ok": True}


# --- SSE --------------------------------------------------------------
@app.get("/api/events")
async def events(request: Request) -> StreamingResponse:
    q = harness.bus.subscribe()

    async def gen():
        try:
            # Prime with current state, then replay the recent output tail so
            # a refresh mid-implement doesn't lose the buffered log.
            yield f"event: state\ndata: {json.dumps(harness.snapshot())}\n\n"
            for payload in harness.bus.history():
                yield payload
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield msg
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            harness.bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream")


def _require_flow() -> FeatureFlow:
    if harness.flow is None or harness.state is None:
        raise HTTPException(400, "no active feature")
    return harness.flow
