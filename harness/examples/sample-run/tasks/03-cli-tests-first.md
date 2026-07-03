# Implement standalone CLI tests for `greet` + `farewell` chain
Status: done

## Goal
Create NEW `tests/test_cli.py` with 1–2 tests that run the CLI as a subprocess and verify stdout.

## Files
- `tests/test_cli.py` (**NEW**)

## Verify
`python3 -m pytest tests/test_cli.py -v`

## Description
Write tests first. Tests must invoke the CLI via `subprocess.run` (no running server needed).

Tests (in `tests/test_cli.py`):
1. `python3 -m src.cli Alice` — capture stdout; verify it contains `"Hello, Alice!"` and `"Goodbye, Alice!"` on separate lines (newline-terminated). Covers spec item 6.
2. `python3 -m src.cli` with no arguments — capture stdout; verify it contains `"Hello, !"` and `"Goodbye, !"`. Exit code must be 0. Covers spec item 7 and item 8.

Then implement `src/cli.py` (NEW):
```python
import sys
from src.greet import greet
from src.farewell import farewell

def main():
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    print(greet(name))
    print(farewell(name))

if __name__ == "__main__":
    main()
```

Run `python3 -m pytest tests/test_cli.py -v` to confirm tests pass.
