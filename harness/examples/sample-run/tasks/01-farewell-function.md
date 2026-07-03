# Implement `farewell(name)` with tests
Status: done

## Goal
Create NEW `src/farewell.py` exporting `farewell(name) -> "Goodbye, <name>!"` and add 2 tests.

## Files
- `src/farewell.py` (**NEW**)
- `tests/test_farewell.py` (**NEW**)

## Verify
`python3 -m pytest tests/test_farewell.py -v`

## Description
Write tests first, then implement.

Tests (in `tests/test_farewell.py`):
1. `farewell("Alice")` returns `"Goodbye, Alice!"` — covers spec item 1.
2. `farewell("")` returns `"Goodbye, !"`. — covers spec item 2.

Then implement `src/farewell.py` (NEW file):
```python
def farewell(name):
    return f"Goodbye, {name}!"
```

Run `python3 -m pytest tests/test_farewell.py -v` to confirm both tests pass.
