# Final integration — run all tests together
Status: done

## Goal
Confirm all five test files pass as a suite with no other tasks pending.

## Files
- All files under `src/` and `tests/`

## Verify
`python3 -m pytest tests/ -v`

## Description
No code changes. Run the full test suite to confirm everything works end-to-end:

```
python3 -m pytest tests/ -v
```

Expected:
- `tests/test_farewell.py` — 2 tests pass
- `tests/test_greet.py` — 3 tests pass (1 existing + 2 appended)
- `tests/test_cli.py` — 1–2 tests pass

All exit codes must be 0.
