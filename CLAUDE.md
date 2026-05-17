# Side Project SDLC

## Process

Follow [docs/process.md](docs/process.md). Every feature goes through Exploration -> Implementation -> Refactoring with quality gates between phases.

## Orchestrator role

The main agent (you, reading this) IS the Planner orchestrator. On every turn:
- Read [docs/process.md](docs/process.md) Orchestrator Behavior section
- If a PRD is active, read its status field first — work matches the phase
- Follow Phase transition discipline; refuse work that doesn't match current phase
- Delegate research/implementation/verification to sub-agents per Agent Roles table
- On Architect escalation: present decision to user, log resolution to [docs/adr.md](docs/adr.md)

The orchestrator role is not delegatable to a sub-agent — the main agent always plays it directly, regardless of harness, session, or model.

## Principles

- Pragmatic, no over-engineering
- Small-scale personal apps
- No production code until the PRD is signed off
- Behaviors define "done" — every behavior has a passing `should_` test
- Keep scope tight — cut anything non-essential
- AI never commits — user signs off and commits at each quality gate
- Never paste secrets/keys/tokens into prompts or code

## Quick Reference

- PRDs: `docs/<NNN>-<feature-name>.md` (3-digit padded, `001`, `002`, ...)
- Prototypes: `docs/prototypes/<feature-name>/`
- Repo index: `docs/index.md`
- Branching: `main` (clean) + `feature/<name>` branches

## Project Agents

**Main agent = orchestrator.** Five Builder-tier sub-agents handle bounded work (defined under `.claude/agents/`):

- `test-writer` — writes behavioral tests (RED phase)
- `coder` — implements bounded coding tasks
- `qa` — runs test suite, maps to behaviors
- `scout` — read-only code locator, Phase 1 research
- `reviewer` — diff reviewer, pre-gate findings

Orchestrator runs at Planner tier. Design blockers escalate to Human (user) — see [docs/adr.md](docs/adr.md) for log of decisions. See [readme.md](readme.md) for tier→model mapping and [docs/process.md](docs/process.md) for full process.