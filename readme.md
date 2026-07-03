# Side Project SDLC

Lightweight process for building personal-use software with AI agents, optimized for low spend without losing discipline. Two variants live in this repo, sharing the same core but different execution models.

## The SDLC in one paragraph

Every feature moves through **Exploration → Implementation → Refactoring** with a human-approved quality gate between phases. Requirements are locked into a spec before any production code; behaviors define "done" — each becomes a test written *before* the implementation (RED → GREEN → VERIFY); refactoring only ever happens on a green suite. AI does the bounded work, a human owns direction, gates, and every merge to `main`. Scope stays tight: if it's not in the spec, it doesn't get built.

## Variants

### [classic/](classic/readme.md) — interactive

Claude Code orchestrator + sub-agents. A Planner-tier orchestrator drives the session with you, delegating bounded work to Builder-tier sub-agents (`scout`, `test-writer`, `coder`, `qa`, `reviewer`). Use when you're present to steer: pairing sessions, Architect escalations answered live, commits signed off as you go.

### [harness/](harness/readme.md) — autonomous

An AI coding agent in a locked box — no host access except one approved connection. A Python harness with a web UI drives sandboxed [opencode](https://opencode.ai) sessions inside a locked-down Docker container (no git, no network except an API-key-holding proxy). You approve the spec and the task breakdown in the browser; implementation runs unattended — fresh session per task, test-gated commit per task — and you review the finished branch in your IDE. The SDLC is enforced by code, not by asking a model to behave. Verified: rough ticket to a tested, committed feature branch in ~4.5 minutes for about $0.02 in tokens (qwen3.6-35b via OpenRouter).

**Choosing:** present and steering → classic. Evening spec, unattended execution, morning review → harness.

## Repo layout

- `classic/` — process docs for the interactive variant (agents in `.claude/agents/`)
- `harness/` — process docs **and** the working runner: `runner/` (FastAPI), `sandbox/` (Docker + proxy), `ui/`, `examples/`
- `CLAUDE.md` — instructions binding Claude Code sessions in this repo to the classic process

## License

[MIT](LICENSE)
