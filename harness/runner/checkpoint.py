"""Tiny JSON checkpoint so a mid-feature restart can resume.

There is deliberately no database. Instead we persist a small dict per active
feature to ``<work_dir>/<name>.state.json`` — *outside* the target repo's
worktree, so it is never accidentally committed. It records just enough to
rehydrate the in-memory state on server startup: the feature name, ticket,
phase, the worktree path, the target repo path and the pre-existing test-file
baseline (see ``flow._snapshot_test_files``).

The sandbox itself is not persisted; on resume it is brought up lazily on the
next session use (``sandbox_up``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def checkpoint_path(work_dir: Path, name: str) -> Path:
    """Location of a feature's checkpoint file (outside any worktree)."""
    return Path(work_dir) / f"{name}.state.json"


def write_checkpoint(work_dir: Path, name: str, data: dict[str, Any]) -> Path:
    """Atomically write the checkpoint for ``name``."""
    path = checkpoint_path(work_dir, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def read_checkpoint(path: Path) -> dict[str, Any] | None:
    """Load a checkpoint file, or None if it is missing/corrupt."""
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def find_checkpoints(work_dir: Path) -> list[Path]:
    """All ``*.state.json`` checkpoints under ``work_dir``."""
    d = Path(work_dir)
    if not d.exists():
        return []
    return sorted(d.glob("*.state.json"))


def delete_checkpoint(work_dir: Path, name: str) -> None:
    """Best-effort removal of a feature's checkpoint."""
    path = checkpoint_path(work_dir, name)
    try:
        path.unlink()
    except FileNotFoundError:
        pass
