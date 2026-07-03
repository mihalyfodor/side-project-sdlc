# Development Process (Harness variant)

Small-scale personal apps. Pragmatic, no over-engineering. Same spine as the [classic process](../../classic/docs/process.md) — Exploration → Implementation → Refactoring, behavioral TDD, `should_` test naming, a PRD-like spec, quality gates between phases — re-optimized for **autonomous sandboxed execution** instead of interactive chat.

The difference from classic: the orchestrator is a **deterministic program** (the harness), not a model, and each unit of work is a **fresh sandboxed opencode session**, not turns in one long chat.

## Roles

| Role | Who | Tier | Responsibility |
|------|-----|------|----------------|
| Architect | Human (you) | Human | Approves at every gate. Edits spec/tasks in the UI. Does final manual review in own IDE. Merges manually. |
| Harness | Python program | Orchestrator (deterministic) | Enforces the SDLC: phase order, gates, TDD discipline. Drives flow via the web UI. Owns all git ops. Never writes code. |
| opencode session | Model (Builder tier) | Builder | One fresh sandboxed session per task. Explores, plans, or implements+self-reviews+tests a single task. Sees only the proxy and `/workspace`. |

The Architect role is never delegated to a model. The Harness role is a program, not a prompt — the SDLC does not depend on a model "choosing" to follow it.

Assume the Builder model is **Sonnet-equivalent** at 64K context. Do not size tasks for a weaker model.

## Flow

```
(1) ticket ─► (2) Explore ─► GATE ─► (3) Breakdown ─► GATE ─► (4) Implement ─► (5) Done
              (opencode)    approve   (opencode)      approve   (opencode ×N)    manual merge
              iterate        spec                     tasks     one per task
```

### (1) Ticket
User pastes a ticket or rough description into the UI. Harness creates `feature/<name>` and a git worktree for it.

### (2) Explore
Repeated sandboxed opencode **explore** sessions read the code in `/workspace` and draft a spec. User and harness iterate — user comments, harness re-runs explore with the added context — until the spec is right.

**GATE:** user approves the spec in the UI. Harness advances the feature state.

### (3) Breakdown
One opencode **planning** session decomposes the approved spec into tasks. Each task is sized to fit **one session at 64K context** with a Sonnet-equivalent model — a single goal, a bounded file set, one behavior's worth of work. User edits, reorders, splits, or merges tasks in the UI.

**GATE:** user approves the task list.

### (4) Implement
Tasks run **sequentially**. Each task is **one fresh opencode session** that, within that single session:

1. writes the behavioral test first (RED) — `should_` naming,
2. implements until green (GREEN),
3. self-reviews its own diff,
4. runs the test suite (VERIFY).

Ground truth is the harness, not the session's self-report: after the session claims green, the harness **reruns the task's `Verify` command inside the sandbox container** (against `/workspace`, never on the host) and only then decides.

- **Green** → harness commits the worktree: **one commit per task** on `feature/<name>`, task Status → `done`.
- **Red** after N retries, or an escalation trigger fires → **halt**, surface in the UI, task Status → `failed`. See Failure ladder.

The harness moves to the next task only after the current one is committed green.

### (5) Done
All tasks committed on the feature branch. UI shows a done summary (commit list + any escalations). User reviews the branch in their own IDE and **merges manually**. The harness never merges.

## Artifacts

All process state is plain `.md` in the worktree — **single source of truth**. opencode reads these files naturally; the UI renders the same files; there is no separate database.

```
docs/feature/<name>/
  spec.md                  # the approved spec (PRD-equivalent)
  tasks/
    01-<slug>.md           # one file per task
    02-<slug>.md
    ...
```

Each task file carries a **Status** field:

```
Status: pending | in_progress | done | failed
```

Spec structure mirrors the classic PRD: overview, user stories, UI/UX, technical approach + decisions, data/state shape, behaviors (`should_` + type: api | playwright), out of scope.

Task file structure (planning session emits, user edits):

```
Status: pending
Behavior: <should_name this task delivers>
Goal: <one sentence>
Modify: [files]
Read: [files]
Verify: <single test command>
Out of scope: [list]
```

## Refactoring phase

After implementation, refactoring runs through the **same flow** as additional queued tasks. Classic categories apply: `rename`, `extract`, `inline`, `dedupe`, `dead-code-removal`. Each becomes a task file (`Goal:` prefixed with the category), queued and run one-session-each like any implement task. Rule unchanged: tests stay green, no observable behavior change; if a behavioral test must change, that is a spec change, not a refactor.

## Context discipline

Classic optimizes for prompt-cache hits across a long chat. The harness instead uses **a fresh session per task, always** — no shared context to cache or corrupt.

- **On API backends** this is the cost control: each session carries only its task file + the files it reads, never the whole feature history. Cost scales with task size, not feature length.
- **On local backends** this is the speed control. Long context is expensive on a local model: measured **37.6 tok/s at short context vs 17.1 tok/s at 64K**, with **~208s just to ingest a 64K prompt** on local Qwen. Keeping each session small keeps it fast.
- Route a genuinely large-context task (one that cannot be sized down to fit 64K comfortably) to a **bigger model or backend** by pointing the proxy at it for that run — do not stuff a small local model with 64K.

The Breakdown gate exists partly to enforce this: a task that will not fit one session should be split before it runs.

## Failure ladder

Escalation climbs three rungs:

1. **retry-with-error-context** — task session went red. Re-run the same task, appending the failing test output / error to the session. Up to N retries (harness config).
2. **task halt** — after N retries, or an escalation trigger (touches 3+ subsystems, ambiguous spec, repeated same-root-cause failure). Task Status → `failed`, surfaced in UI. Feature pauses at this task.
3. **feature halt** — user decides the branch is not worth continuing.

Triage mirrors classic "manual testing finds issues":

- **Small fix** — user tweaks the spec/task in the UI, harness re-runs the task.
- **Follow-up spec** — the problem is a real requirement gap. User writes a follow-up spec; new tasks queue through the normal flow.
- **Drop the branch** — tests flaky, repeated regressions, or requirements still unclear. Delete `feature/<name>` and its worktree. **Blast radius zero** — `main` never saw it.

## Git

- Harness commits **once per green task** on `feature/<name>`.
- Harness **never touches `main`** and never merges.
- A worktree per feature; the container mounts the worktree tree only (no `.git` reaches the sandbox — see [readme](../readme.md)).
- **Bad branch = delete it.** The worktree and branch are the entire footprint; removing them leaves the host and `main` untouched. Blast radius = the current diff, always.
- **User merges manually** after reviewing the feature branch in their own IDE.
