# Implement `greet_many(names)` with tests
Status: done

## Goal
Append `greet_many(names)` to `src/greet.py` so it maps each name through `greet()`, and add 2 regression tests.

## Files
- `src/greet.py` (existing — append)
- `tests/test_greet.py` (existing — append)

## Verify
`python3 -m pytest tests/test_greet.py -v`

## Description
Write tests first, then implement.

Tests to append to `tests/test_greet.py` (import `greet_many` from `src.greet`):
1. `greet_many(["Alice", "Bob"])` returns `["Hello, Alice!", "Hello, Bob!"]` — covers spec item 3.
2. `greet_many([])` returns `[]` — covers spec item 4.

Keep the existing `test_greet_returns_hello_message` intact (spec item 5: `greet()` unchanged).

Then append to `src/greet.py`:
```python
def greet_many(names):
    return [greet(n) for n in names]
```

Run `python3 -m pytest tests/test_greet.py -v` to confirm all 3 tests pass.
