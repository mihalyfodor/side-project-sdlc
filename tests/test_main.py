"""Tests for scope_guard.main."""

import os
import tempfile
from unittest import mock

from scope_guard.main import check_scope, main


def test_all_files_in_scope():
    """Scenario 7: all staged files in scope — exits 0."""
    violations = check_scope(
        ["src/main.py", "src/utils.py"],
        ["src/main.py", "src/utils.py"],
        "docs/01-feature.md",
    )
    assert violations == []


def test_out_of_scope_file():
    """Scenario 8: out-of-scope file detected."""
    violations = check_scope(
        ["src/main.py", "config/secret.yaml"],
        ["src/main.py"],
        "docs/01-feature.md",
    )
    assert violations == ["config/secret.yaml"]


def test_glob_match():
    """Scenario 9: glob pattern matches file in same directory."""
    violations = check_scope(
        ["src/helpers.py"],
        ["src/*.py"],
        "docs/01-feature.md",
    )
    assert violations == []


def test_glob_does_not_match_subdirectories():
    """Scenario 10: src/*.py does not match src/sub/deep.py."""
    violations = check_scope(
        ["src/sub/deep.py"],
        ["src/*.py"],
        "docs/01-feature.md",
    )
    assert violations == ["src/sub/deep.py"]


def _make_prd(content: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".md", dir="docs")
    os.write(fd, content.encode())
    os.close(fd)
    return path


@mock.patch("scope_guard.main.get_branch", return_value="main")
def test_not_on_feature_branch(mock_branch, capsys):
    """Scenario 11: on main — exits 0 silently."""
    assert main() == 0
    assert capsys.readouterr().out == ""


@mock.patch("scope_guard.main.get_staged_files", return_value=["src/main.py"])
@mock.patch("scope_guard.main.resolve_prd", return_value=[])
@mock.patch("scope_guard.main.get_branch", return_value="feature/foo")
def test_no_matching_prd(mock_branch, mock_prd, mock_staged, capsys):
    """Scenario 12: no matching PRD — exits 0 with skip message."""
    assert main() == 0
    output = capsys.readouterr().out
    assert "skipping" in output


@mock.patch("scope_guard.main.resolve_prd", return_value=["docs/01-auth.md", "docs/02-auth.md"])
@mock.patch("scope_guard.main.get_branch", return_value="feature/auth")
def test_multiple_prds_match(mock_branch, mock_prd, capsys):
    """Scenario 13: multiple PRDs match — exits 1 with error."""
    assert main() == 1
    output = capsys.readouterr().out
    assert "docs/01-auth.md" in output
    assert "docs/02-auth.md" in output


@mock.patch("scope_guard.main.get_staged_files", return_value=["src/main.py"])
@mock.patch("scope_guard.main.parse_scope", return_value=[])
@mock.patch("scope_guard.main.resolve_prd", return_value=["docs/01-foo.md"])
@mock.patch("scope_guard.main.get_branch", return_value="feature/foo")
def test_prd_no_scope_section(mock_branch, mock_prd, mock_parse, mock_staged, capsys):
    """Scenario 14: PRD with no scope section — exits 0 with skip."""
    assert main() == 0
    output = capsys.readouterr().out
    assert "skipping" in output


def test_allow_listed_files():
    """Scenario 15: .gitignore and .gitattributes are always allowed."""
    violations = check_scope(
        [".gitignore", ".gitattributes", "src/main.py"],
        ["src/main.py"],
        "docs/01-feature.md",
    )
    assert violations == []


def test_mixed_in_and_out_of_scope():
    """Scenario 16: only out-of-scope files are listed."""
    violations = check_scope(
        ["src/main.py", "src/utils.py", "config/bad.yaml"],
        ["src/main.py", "src/utils.py"],
        "docs/01-feature.md",
    )
    assert violations == ["config/bad.yaml"]


def test_prd_file_always_allowed():
    """Scenario 17: the PRD file itself is always allowed."""
    violations = check_scope(
        ["docs/01-feature.md", "src/main.py"],
        ["src/main.py"],
        "docs/01-feature.md",
    )
    assert violations == []
