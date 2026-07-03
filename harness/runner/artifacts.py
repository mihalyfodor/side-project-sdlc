"""Read/write spec and task markdown artifacts inside a feature worktree.

Layout (relative to the worktree root):

    docs/feature/<name>/spec.md
    docs/feature/<name>/tasks/NN-<slug>.md

Task file format::

    # <Title>
    Status: pending|in_progress|done|failed
    ## Goal
    <goal text>
    ## Files
    <files hint>
    ## Verify
    <verify command>
    ## Description
    <free text>
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Status = Literal["pending", "in_progress", "done", "failed"]
_STATUSES = ("pending", "in_progress", "done", "failed")


@dataclass
class Task:
    number: int
    slug: str
    title: str
    status: Status = "pending"
    goal: str = ""
    files: str = ""
    verify: str = ""
    description: str = ""
    path: Path | None = field(default=None, compare=False)


def _feature_dir(worktree: Path, name: str) -> Path:
    return Path(worktree) / "docs" / "feature" / name


def spec_path(worktree: Path, name: str) -> Path:
    return _feature_dir(worktree, name) / "spec.md"


def tasks_dir(worktree: Path, name: str) -> Path:
    return _feature_dir(worktree, name) / "tasks"


# --- spec -------------------------------------------------------------
def read_spec(worktree: Path, name: str) -> str:
    p = spec_path(worktree, name)
    return p.read_text(encoding="utf-8") if p.exists() else ""


def write_spec(worktree: Path, name: str, content: str) -> Path:
    p = spec_path(worktree, name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


# --- task parsing/writing --------------------------------------------
_FILENAME_RE = re.compile(r"^(\d{1,3})-(.+)\.md$")
_HEADING_RE = re.compile(r"^##\s+(\w+)\s*$", re.IGNORECASE)
_STATUS_RE = re.compile(r"^Status:\s*(\w+)\s*$", re.IGNORECASE)


def parse_task(text: str, *, number: int = 0, slug: str = "") -> Task:
    """Parse task markdown into a Task. Tolerant of missing sections."""
    lines = text.splitlines()
    title = ""
    status: Status = "pending"
    sections: dict[str, list[str]] = {}
    current: str | None = None

    for line in lines:
        if not title and line.startswith("# ") and not line.startswith("## "):
            title = line[2:].strip()
            continue
        m_status = _STATUS_RE.match(line.strip())
        if m_status and current is None:
            val = m_status.group(1).lower()
            if val in _STATUSES:
                status = val  # type: ignore[assignment]
            continue
        m_head = _HEADING_RE.match(line)
        if m_head:
            current = m_head.group(1).lower()
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)

    def sect(key: str) -> str:
        return "\n".join(sections.get(key, [])).strip()

    return Task(
        number=number,
        slug=slug,
        title=title,
        status=status,
        goal=sect("goal"),
        files=sect("files"),
        verify=sect("verify"),
        description=sect("description"),
    )


def render_task(task: Task) -> str:
    """Render a Task back to canonical markdown."""
    return (
        f"# {task.title}\n"
        f"Status: {task.status}\n\n"
        f"## Goal\n{task.goal}\n\n"
        f"## Files\n{task.files}\n\n"
        f"## Verify\n{task.verify}\n\n"
        f"## Description\n{task.description}\n"
    )


def list_tasks(worktree: Path, name: str) -> list[Task]:
    """Parse all NN-<slug>.md task files, sorted by number."""
    d = tasks_dir(worktree, name)
    if not d.exists():
        return []
    tasks: list[Task] = []
    for p in sorted(d.glob("*.md")):
        m = _FILENAME_RE.match(p.name)
        if not m:
            continue
        number = int(m.group(1))
        slug = m.group(2)
        task = parse_task(p.read_text(encoding="utf-8"), number=number, slug=slug)
        task.path = p
        tasks.append(task)
    tasks.sort(key=lambda t: t.number)
    return tasks


def write_task(worktree: Path, name: str, task: Task) -> Path:
    """Write a task file as NN-<slug>.md and return its path."""
    d = tasks_dir(worktree, name)
    d.mkdir(parents=True, exist_ok=True)
    fname = f"{task.number:02d}-{task.slug}.md"
    p = d / fname
    p.write_text(render_task(task), encoding="utf-8")
    task.path = p
    return p


def set_task_status(worktree: Path, name: str, number: int, status: Status) -> None:
    """Update just the Status line of task NN in place."""
    for task in list_tasks(worktree, name):
        if task.number == number:
            task.status = status
            write_task(worktree, name, task)
            return
    raise ValueError(f"task {number} not found for feature {name}")
