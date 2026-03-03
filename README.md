# Side Project SDLC

A simple, practical process for building small apps with AI assistance.

## What is this?

A set of guidelines for working with AI coding agents (like Claude Code) to build personal-use software. It covers the full cycle: figuring out what to build, building it, and cleaning it up after.

## How it works

Every feature goes through three phases:

1. **Exploration** — Define what to build in a short document (PRD) before writing any code. Optionally make a quick clickable prototype to test ideas.
2. **Implementation** — AI builds what the PRD says. Automated tests validate the critical paths. You test manually and sign off.
3. **Refactoring** — Clean up the code, keeping all tests green. No new features added here.

Each phase has a checklist you complete before moving to the next one. You stay in control of all commits and decisions.

## Why?

AI agents are productive but tend to drift, over-engineer, and skip testing. This process keeps things focused and predictable without adding heavy ceremony.

## Details

See [docs/process.md](docs/process.md) for the full process.
