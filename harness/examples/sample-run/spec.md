# Feature: Farewell + multi-greet + CLI

## Problem

The greeting library only has `greet(name)` returning `"Hello, <name>!"`.
We need: a matching farewell, the ability to greet many names, and a tiny
CLI that chains both.

## Affected files

| File | Status |
|------|--------|
| `src/greet.py` | existing — append `greet_many` |
| `src/farewell.py` | **NEW** |
| `src/cli.py` | **NEW** |
| `tests/test_greet.py` | existing — add `greet_many` tests |
| `tests/test_farewell.py` | **NEW** |
| `tests/test_cli.py` | **NEW** |

## Intended behavior (observable, testable)

### 1. `src/farewell.py` — `farewell(name)`

1. `farewell("Alice")` returns `"Goodbye, Alice!"`
2. `farewell("")` returns `"Goodbye, !"`.

### 2. `src/greet.py` — `greet_many(names)`

3. `greet(["Alice", "Bob"])` returns `["Hello, Alice!", "Hello, Bob!"]`
4. `greet_many([])` returns `[]`
5. The existing `greet(name)` function is unchanged.

### 3. `src/cli.py` — CLI entry

6. `python3 -m src.cli <name>` prints `"Hello, <name>!"` then `"Goodbye, <name>!"` (each on its own line, newline-terminated)
7. No arguments prints both messages for an empty string (same as calling each function with `""`)
8. Exit code is 0 on success.

## Test plan

- `tests/test_farewell.py` — 2 tests covering items 1-2.
- `tests/test_greet.py` — append 2 tests covering items 3-4 (keep existing `test_greet_returns_hello_message`).
- `tests/test_cli.py` — 1–2 tests covering item 6 (stdout capture) and item 8.

## Risks

- CLI must use `sys.argv` or `argparse` to read a single positional name; keep it barebones.
- Package-level `__main__.py` is **NOT** required for `-m src.cli`; the module is invoked directly.
