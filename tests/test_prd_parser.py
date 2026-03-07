"""Tests for scope_guard.prd_parser."""

import os
import tempfile

from scope_guard.prd_parser import parse_scope


def _write_prd(content: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".md")
    os.write(fd, content.encode())
    os.close(fd)
    return path


def test_parses_well_formed_prd():
    """Scenario 1: given 3 file entries, returns exactly those 3 paths."""
    prd = _write_prd(
        "# My PRD\n\n"
        "## Files in Scope\n\n"
        "- src/main.py\n"
        "- src/utils.py\n"
        "- tests/test_main.py\n"
    )
    assert parse_scope(prd) == ["src/main.py", "src/utils.py", "tests/test_main.py"]
    os.unlink(prd)


def test_strips_leading_dash_and_whitespace():
    """Scenario 2: strips '- ' and trailing whitespace."""
    prd = _write_prd(
        "## Files in Scope\n"
        "- src/main.py \n"
        "-  src/utils.py\n"
    )
    assert parse_scope(prd) == ["src/main.py", "src/utils.py"]
    os.unlink(prd)


def test_stops_at_next_heading():
    """Scenario 3: only returns entries from Files in Scope, not Out of Scope."""
    prd = _write_prd(
        "## Files in Scope\n"
        "- src/main.py\n"
        "\n"
        "## Out of Scope\n"
        "- src/secret.py\n"
    )
    assert parse_scope(prd) == ["src/main.py"]
    os.unlink(prd)


def test_returns_empty_list_when_section_missing():
    """Scenario 4: no '## Files in Scope' heading returns empty list."""
    prd = _write_prd(
        "# My PRD\n\n"
        "## Overview\n"
        "Some text.\n"
    )
    assert parse_scope(prd) == []
    os.unlink(prd)


def test_skips_blank_lines():
    """Scenario 5: blank lines between entries are skipped."""
    prd = _write_prd(
        "## Files in Scope\n"
        "- src/a.py\n"
        "\n"
        "\n"
        "- src/b.py\n"
    )
    assert parse_scope(prd) == ["src/a.py", "src/b.py"]
    os.unlink(prd)


def test_handles_glob_patterns_as_plain_strings():
    """Scenario 6: glob patterns are returned literally."""
    prd = _write_prd(
        "## Files in Scope\n"
        "- src/*.py\n"
        "- tests/**/*.py\n"
    )
    assert parse_scope(prd) == ["src/*.py", "tests/**/*.py"]
    os.unlink(prd)
