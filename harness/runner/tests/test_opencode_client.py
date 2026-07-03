"""Tests for the pure static parsing helpers on OpencodeClient:
``_delta_from_part`` (delta vs full-snapshot handling) and ``_extract_text``
(pulling assistant text out of a POST /message response body).

These touch no network — only the static parsing logic."""

from runner.opencode_client import OpencodeClient


# --- _delta_from_part -------------------------------------------------
def test_delta_field_used_verbatim() -> None:
    part = {"id": "p1", "text": "ignored full text"}
    props = {"delta": "hello"}
    snap: dict[str, str] = {}
    # An explicit delta wins over snapshot diffing.
    assert OpencodeClient._delta_from_part(part, props, snap) == "hello"


def test_full_snapshot_diff_emits_only_new_suffix() -> None:
    snap: dict[str, str] = {}
    first = OpencodeClient._delta_from_part(
        {"id": "p1", "text": "Hello"}, {}, snap
    )
    assert first == "Hello"
    # Second snapshot extends the first -> only the new suffix is emitted.
    second = OpencodeClient._delta_from_part(
        {"id": "p1", "text": "Hello world"}, {}, snap
    )
    assert second == " world"
    assert snap["p1"] == "Hello world"


def test_snapshot_reset_emits_whole_text() -> None:
    snap = {"p1": "previous long text"}
    # New snapshot does NOT start with the previous -> emit the whole thing.
    out = OpencodeClient._delta_from_part(
        {"id": "p1", "text": "brand new"}, {}, snap
    )
    assert out == "brand new"


def test_delta_diff_per_part_id_independent() -> None:
    snap: dict[str, str] = {}
    OpencodeClient._delta_from_part({"id": "a", "text": "AA"}, {}, snap)
    # A different part id starts fresh.
    out = OpencodeClient._delta_from_part({"id": "b", "text": "BB"}, {}, snap)
    assert out == "BB"


def test_empty_delta_falls_through_to_snapshot() -> None:
    # Falsy delta ("") is ignored; snapshot diffing takes over.
    snap: dict[str, str] = {}
    out = OpencodeClient._delta_from_part(
        {"id": "p1", "text": "text"}, {"delta": ""}, snap
    )
    assert out == "text"


# --- _extract_text ----------------------------------------------------
def test_extract_text_concatenates_text_parts() -> None:
    data = {
        "parts": [
            {"type": "text", "text": "foo "},
            {"type": "text", "text": "bar"},
        ]
    }
    assert OpencodeClient._extract_text(data) == "foo bar"


def test_extract_text_ignores_non_text_parts() -> None:
    data = {
        "parts": [
            {"type": "tool", "text": "should be ignored"},
            {"type": "text", "text": "kept"},
            {"type": "reasoning", "text": "also ignored"},
        ]
    }
    assert OpencodeClient._extract_text(data) == "kept"


def test_extract_text_no_parts_returns_empty() -> None:
    assert OpencodeClient._extract_text({}) == ""
    assert OpencodeClient._extract_text({"parts": None}) == ""


def test_extract_text_tolerates_malformed_part_entries() -> None:
    data = {"parts": [{"type": "text"}, "not-a-dict", {"type": "text", "text": "ok"}]}
    assert OpencodeClient._extract_text(data) == "ok"
