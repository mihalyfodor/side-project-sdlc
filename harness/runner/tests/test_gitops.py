import subprocess
from pathlib import Path

import pytest

from runner.gitops import GitOps, GitError


def _init_repo(path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=str(path), check=True,
                       capture_output=True, text=True)

    git("init", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "Test")
    (path / "README.md").write_text("hello\n")
    git("add", ".")
    git("commit", "-m", "initial")


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "target"
    r.mkdir()
    _init_repo(r)
    return r


@pytest.fixture()
def ops(repo: Path, tmp_path: Path) -> GitOps:
    return GitOps(repo, tmp_path / "work")


def test_create_worktree_makes_branch_and_dir(ops: GitOps) -> None:
    wt = ops.create_worktree("cool-feature")
    assert wt.exists()
    assert (wt / "README.md").exists()
    # worktree has a .git *file* pointer, not a dir
    assert (wt / ".git").is_file()
    branches = subprocess.run(
        ["git", "branch"], cwd=str(ops.repo), capture_output=True, text=True
    ).stdout
    assert "feature/cool-feature" in branches


def test_commit_and_list_commits(ops: GitOps) -> None:
    wt = ops.create_worktree("feat")
    (wt / "new.txt").write_text("data\n")
    commit = ops.commit("feat", ["new.txt"], "Task 01: add file")
    assert commit.subject == "Task 01: add file"

    commits = ops.list_commits("feat")
    assert len(commits) == 1
    assert commits[0].subject == "Task 01: add file"


def test_commit_all_and_diff_stat(ops: GitOps) -> None:
    wt = ops.create_worktree("feat")
    (wt / "a.txt").write_text("one\ntwo\n")
    ops.commit_all("feat", "Task 01: two lines")
    stat = ops.diff_stat("feat")
    assert stat.files_changed == 1
    assert stat.insertions == 2
    assert stat.deletions == 0


def test_main_branch_untouched(ops: GitOps) -> None:
    ops.create_worktree("feat")
    wt = ops.worktree_path("feat")
    (wt / "x.txt").write_text("x\n")
    ops.commit_all("feat", "Task 01: x")
    # main still has only the initial commit
    log = subprocess.run(
        ["git", "log", "--oneline", "main"],
        cwd=str(ops.repo), capture_output=True, text=True,
    ).stdout.strip().splitlines()
    assert len(log) == 1


def test_remove_worktree_and_branch(ops: GitOps) -> None:
    ops.create_worktree("feat")
    ops.remove_worktree("feat", delete_branch=True)
    assert not ops.worktree_path("feat").exists()
    branches = subprocess.run(
        ["git", "branch"], cwd=str(ops.repo), capture_output=True, text=True
    ).stdout
    assert "feature/feat" not in branches


def test_duplicate_worktree_raises(ops: GitOps) -> None:
    ops.create_worktree("feat")
    with pytest.raises(GitError):
        ops.create_worktree("feat")
