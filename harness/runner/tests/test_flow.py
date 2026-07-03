"""Tests for the feature phase machine, tamper detection, checkpoint
round-trip and the implement() HALT-on-exception path.

These exercise FeatureFlow with light stand-ins for GitOps and OpencodeClient
so no docker/opencode is ever spun up. Async methods are driven with
``asyncio.run`` to avoid depending on a pytest-asyncio config.
"""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from runner import artifacts, checkpoint
from runner.flow import (
    FeatureFlow,
    FeatureState,
    Phase,
    _snapshot_test_files,
)


# --- light fakes ------------------------------------------------------
class FakeGit:
    """Stand-in for GitOps: records commits, never touches git."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.commits: list[tuple[str, str]] = []

    def commit_all(self, name: str, message: str) -> None:
        self.commits.append((name, message))


def _config(work_dir: Path) -> SimpleNamespace:
    return SimpleNamespace(
        work_dir=work_dir,
        task_timeout_s=900,
        suite_cmd="",
        max_retries=1,
        compose_file=work_dir / "docker-compose.yml",
    )


def _make_flow(tmp_path: Path, phase: Phase, *, with_worktree: bool = True):
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True, exist_ok=True)
    worktree = tmp_path / "wt"
    if with_worktree:
        worktree.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    state = FeatureState(
        name="feat",
        ticket="do the thing",
        phase=phase,
        worktree=worktree if with_worktree else None,
    )
    flow = FeatureFlow(
        _config(work_dir),
        state,
        FakeGit(repo),
        client=SimpleNamespace(),  # unused in these tests
    )
    return flow, state


# --- illegal transitions ----------------------------------------------
def test_explore_from_implementing_raises(tmp_path: Path) -> None:
    flow, _ = _make_flow(tmp_path, Phase.IMPLEMENTING)
    with pytest.raises(RuntimeError, match="cannot explore"):
        asyncio.run(flow.explore())


def test_approve_spec_outside_spec_review_raises(tmp_path: Path) -> None:
    flow, _ = _make_flow(tmp_path, Phase.TICKET)
    with pytest.raises(RuntimeError, match="approve_spec only valid"):
        flow.approve_spec()


def test_breakdown_outside_breaking_down_raises(tmp_path: Path) -> None:
    flow, _ = _make_flow(tmp_path, Phase.SPEC_REVIEW)
    with pytest.raises(RuntimeError, match="breakdown only valid"):
        asyncio.run(flow.breakdown())


def test_approve_tasks_with_no_tasks_raises(tmp_path: Path) -> None:
    flow, _ = _make_flow(tmp_path, Phase.TASKS_REVIEW)
    # Correct phase, but no task files exist in the worktree.
    with pytest.raises(RuntimeError, match="no tasks to approve"):
        flow.approve_tasks()


def test_implement_outside_implementing_raises(tmp_path: Path) -> None:
    flow, _ = _make_flow(tmp_path, Phase.TASKS_REVIEW)
    with pytest.raises(RuntimeError, match="implement only valid"):
        asyncio.run(flow.implement())


def test_approve_spec_happy_path_advances(tmp_path: Path) -> None:
    flow, state = _make_flow(tmp_path, Phase.SPEC_REVIEW)
    flow.approve_spec()
    assert state.phase is Phase.BREAKING_DOWN


# --- test-tamper detection --------------------------------------------
def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_snapshot_matches_test_files_only(tmp_path: Path) -> None:
    _write(tmp_path / "tests" / "test_a.py", "def test_one(): pass\n")
    _write(tmp_path / "pkg" / "test_b.py", "async def test_two(): pass\n")
    _write(tmp_path / "pkg" / "main.py", "def test_x(): pass\n")  # not a test file
    snap = _snapshot_test_files(tmp_path)
    assert set(snap) == {"tests/test_a.py", "pkg/test_b.py"}
    assert snap["tests/test_a.py"] == ["test_one"]
    assert snap["pkg/test_b.py"] == ["test_two"]


def test_tests_tampered_flags_removal_not_extension(tmp_path: Path) -> None:
    flow, state = _make_flow(tmp_path, Phase.IMPLEMENTING)
    wt = flow.worktree
    keep = wt / "tests" / "test_keep.py"
    extend = wt / "tests" / "test_extend.py"
    rename = wt / "tests" / "test_rename.py"
    gone = wt / "tests" / "test_gone.py"
    _write(keep, "def test_keep(): pass\n")
    _write(extend, "def test_orig(): pass\n")
    _write(rename, "def test_old_name(): pass\n")
    _write(gone, "def test_bye(): pass\n")

    flow.capture_test_baseline()
    assert set(state.test_baseline) == {
        "tests/test_keep.py",
        "tests/test_extend.py",
        "tests/test_rename.py",
        "tests/test_gone.py",
    }
    assert flow._tests_tampered() == []

    # Extending an existing test file is legitimate — not tampering.
    extend.write_text(
        "def test_orig(): pass\ndef test_added(): pass\n", encoding="utf-8"
    )
    # Renaming a baseline test function IS tampering.
    rename.write_text("def test_new_name(): pass\n", encoding="utf-8")
    # Deleting a baseline test file IS tampering.
    gone.unlink()

    tampered = set(flow._tests_tampered())
    assert tampered == {"tests/test_rename.py", "tests/test_gone.py"}
    assert "tests/test_extend.py" not in tampered
    assert "tests/test_keep.py" not in tampered


def test_tests_tampered_empty_baseline_is_noop(tmp_path: Path) -> None:
    flow, _ = _make_flow(tmp_path, Phase.IMPLEMENTING)
    # No baseline captured -> nothing can be flagged.
    assert flow._tests_tampered() == []


# --- checkpoint round-trip via flow.write_checkpoint ------------------
def test_write_checkpoint_round_trip(tmp_path: Path) -> None:
    flow, state = _make_flow(tmp_path, Phase.BREAKING_DOWN)
    _write(flow.worktree / "tests" / "test_x.py", "pass\n")
    flow.capture_test_baseline()
    flow.write_checkpoint()

    path = checkpoint.checkpoint_path(flow.config.work_dir, state.name)
    assert path.exists()
    data = checkpoint.read_checkpoint(path)
    assert data is not None
    assert data["name"] == "feat"
    assert data["ticket"] == "do the thing"
    assert data["phase"] == Phase.BREAKING_DOWN.value
    assert data["worktree"] == str(flow.worktree)
    assert data["repo"] == str(flow.git.repo)
    assert data["test_baseline"] == state.test_baseline


def test_write_checkpoint_noop_without_worktree(tmp_path: Path) -> None:
    flow, state = _make_flow(tmp_path, Phase.TICKET, with_worktree=False)
    flow.write_checkpoint()  # must not raise
    assert not checkpoint.checkpoint_path(flow.config.work_dir, state.name).exists()


# --- implement() HALT-on-exception ------------------------------------
def test_implement_halts_and_escalates_on_session_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow, state = _make_flow(tmp_path, Phase.IMPLEMENTING)
    name = state.name
    # One pending task + a spec so implement()/_implement_one proceed far
    # enough to call _run_session.
    artifacts.write_spec(flow.worktree, name, "# spec\nbehavior\n")
    artifacts.write_task(
        flow.worktree,
        name,
        artifacts.Task(number=1, slug="x", title="X", verify="true"),
    )

    async def boom(*_args, **_kwargs) -> str:
        raise RuntimeError("opencode exploded")

    monkeypatch.setattr(flow, "_run_session", boom)

    asyncio.run(flow.implement())

    assert state.phase is Phase.HALTED
    assert len(state.escalations) == 1
    esc = state.escalations[0]
    assert esc.title == "implementation error"
    assert "opencode exploded" in esc.detail
