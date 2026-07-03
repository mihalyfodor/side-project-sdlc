"""Tests for the tiny JSON checkpoint module: write/read/delete, missing-file
behavior, corrupt-JSON tolerance and discovery."""

from pathlib import Path

from runner import checkpoint


def test_write_then_read_round_trip(tmp_path: Path) -> None:
    data = {"name": "feat", "phase": "IMPLEMENTING", "n": 3}
    path = checkpoint.write_checkpoint(tmp_path, "feat", data)
    assert path == checkpoint.checkpoint_path(tmp_path, "feat")
    assert path.exists()
    assert checkpoint.read_checkpoint(path) == data


def test_write_creates_missing_work_dir(tmp_path: Path) -> None:
    nested = tmp_path / "does" / "not" / "exist"
    checkpoint.write_checkpoint(nested, "feat", {"name": "feat"})
    assert checkpoint.checkpoint_path(nested, "feat").exists()


def test_write_leaves_no_tmp_file(tmp_path: Path) -> None:
    # The atomic write should rename the .tmp into place, not leave it behind.
    checkpoint.write_checkpoint(tmp_path, "feat", {"name": "feat"})
    assert list(tmp_path.glob("*.tmp")) == []


def test_read_missing_returns_none(tmp_path: Path) -> None:
    assert checkpoint.read_checkpoint(tmp_path / "nope.state.json") is None


def test_read_corrupt_json_returns_none(tmp_path: Path) -> None:
    # Module tolerates corrupt JSON by returning None (documented behavior).
    p = tmp_path / "feat.state.json"
    p.write_text("{not valid json", encoding="utf-8")
    assert checkpoint.read_checkpoint(p) is None


def test_find_checkpoints_sorted(tmp_path: Path) -> None:
    checkpoint.write_checkpoint(tmp_path, "bbb", {"name": "bbb"})
    checkpoint.write_checkpoint(tmp_path, "aaa", {"name": "aaa"})
    (tmp_path / "unrelated.json").write_text("{}", encoding="utf-8")
    found = checkpoint.find_checkpoints(tmp_path)
    assert [p.name for p in found] == ["aaa.state.json", "bbb.state.json"]


def test_find_checkpoints_missing_dir_returns_empty(tmp_path: Path) -> None:
    assert checkpoint.find_checkpoints(tmp_path / "nope") == []


def test_delete_checkpoint(tmp_path: Path) -> None:
    checkpoint.write_checkpoint(tmp_path, "feat", {"name": "feat"})
    checkpoint.delete_checkpoint(tmp_path, "feat")
    assert not checkpoint.checkpoint_path(tmp_path, "feat").exists()


def test_delete_missing_checkpoint_is_noop(tmp_path: Path) -> None:
    # Deleting a checkpoint that was never written must not raise.
    checkpoint.delete_checkpoint(tmp_path, "never")
