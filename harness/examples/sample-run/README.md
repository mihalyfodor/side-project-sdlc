# Sample run — `farewell`

Verbatim artifacts from a verified end-to-end harness run against the toy
[`hello-target`](../hello-target) project. Nothing here is hand-edited: the
`spec.md` and `tasks/*.md` are exactly what the sandboxed opencode sessions
produced and what the human approved at each gate.

## The ticket

The rough description pasted into the UI to kick off the feature:

> Extend the greeting library.
> 1) Add `farewell(name)` returning `"Goodbye, <name>!"`.
> 2) Add `greet_many(names)` returning a list of greetings, one per name.
> 3) Add a tiny CLI that, given a name, prints the greeting then the farewell.

From that, the Explore session wrote [`spec.md`](spec.md) (8 observable
behaviors), and the Breakdown session decomposed it into the five task files
under [`tasks/`](tasks) — each sized for one fresh session.

## Result

Five test-gated commits on `feature/farewell` in the target repo
(`git -C harness/examples/hello-target log --oneline feature/farewell`):

```
03a51ff Task 05: Final integration — run all tests together
b572071 Task 04: Implement CLI module `src/cli.py`
815bfe8 Task 03: Implement standalone CLI tests for `greet` + `farewell` chain
707f311 Task 02: Implement `greet_many(names)` with tests
03fa32a Task 01: Implement `farewell(name)` with tests
718e605 Initial commit: hello-target toy project
```

- **Tests:** 7 passed (full suite green at every gate).
- **Wall clock:** ~4.5 min, ticket → done.
- **Model:** `qwen/qwen3.6-35b-a3b` via OpenRouter, ~$0.02 in tokens.
