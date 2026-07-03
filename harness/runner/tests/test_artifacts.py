from pathlib import Path

import pytest

from runner import artifacts
from runner.artifacts import Task


def test_write_and_list_roundtrip(tmp_path: Path) -> None:
    task = Task(
        number=1,
        slug="add-greet",
        title="Add greet function",
        status="pending",
        goal="Return a greeting",
        files="src/greet.py",
        verify="python3 -m pytest tests/test_greet.py",
        description="Write test then impl.",
    )
    artifacts.write_task(tmp_path, "hello", task)

    tasks = artifacts.list_tasks(tmp_path, "hello")
    assert len(tasks) == 1
    got = tasks[0]
    assert got.number == 1
    assert got.slug == "add-greet"
    assert got.title == "Add greet function"
    assert got.status == "pending"
    assert got.goal == "Return a greeting"
    assert got.verify == "python3 -m pytest tests/test_greet.py"
    assert got.description == "Write test then impl."


def test_parse_tolerates_missing_sections() -> None:
    text = "# Just a title\nStatus: in_progress\n## Goal\nDo the thing\n"
    task = artifacts.parse_task(text, number=2, slug="x")
    assert task.title == "Just a title"
    assert task.status == "in_progress"
    assert task.goal == "Do the thing"
    assert task.verify == ""


def test_parse_defaults_status_to_pending() -> None:
    task = artifacts.parse_task("# T\n## Goal\ng\n")
    assert task.status == "pending"


def test_set_task_status_updates_file(tmp_path: Path) -> None:
    artifacts.write_task(
        tmp_path,
        "hello",
        Task(number=3, slug="s", title="T", verify="true"),
    )
    artifacts.set_task_status(tmp_path, "hello", 3, "done")
    tasks = artifacts.list_tasks(tmp_path, "hello")
    assert tasks[0].status == "done"


def test_set_task_status_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        artifacts.set_task_status(tmp_path, "hello", 99, "done")


def test_spec_roundtrip(tmp_path: Path) -> None:
    assert artifacts.read_spec(tmp_path, "hello") == ""
    artifacts.write_spec(tmp_path, "hello", "# Spec\nbody")
    assert artifacts.read_spec(tmp_path, "hello") == "# Spec\nbody"


def test_list_tasks_sorted_and_filters_nonmatching(tmp_path: Path) -> None:
    d = artifacts.tasks_dir(tmp_path, "hello")
    d.mkdir(parents=True)
    (d / "02-b.md").write_text("# B\nStatus: pending\n")
    (d / "01-a.md").write_text("# A\nStatus: pending\n")
    (d / "notes.md").write_text("# ignore me\n")
    tasks = artifacts.list_tasks(tmp_path, "hello")
    assert [t.number for t in tasks] == [1, 2]
