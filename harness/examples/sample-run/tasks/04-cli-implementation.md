# Implement CLI module `src/cli.py`
Status: done

## Goal
Create NEW `src/cli.py` that reads an optional name from `sys.argv` and prints `greet` then `farewell`, matching the tests in `tests/test_cli.py`.

## Files
- `src/cli.py` (**NEW**)

## Verify
`python3 -m pytest tests/test_cli.py -v`

## Description
This task implements the CLI module referenced by the tests from Task 03.

Create `src/cli.py`:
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

Verify by running `python3 -m pytest tests/test_cli.py -v` — the CLI tests from Task 03 should pass.

Also verify end-to-end manually:
- `python3 -m src.cli Alice` prints `"Hello, Alice!"` then `"Goodbye, Alice!"`
- `python3 -m src.cli` prints `"Hello, !"` then `"Goodbye, !"`
- Exit code is 0 in both cases.
