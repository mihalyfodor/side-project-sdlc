# Harness Spec — component build guide

Build guide for the harness described in [readme.md](../readme.md) and driven by the process in [process.md](process.md). Pragmatic; enough to build from.

## Components

### Web UI
Single page served by the harness. One screen, driven through the state machine below:

1. **Ticket box** — paste a ticket / rough description; kicks off a feature.
2. **Spec render + approve** — renders `spec.md`; user comments to re-run explore, or approves (Explore gate).
3. **Task list render/edit + approve** — renders `tasks/NN-*.md`; user edits, reorders, splits, merges; approves (Breakdown gate).
4. **Per-task progress** — for the running task: Status + **live opencode output tail via SSE**.
5. **Done summary** — commit list + any escalations.

**Explicitly NO merge view and NO diff view.** Review and merge happen in the user's own IDE. The UI drives the process; it is not a code-review tool.

### opencode client
Talks to opencode in **server/API mode** (`opencode serve`, HTTP on `:4096`). Never scrapes the TUI. Creates a session, sends the task prompt, streams output (for the SSE tail), collects the result.

### Git manager
- Worktree per feature (`git worktree add` off `feature/<name>`).
- One commit per green task on the feature branch.
- Diff extraction (for the done summary / logs).
- Branch + worktree teardown on drop.
- Only the worktree tree is mounted into the sandbox — never the repo's `.git` dir.

### Sandbox lifecycle
`docker compose up` at feature start, `down` at feature end (or drop). Brings up the sandbox + proxy containers on the two networks. Health-checks opencode (`:4096`) and proxy (`:8000/v1`) before dispatching tasks.

### LLM proxy config
Selects the backend (local `llama-server` on host, or a remote provider). OpenAI-compatible in and out. **API key lives in a gitignored `.env`** read by the proxy container only — never passed to the sandbox.

### Budget / retry tracker
Per-task and per-feature counters: retries used (against the N-retry limit) and token/cost spend. Feeds the failure ladder (retry → task halt → feature halt) and the done summary.

### Done-summary generator
Assembles the final UI panel: ordered commit list (one per task), tasks that ended `failed`, and escalation notes.

## State machine

```
ticket ─► spec ──(gate)──► tasks ──(gate)──► implement loop ─► done
                                              │  ▲
                                              └──┘ sequential, one session per task
```

State is **derived from `.md` files + git**, not stored separately:
- feature exists ⇔ worktree + `docs/feature/<name>/spec.md` exist
- spec approved ⇔ harness-recorded gate flag (small state file) + spec present
- task state ⇔ each task file's `Status` field
- implement progress ⇔ commits on `feature/<name>` + task Statuses

The harness **core is headless-drivable** — the UI is one client over the same API; the process can run without a browser.

## Reference layout

```
harness/
  runner/            # Python FastAPI: UI serving, opencode client,
                     # git manager, sandbox lifecycle, trackers, state machine
  sandbox/
    Dockerfile       # sandbox image: opencode + toolchain
    docker-compose.yml
    proxy/           # OpenAI-compatible proxy (backend select, key from .env)
    .env             # gitignored — holds the LLM API key
  ui/                # single-page front end (served by runner)
  examples/
    hello-target/    # sample target project to exercise the flow
```

The target project under development is mounted at **`/workspace`** in the sandbox container.

## Interface contract

| Endpoint | Where | Protocol |
|----------|-------|----------|
| `http://proxy:8000/v1` | inside compose `internal` network | OpenAI-compatible; the only provider opencode sees |
| `opencode serve` on `:4096` | sandbox container | opencode server API; harness client target |
| `/workspace` | sandbox container mount | the target project's git worktree (no `.git` reachable) |

- opencode is configured with a single provider pointing at `http://proxy:8000/v1`.
- The proxy forwards to the selected backend and injects the API key from `.env`.
- The sandbox has no network route except to `proxy` (see the two-network setup in [readme.md](../readme.md)); permissions are skipped because the sandbox is the boundary.
