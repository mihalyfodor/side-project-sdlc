"""Host-side git operations on the target repo.

The harness owns all git. opencode never runs git and never sees ``.git``:
we create a worktree per feature and mount that tree at ``/workspace``. A
worktree's ``.git`` is a *file* pointing at the main repo's git dir, which is
NOT mounted, so inside the container it resolves to nothing (harmless).

Never touches ``main``.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


class GitError(RuntimeError):
    """A git subprocess failed."""


@dataclass
class Commit:
    sha: str
    subject: str


@dataclass
class DiffStat:
    files_changed: int
    insertions: int
    deletions: int


def _run(args: Sequence[str], cwd: Path) -> str:
    proc = subprocess.run(
        list(args),
        cwd=str(cwd),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise GitError(
            f"git {' '.join(args)} failed ({proc.returncode}): {proc.stderr.strip()}"
        )
    return proc.stdout


class GitOps:
    """Git operations scoped to a single target repo."""

    def __init__(self, repo: Path, work_dir: Path) -> None:
        self.repo = Path(repo).resolve()
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _git(self, *args: str, cwd: Path | None = None) -> str:
        return _run(["git", *args], cwd or self.repo)

    def default_branch(self) -> str:
        """Best-effort current branch name of the target repo."""
        return self._git("rev-parse", "--abbrev-ref", "HEAD").strip()

    def create_worktree(self, feature: str) -> Path:
        """Create ``feature/<name>`` branch + worktree; return worktree path.

        Refuses to operate on ``main``: the new branch is always ``feature/*``.
        """
        branch = self.branch_name(feature)
        worktree = self.worktree_path(feature)
        if worktree.exists():
            raise GitError(f"worktree already exists: {worktree}")
        base = self._git("rev-parse", "--abbrev-ref", "HEAD").strip()
        # Create branch off current HEAD and add the worktree in one step.
        self._git("worktree", "add", "-b", branch, str(worktree), base)
        return worktree

    def remove_worktree(self, feature: str, *, delete_branch: bool = False) -> None:
        """Remove the worktree (and optionally the branch). Never touches main."""
        worktree = self.worktree_path(feature)
        if worktree.exists():
            self._git("worktree", "remove", "--force", str(worktree))
        if delete_branch:
            branch = self.branch_name(feature)
            if branch != "main":
                self._git("branch", "-D", branch)

    def remove_feature(self, feature: str) -> None:
        """Tear down a feature: remove its worktree and delete its branch.

        Safety: never deletes ``main`` or the repo's currently checked-out
        branch (git would refuse the latter anyway, but we guard explicitly).
        """
        branch = self.branch_name(feature)
        try:
            current = self.default_branch()
        except GitError:
            current = ""
        delete_branch = branch not in ("main", current)
        self.remove_worktree(feature, delete_branch=delete_branch)

    def commit(self, feature: str, paths: Sequence[str], message: str) -> Commit:
        """Stage ``paths`` inside the worktree and commit. Returns the commit."""
        worktree = self.worktree_path(feature)
        if not worktree.exists():
            raise GitError(f"worktree missing: {worktree}")
        self._git("add", "--", *paths, cwd=worktree)
        self._git("commit", "-m", message, cwd=worktree)
        sha = self._git("rev-parse", "HEAD", cwd=worktree).strip()
        return Commit(sha=sha[:12], subject=message.splitlines()[0])

    def commit_all(self, feature: str, message: str) -> Commit:
        """Stage every change in the worktree and commit."""
        return self.commit(feature, ["."], message)

    def list_commits(self, feature: str) -> list[Commit]:
        """Commits on the feature branch that are not on the base branch."""
        branch = self.branch_name(feature)
        base = self.default_branch()
        out = self._git(
            "log", "--format=%h\x1f%s", f"{base}..{branch}", cwd=self.repo
        )
        commits: list[Commit] = []
        for line in out.splitlines():
            if not line.strip():
                continue
            sha, _, subject = line.partition("\x1f")
            commits.append(Commit(sha=sha, subject=subject))
        return commits

    def diff_stat(self, feature: str) -> DiffStat:
        """Aggregate diff stats of the feature branch vs the base branch."""
        branch = self.branch_name(feature)
        base = self.default_branch()
        out = self._git("diff", "--numstat", f"{base}..{branch}", cwd=self.repo)
        files = ins = dele = 0
        for line in out.splitlines():
            if not line.strip():
                continue
            added, removed, _ = line.split("\t", 2)
            files += 1
            ins += int(added) if added.isdigit() else 0
            dele += int(removed) if removed.isdigit() else 0
        return DiffStat(files_changed=files, insertions=ins, deletions=dele)

    # --- name helpers -------------------------------------------------
    def branch_name(self, feature: str) -> str:
        return f"feature/{feature}"

    def worktree_path(self, feature: str) -> Path:
        return self.work_dir / feature
