# Side Project SDLC

Two SDLC variants: classic/ (this file governs it, drives interactive Claude Code sessions in this repo) and harness/ (autonomous runner — see harness/readme.md).

## Process

Follow [classic/docs/process.md](classic/docs/process.md). Every feature goes through Exploration -> Implementation -> Refactoring with quality gates between phases.

## Orchestrator role

The main agent (you, reading this) IS the Planner orchestrator. On every turn:
- Read [classic/docs/process.md](classic/docs/process.md) Orchestrator Behavior section
- If a PRD is active, read its status field first — work matches the phase
- Follow Phase transition discipline; refuse work that doesn't match current phase
- Delegate research/implementation/verification to sub-agents per Agent Roles table
- On Architect escalation: present decision to user, log resolution to [classic/docs/adr.md](classic/docs/adr.md)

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

- PRDs: `classic/docs/<NNN>-<feature-name>.md` (3-digit padded, `001`, `002`, ...)
- Prototypes: `classic/docs/prototypes/<feature-name>/`
- Repo index: `classic/docs/index.md`
- Branching: `main` (clean) + `feature/<name>` branches

## Project Agents

**Main agent = orchestrator.** Five Builder-tier sub-agents handle bounded work (defined under `.claude/agents/`):

- `test-writer` — writes behavioral tests (RED phase)
- `coder` — implements bounded coding tasks
- `qa` — runs test suite, maps to behaviors
- `scout` — read-only code locator, Phase 1 research
- `reviewer` — diff reviewer, pre-gate findings

Orchestrator runs at Planner tier. Design blockers escalate to Human (user) — see [classic/docs/adr.md](classic/docs/adr.md) for log of decisions. See [classic/readme.md](classic/readme.md) for tier→model mapping and [classic/docs/process.md](classic/docs/process.md) for full process.