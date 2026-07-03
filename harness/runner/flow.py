"""Feature flow state machine.

    TICKET -> EXPLORING -> SPEC_REVIEW (gate) -> BREAKING_DOWN
           -> TASKS_REVIEW (gate) -> IMPLEMENTING -> DONE | HALTED

The harness — not the model — enforces phase order and the two human gates.
opencode does bounded builder work; the Verify command run by the harness is
ground truth for whether a task is done.
"""

from __future__ import annotations

import asyncio

import os
import re
import subprocess
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable

from . import artifacts, checkpoint
from .config import Config
from .gitops import GitOps
from .opencode_client import OpencodeClient, StreamChunk


class Phase(str, Enum):
    TICKET = "TICKET"
    EXPLORING = "EXPLORING"
    SPEC_REVIEW = "SPEC_REVIEW"
    BREAKING_DOWN = "BREAKING_DOWN"
    TASKS_REVIEW = "TASKS_REVIEW"
    IMPLEMENTING = "IMPLEMENTING"
    DONE = "DONE"
    HALTED = "HALTED"


TextSink = Callable[[str], None]
PhaseSink = Callable[[], None]


@dataclass
class Escalation:
    task_number: int
    title: str
    detail: str


@dataclass
class FeatureState:
    name: str
    ticket: str
    phase: Phase = Phase.TICKET
    escalations: list[Escalation] = field(default_factory=list)
    worktree: Path | None = None
    # repo-relative test file path -> baseline test function names, captured
    # at feature start. Used to detect the model removing/renaming tests it
    # did not author (extending existing test files is allowed).
    test_baseline: dict[str, list[str]] = field(default_factory=dict)


_TEST_DEF_RE = re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)", re.MULTILINE)


def _snapshot_test_files(worktree: Path) -> dict[str, list[str]]:
    """Map repo-relative test file path -> sorted test function names.

    Matches any ``*.py`` under a ``tests`` directory, plus any ``test_*.py``.
    A green Verify means nothing if the model silently removed a pre-existing
    test, so we snapshot the test functions and compare before each commit.
    Tracking function names (not file hashes) lets the model legitimately
    *extend* an existing test file — only deleting/renaming a baseline test
    or removing the file counts as tampering.
    """
    result: dict[str, list[str]] = {}
    root = Path(worktree)
    for p in root.rglob("*.py"):
        rel = p.relative_to(root)
        if "tests" in rel.parts or p.name.startswith("test_"):
            try:
                result[str(rel)] = sorted(_TEST_DEF_RE.findall(p.read_text()))
            except OSError:
                continue
    return result


# --- prompt templates -------------------------------------------------
_EXPLORE_PROMPT = """\
You are exploring the codebase mounted at /workspace to plan a feature.

FIRST: list the files under /workspace and read the relevant ones. The spec
MUST be grounded in what actually exists — same language, same test
framework, same layout. Never invent a different stack, framework, server,
or directory structure. If the ticket names files, confirm they exist (or
say they're new) before referencing them.

TICKET:
{ticket}
{prior}
{feedback}
Write a concise engineering spec to docs/feature/{name}/spec.md describing:
the problem, the intended behavior (as a list of observable behaviors, each
one testable), affected files/areas (existing paths verified, new paths
marked NEW), and any risks. Do NOT write production code yet. Keep it tight
and pragmatic. Overwrite spec.md with the full spec.
"""

_BREAKDOWN_PROMPT = """\
Read docs/feature/{name}/spec.md. Break the work into small, ordered,
independent tasks — each sized to fit comfortably in a single 64K-context
session. Write one markdown file per task at
docs/feature/{name}/tasks/NN-<slug>.md (NN = 01, 02, ... in order).

Each task file MUST use exactly this format:

# <Short title>
Status: pending
## Goal
<one-sentence goal>
## Files
<files likely touched>
## Verify
<a single shell command that proves the task works, e.g. python3 -m pytest tests/test_x.py>
## Description
<what to do, test-first>

Rules:
- Ground every task in the files that actually exist in /workspace (check!)
  plus the NEW files named in the spec. Never invent a different stack,
  framework, server, or scaffolding step.
- No setup/scaffolding tasks ("initialize project") — the project exists.
- Verify commands must be self-contained test runs (e.g. pytest); never
  a command that needs a running server or network.

Do NOT implement anything. Only write the task files.
"""

