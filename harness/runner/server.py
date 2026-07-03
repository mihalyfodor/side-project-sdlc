"""FastAPI app: serves the UI and the JSON/SSE API.

State is intentionally in-memory + derived from the worktree's .md files and
git; there is no database. One feature is active at a time.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

import httpx
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import artifacts
from .config import Config, load_config
from .flow import FeatureFlow, FeatureState, Phase
from .gitops import GitOps
from .opencode_client import OpencodeClient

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

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=1000)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._subscribers.discard(q)

    def publish(self, event: str, data: Any) -> None:
        payload = f"event: {event}\ndata: {json.dumps(data)}\n\n"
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
            finally:
                if harness.state and harness.state.phase in (Phase.DONE, Phase.HALTED):
                    harness.sandbox_down()
                    harness._publish_state()

    asyncio.create_task(run())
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
            # Prime with current state.
            yield f"event: state\ndata: {json.dumps(harness.snapshot())}\n\n"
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
