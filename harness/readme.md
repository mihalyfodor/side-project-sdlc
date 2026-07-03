# Harness SDLC (autonomous variant)

An AI coding agent in a locked box — no access to your system except one approved connection. You approve the plan and the task list in a browser; it builds the feature unattended; nothing merges without a human. Verified: rough ticket to a tested, committed feature branch in **~4.5 minutes for about $0.02** in tokens (qwen3.6-35b via OpenRouter).

## What it looks like

![Spec review gate — approve the generated spec before any code](docs/img/spec-review.png)
*Explore gate: the sandbox writes `spec.md`; you refine and approve it in the browser.*

![Implementation running unattended, live output tail](docs/img/implementing.png)
*Implement loop: one fresh session per task, test-first, streaming its output live.*

![Terminal showing the finished feature branch and passing tests](docs/img/done.png)
*Done: test-gated commits on `feature/<name>`, ready to review in your own IDE.*

Same 3-phase, behavior-first process as [classic](../classic/readme.md), re-optimized for **autonomous, sandboxed runs** instead of interactive chat sessions.

## Motivation

The classic process assumes a human driving an interactive Sonnet-class session, reading each sub-agent reply, approving each step in chat. That works but keeps a person in the loop for mechanical work and pins you to one vendor's client.

The harness variant replaces the interactive session with **sandboxed autonomous [opencode](https://opencode.ai) runs**:

- **Blast radius = the current diff.** Each feature runs in its own git worktree; the container can only see and touch that worktree's files. A bad run is thrown away by deleting the branch — zero risk to `main`, zero risk to the host.
- **Permissions skipped safely.** Because the model runs inside a locked-down container with no host access, no network except through a proxy, and no `.git`, opencode runs with approval prompts disabled. The sandbox — not a human clicking "allow" — is the safety boundary.
- **Pluggable LLM backend.** opencode sees exactly one OpenAI-compatible provider (the proxy). Swap a local model for a frontier API by editing proxy config; no change to opencode, the harness, or the process docs.
- **Deterministic orchestration.** The SDLC itself (gates, phase order, TDD discipline) is enforced by a plain Python program, not by asking a model to behave. The model does bounded builder work; the harness does the process.

## Architecture

```
  ┌───────────┐   HTTP/SSE   ┌────────────────────┐
  │ Browser   │ ◄──────────► │ Host harness       │
  │ UI        │              │ (Python / FastAPI) │
  └───────────┘              └─────────┬──────────┘
                                       │ owns git worktrees,
                                       │ docker compose up/down,
                                       │ opencode server API calls
                                       ▼
        ┌─────────────────── docker compose ───────────────────┐
        │                                                       │
        │  ┌────────────────────┐        ┌───────────────────┐ │
        │  │ sandbox container  │        │ proxy container   │ │
        │  │ opencode serve     │  HTTP  │ OpenAI-compatible │ │
        │  │ :4096              │ ─────► │ :8000/v1          │ │
        │  │ /workspace (mount) │        │ holds API key     │ │
        │  └────────────────────┘        └─────────┬─────────┘ │
        │        internal network (internal: true) │           │
        │  ═══════════════════════════════════════ │ ═════════ │
        │                                           │ egress    │
        └───────────────────────────────────────────┼──────────┘
                                                     ▼
                                    ┌────────────────────────────┐
                                    │ LLM backend (pick one):    │
                                    │ • local llama-server on    │
                                    │   host (e.g. Qwen)         │
                                    │ • remote provider          │
                                    │   (Anthropic/OpenAI/…)     │
                                    └────────────────────────────┘
```

### Two Docker networks

| Network | Members | Egress | Purpose |
|---------|---------|--------|---------|
| `internal` (`internal: true`) | sandbox + proxy | none | opencode reaches the proxy and nothing else. No route to the internet, host, or other services. |
| egress | proxy only | yes | Only the proxy can reach the LLM backend. The sandbox has no path to it. |

The sandbox container is on `internal` only. It can talk to the proxy by service name and has no other route out. The proxy straddles both networks: it accepts requests on `internal` and makes outbound calls on the egress network.

### Pluggable backend

The proxy is OpenAI-compatible on **both** sides: opencode calls it as an OpenAI provider, and it forwards to whatever backend you configure.

- **Local:** a `llama-server` running on the host (e.g. a Qwen model). Keeps host-side speedups like `--spec-type draft-mtp` speculative decoding. **No Ollama** — direct `llama-server` for control over flags and throughput.
- **Remote:** any API provider — Anthropic, OpenAI, OpenRouter.

The **proxy holds the API key**. The sandboxed container never sees credentials — it only knows the proxy's URL. Key lives in a gitignored `.env` read by the proxy container.

## Key choices

- **No `.git` in the container mount.** The harness creates a git *worktree* per feature and mounts only the worktree tree at `/workspace`. A worktree's `.git` is a pointer file to the main repo's git dir — which is *not* mounted — so inside the container it resolves to nothing. opencode sees plain files, cannot run git, cannot reach history or other branches.
- **Harness owns all git ops.** Worktree create/remove, per-task commits, diff extraction, branch cleanup — all done by the host harness. opencode never commits.
- **opencode sees exactly one provider:** the proxy. No model selection, no vendor SDK, no keys inside the sandbox.
- **Permissions skipped, safely.** opencode runs fully autonomous (no approval prompts) because the container — locked filesystem, no `.git`, proxy-only network — is the blast-radius boundary, not human confirmation.

## Phases at a glance

1. **Ticket** — paste a rough feature description into the UI, pick the target git repo.
2. **Explore** — sandboxed opencode session reads the workspace and writes `spec.md`; you refine it with feedback until it's right. **Gate: you approve the spec.**
3. **Breakdown** — a session decomposes the spec into task `.md` files, each sized for one fresh 64K-context session. Edit them inline in the UI. **Gate: you approve the tasks.**
4. **Implement** — one fresh session per task: test-first, self-review, verify command. The harness reruns the verify command and the full test suite itself as ground truth — inside the sandbox container, not on the host; green → one commit per task, red → retry with error context, then halt + escalate.
5. **Done** — commits sit on `feature/<name>` in the target repo. Review the diff in your own IDE; merging is manual and yours.

Plan and tasks live as plain `.md` files in the worktree (`docs/feature/<name>/`) — opencode reads them natively, the UI renders the same files, no hidden database.

## Quickstart

```bash
# once: put your key in the gitignored env file
echo 'OPENROUTER_API_KEY=sk-...' >  sandbox/.env
echo 'OPENROUTER_MODEL=qwen/qwen3.6-35b-a3b' >> sandbox/.env

# run (from harness/)
cd runner && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && cd ..
COMPOSE_FILE=$PWD/sandbox/docker-compose.yml PATH="$PWD/runner/.venv/bin:$PATH" \
  runner/.venv/bin/python -m runner
# open http://127.0.0.1:7777 — pick any git repo in the form
```

Docker required. First feature start builds the sandbox + proxy images. Model is any OpenAI-compatible id offered by your backend; set `OPENROUTER_MODEL` (default `qwen/qwen3.6-35b-a3b` — cheap, fast, reliable tool-calling; verified end-to-end: 5 tasks, 7 tests, ~4.5 min ticket→done).

## Status & caveats

- **Working v1.** Verified end-to-end three times on the toy repo in [examples/](examples/README.md): ticket → spec → tasks → implemented tasks with tests → per-task commits → teardown, driven entirely through the UI (Playwright). Best run (qwen3.6-35b-a3b): 5 tasks, 7 tests, ~4.5 min ticket→done. Verbatim artifacts from that run — spec, task files, commit list — are in [examples/sample-run/](examples/sample-run/README.md).
- The harness guards the process, not code quality: models can still write thin tests or rewrite existing ones. The full-suite gate catches breakage, not deletion. Protecting existing test files is the next hardening step.
- Feature state survives a restart: it's derived from the worktree files, git log, and a small `<work_dir>/<name>.state.json` checkpoint, so the harness can resume a feature after a process restart rather than resetting it.
- Very slow models (queued OpenRouter routes) will trip the 15-minute per-session budget by design.

## Docs

- Full process: [docs/process.md](docs/process.md)
- Component build guide: [docs/harness-spec.md](docs/harness-spec.md)
- Sandbox isolation details + verification: [sandbox/README.md](sandbox/README.md)