_IMPLEMENT_PROMPT = """\
Implement ONE task. The codebase is at /workspace.

SPEC:
{spec}

TASK FILE (docs/feature/{name}/tasks/{task_file}):
{task}

Follow test-first discipline:
1. Write a failing test for this task's behavior.
2. Implement the minimal code to make it pass.
3. Self-review your diff for obvious mistakes.
4. Run the Verify command until it passes.
5. When green, set the Status line in the task file to: Status: done
{retry}
Do not touch other tasks. Do not run git.
"""


class FeatureFlow:
    """Owns one feature's lifecycle end to end."""

    def __init__(
        self,
        config: Config,
        state: FeatureState,
        gitops: GitOps,
        client: OpencodeClient,
        *,
        on_text: TextSink | None = None,
        on_phase: PhaseSink | None = None,
    ) -> None:
        self.config = config
        self.state = state
        self.git = gitops
        self.client = client
        self._on_text = on_text or (lambda _s: None)
        self._on_phase = on_phase or (lambda: None)

    # --- helpers ------------------------------------------------------
    def _set_phase(self, phase: Phase) -> None:
        self.state.phase = phase
        self.write_checkpoint()  # persist every phase change so a restart resumes
        self._on_phase()

    def _emit(self, text: str) -> None:
        self._tee_log(text)
        self._on_text(text)

    def _log_path(self) -> Path:
        """Per-feature session log: survives the browser for debugging."""
        return self.config.work_dir / f"{self.state.name}.log"

    def _tee_log(self, text: str) -> None:
        """Append every emitted chunk to ``<work_dir>/<name>.log`` (flushed)."""
        try:
            with self._log_path().open("a", encoding="utf-8") as fh:
                fh.write(text)
                fh.flush()
        except OSError:
            pass  # logging must never break the flow

    # --- persistence --------------------------------------------------
    def capture_test_baseline(self) -> None:
        """Snapshot pre-existing test files at feature start (finding 5)."""
        self.state.test_baseline = _snapshot_test_files(self.worktree)

    def write_checkpoint(self) -> None:
        """Persist the resumable slice of state to ``<work_dir>/<name>.state.json``."""
        if self.state.worktree is None:
            return
        checkpoint.write_checkpoint(
            self.config.work_dir,
            self.state.name,
            {
                "name": self.state.name,
                "ticket": self.state.ticket,
                "phase": self.state.phase.value,
                "worktree": str(self.state.worktree),
                "repo": str(self.git.repo),
                "test_baseline": self.state.test_baseline,
            },
        )

    def _tests_tampered(self) -> list[str]:
        """Pre-existing test files whose baseline tests were removed/renamed,
        or which were deleted outright. Extending a file is fine."""
        baseline = self.state.test_baseline
        if not baseline:
            return []
        current = _snapshot_test_files(self.worktree)
        tampered: list[str] = []
        for path, names in baseline.items():
            now = current.get(path)
            if now is None or not set(names) <= set(now):
                tampered.append(path)
        return tampered

    @property
    def worktree(self) -> Path:
        if self.state.worktree is None:
            raise RuntimeError("feature has no worktree yet")
        return self.state.worktree

    async def _run_session(self, title: str, prompt: str) -> str:
        """Create a session, send the prompt, relay streamed text to the sink.

        Returns the accumulated session text (fallback material when the
        model answers in chat instead of writing the requested file)."""
        session_id = await self.client.create_session(title)
        collected: list[str] = []

        def sink(chunk: StreamChunk) -> None:
            collected.append(chunk.text)
            self._emit(chunk.text)

        async def consume() -> None:
            async for _chunk in self.client.stream_events(session_id, on_text=sink):
                pass

        stream_task = asyncio.create_task(consume())
        try:
            await self.client.send_prompt_async(session_id, prompt)
            try:
                await asyncio.wait_for(stream_task, timeout=self.config.task_timeout_s)
            except asyncio.TimeoutError as exc:
                raise RuntimeError(
                    f"opencode session '{title}' exceeded "
                    f"{self.config.task_timeout_s}s wall-clock budget"
                ) from exc
        finally:
            if not stream_task.done():
                stream_task.cancel()
            await self.client.delete_session(session_id)
        return "".join(collected)

    # --- phase 1: explore --------------------------------------------
    async def explore(self, feedback: str | None = None) -> None:
        """Run (or re-run) exploration; lands in SPEC_REVIEW when the session ends."""
        if self.state.phase not in (
            Phase.TICKET,
            Phase.EXPLORING,
            Phase.SPEC_REVIEW,
        ):
            raise RuntimeError(f"cannot explore from phase {self.state.phase}")
        self._set_phase(Phase.EXPLORING)

        prior_spec = artifacts.read_spec(self.worktree, self.state.name)
        prior = f"\nPRIOR SPEC (refine, don't discard):\n{prior_spec}\n" if prior_spec else ""
        fb = f"\nUSER FEEDBACK to address:\n{feedback}\n" if feedback else ""
        prompt = _EXPLORE_PROMPT.format(
            ticket=self.state.ticket,
            name=self.state.name,
            prior=prior,
            feedback=fb,
        )
        text = await self._run_session(f"explore:{self.state.name}", prompt)
        if not artifacts.read_spec(self.worktree, self.state.name):
            # Session ended without producing the artifact — one retry.
            self._emit("\n[harness] no spec.md produced; retrying explore\n")
            text = await self._run_session(
                f"explore:{self.state.name}:retry",
                prompt + "\nIMPORTANT: you MUST write the spec file to "
                f"docs/feature/{self.state.name}/spec.md before finishing.\n",
            )
        if not artifacts.read_spec(self.worktree, self.state.name):
            if text.strip():
                # Model wrote the spec in chat instead of to disk — salvage it.
                self._emit("\n[harness] salvaging session text as spec.md\n")
                artifacts.write_spec(self.worktree, self.state.name, text)
            else:
                self._set_phase(Phase.TICKET)
                raise RuntimeError("explore produced no spec.md after retry")
        self._set_phase(Phase.SPEC_REVIEW)

    def approve_spec(self) -> None:
        if self.state.phase != Phase.SPEC_REVIEW:
            raise RuntimeError("approve_spec only valid at SPEC_REVIEW")
        self._set_phase(Phase.BREAKING_DOWN)

    # --- phase 2: breakdown ------------------------------------------
    async def breakdown(self) -> None:
        if self.state.phase != Phase.BREAKING_DOWN:
            raise RuntimeError("breakdown only valid at BREAKING_DOWN")
        prompt = _BREAKDOWN_PROMPT.format(name=self.state.name)
        await self._run_session(f"breakdown:{self.state.name}", prompt)
        if not artifacts.list_tasks(self.worktree, self.state.name):
            self._emit("\n[harness] no task files produced; retrying breakdown\n")
            await self._run_session(
                f"breakdown:{self.state.name}:retry",
                prompt + "\nIMPORTANT: you MUST write the task files under "
                f"docs/feature/{self.state.name}/tasks/ before finishing.\n",
            )
        if not artifacts.list_tasks(self.worktree, self.state.name):
            self._set_phase(Phase.SPEC_REVIEW)
            raise RuntimeError("breakdown produced no task files after retry")
        self._set_phase(Phase.TASKS_REVIEW)

    def approve_tasks(self) -> None:
        if self.state.phase != Phase.TASKS_REVIEW:
            raise RuntimeError("approve_tasks only valid at TASKS_REVIEW")
        if not artifacts.list_tasks(self.worktree, self.state.name):
            raise RuntimeError("no tasks to approve")
        self._set_phase(Phase.IMPLEMENTING)

    # --- phase 3: implement ------------------------------------------
    async def implement(self) -> None:
        """Sequentially implement each task; commit greens; HALT on failure."""
        if self.state.phase != Phase.IMPLEMENTING:
            raise RuntimeError("implement only valid at IMPLEMENTING")
        spec = artifacts.read_spec(self.worktree, self.state.name)
        tasks = artifacts.list_tasks(self.worktree, self.state.name)

        try:
            for task in tasks:
                if task.status == "done":
                    continue
                ok = await self._implement_one(task, spec)
                if not ok:
                    self._set_phase(Phase.HALTED)
                    return
            self._set_phase(Phase.DONE)
        except Exception as exc:  # noqa: BLE001 - never leave IMPLEMENTING silently
            # Opencode errors, timeouts, etc. would otherwise die in the
            # background task and leave the UI stuck in IMPLEMENTING forever.
            self._emit(f"\n[harness] implementation error: {exc}\n")
            self.state.escalations.append(
                Escalation(
                    task_number=0,
                    title="implementation error",
                    detail=str(exc),
                )
            )
            self._set_phase(Phase.HALTED)

    async def _implement_one(self, task: artifacts.Task, spec: str) -> bool:
        name = self.state.name
        artifacts.set_task_status(self.worktree, name, task.number, "in_progress")
        self._on_phase()
        task_file = task.path.name if task.path else f"{task.number:02d}-{task.slug}.md"
        retry_note = ""

        for attempt in range(self.config.max_retries + 1):
            task_md = artifacts.render_task(task)
            prompt = _IMPLEMENT_PROMPT.format(
                spec=spec,
                name=name,
                task_file=task_file,
                task=task_md,
                retry=retry_note,
            )
            await self._run_session(f"impl:{name}:{task.number}:{attempt}", prompt)

            passed, output = self._run_verify(task)
            if passed and self.config.suite_cmd:
                # Never break green: the whole suite gates the commit, not
                # just this task's own tests.
                passed, suite_output = self._run_cmd(self.config.suite_cmd)
                if not passed:
                    output = f"[full suite failed]\n{suite_output}"
            if passed:
                # A green Verify is worthless if the model deleted a test it
                # didn't author. Treat any such tampering as a verify failure.
                tampered = self._tests_tampered()
                if tampered:
                    passed = False
                    output = (
                        "you removed or renamed pre-existing test functions — "
                        f"restore them: {', '.join(tampered)}"
                    )
            self._emit(f"\n[harness verify attempt {attempt + 1}] "
                       f"{'PASS' if passed else 'FAIL'}\n")
            if passed:
                artifacts.set_task_status(self.worktree, name, task.number, "done")
                self.git.commit_all(name, f"Task {task.number:02d}: {task.title}")
                self._on_phase()
                return True
            retry_note = (
                f"\nPREVIOUS ATTEMPT FAILED. Verify output:\n{output[-2000:]}\n"
                "Fix the cause and try again.\n"
            )

        # Out of retries -> fail + escalate.
        artifacts.set_task_status(self.worktree, name, task.number, "failed")
        _, output = self._run_verify(task)
        self.state.escalations.append(
            Escalation(
                task_number=task.number,
                title=task.title,
                detail=f"Verify never passed after {self.config.max_retries + 1} "
                f"attempts. Last output:\n{output[-2000:]}",
            )
        )
        self._on_phase()
        return False

    def _run_verify(self, task: artifacts.Task) -> tuple[bool, str]:
        """Run the task's Verify command in the worktree. Ground truth."""
        cmd = (task.verify or "").strip()
        if not cmd:
            return False, "task has no Verify command"
        # Take the first non-empty line as the command.
        cmd = next((ln for ln in cmd.splitlines() if ln.strip()), "").strip()
        cmd = re.sub(r"^`|`$", "", cmd).strip()
        return self._run_cmd(cmd)

    def _run_cmd(self, cmd: str) -> tuple[bool, str]:
        """Run a model-authored command *inside* the sandbox container.

        Verify and full-suite commands come from the model, so they must never
        execute on the host. They run in the already-running opencode container
        (which has python3 + pytest) with cwd /workspace via ``docker compose
        exec``. WORKSPACE_DIR is exported so compose interpolates the same
        volume binding that ``server._compose`` uses. The host never executes
        model-authored strings; only ``docker`` with fixed argv does.
        """
        env = dict(os.environ)
        env["WORKSPACE_DIR"] = str(self.worktree)
        args = [
            "docker", "compose", "-f", str(self.config.compose_file),
            "exec", "-T", "-w", "/workspace", "opencode", "sh", "-c", cmd,
        ]
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=self.config.task_timeout_s,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return False, f"verify timed out after {self.config.task_timeout_s}s"
        output = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, output
