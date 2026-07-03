# Side Project SDLC

Lightweight process for building personal-use software with AI agents. Optimized for **low token spend** without losing discipline.
Harness-portable (Claude Code, Codex, OpenCode, etc.). Model-tier examples use Anthropic + Qwen; swap by editing agent file frontmatter.

## What it is

A 3-phase workflow (Exploration → Implementation → Refactoring) with quality gates. AI agents do the work; you control commits and direction. Built around behavioral TDD: every feature is a set of `should_doSomething` behaviors that get tested first, implemented second.

## Main Motivation

Noticed that I did not touch heavy models (Opus class) this since January 2026. Medium models do well enough given a clear enough plan, where I need to be present anyway. Open models catching up to this good enough perfomance level made me curious if a workflow can be pushed to work only on Human - Medium Model - Small Model flow.

## Efficiency direction

One main orchestrator talks with you and delegates everything else to cheap sub-agents. Big design decisions escalate to you. See Model tiers below for tier→model mapping. The orchestrator never reads files directly when a sub-agent can — its context stays clean. Five project-local sub-agents do the grunt work:

- `scout` — locates code, returns compressed file:line tables
- `test-writer` — writes behavioral tests (RED phase only)
- `coder` — implements one bounded task (≤5 files, single goal)
- `qa` — runs the suite, maps results to behaviors
- `reviewer` — flags bugs/risks/over-engineering in diffs

All sub-agents return compressed output, refuse scope creep, and self-review up to 3 times before returning. Behavioral tests double as the executable spec; over-engineering gets caught by reviewer.

## Model tiers

Three role-tiers, three model classes. Pick concrete models once; codify in agent file frontmatter.

| Tier | Role | Model class | Anthropic example | Open example |
|------|------|-------------|-------------------|--------------|
| **Human** | Architect (user) | n/a | n/a | n/a |
| **Planner** | Orchestrator | Mid-tier | Sonnet 4.6 | Qwen3.6 27B Q6 |
| **Builder** | All sub-agents | Low-tier | Haiku 4.5 | Qwen3.6 35B-A3B Q4 |

Human is always you — Architect handles design blockers personally; never delegated. Planner and Builder swap providers via agent file frontmatter only — no doc changes needed.

## Cost estimate

Rough estimate per medium feature (5 behaviors, ~15 tasks), based on May 2026 Anthropic API pricing. Numbers are illustrative — actual spend varies with feature size, caching effectiveness, and rework.

**Current per-million-token pricing (input / output) for one medium feature:**
- Opus 4.7: $5 / $25
- Sonnet 4.6: $3 / $15
- Haiku 4.5: $1 / $5
- Cached input: ~10% of standard rate (90% off)

| Approach | Est. cost | Notes |
|---|---|---|
| All-Opus 4.7, ad-hoc | $2.50 – $4.00 | Smartest; ad-hoc rework still piles up |
| All-Sonnet 4.6, ad-hoc | $2.00 – $5.00 | Cheaper per token but drifts more |
| **This process** | $1.00 – $1.50 | Planner orchestrator + Builder sub-agents |
| **+ prompt caching** | $0.70 – $1.10 | Cached input at ~10% rate |

Savings ≈ 50–70% vs ad-hoc baselines. Today's real wins come from:

- **Builder grunt work** — ~3× cheaper than Planner tier, ~5× cheaper than top tier, and good enough for bounded tasks
- **Compressed sub-agent output** — ~60% smaller than verbose default → less re-tokenization in orchestrator
- **Stable prompt prefix** — agent files frozen mid-feature, sub-agent specs in canonical order → high cache hit rate during TDD bursts (90% off the cached portion)
- **Self-review** — 3 iterations inside the agent vs 2–3 user-prompted retries (each retry = full context replay)
- **Fast-path for trivial features** — skips sub-agent ceremony when not warranted

For a heavy feature (15+ behaviors), the ratio improves: cache hits scale with spawn count, Builder tasks scale linearly while Planner-orchestrator overhead stays roughly flat.

## Phases at a glance

1. **Exploration** — Discuss feature, scout existing code, write PRD with behaviors. No production code.
2. **Implementation** — Decompose into tasks. For each behavior: RED (test-writer) → GREEN (coder) → VERIFY (qa). Reviewer pass before gate.
3. **Refactoring** — Named categories (rename / extract / inline / dedupe / dead-code-removal). Tests stay green. No behavior change.

## Caveats

- Cost numbers are estimates with no production data behind them yet. TODO: test and measure more, but early evidence supports this
- Process is harness-portable (Claude Code, Cursor, Aider, etc.) — model names live in agent file frontmatter, swap by editing one line.
- The `/caveman-stats` skill provides token telemetry if you use the caveman Claude Code plugin. Optional, not required.

## Details

See [docs/process.md](docs/process.md) for the full process. See [CLAUDE.md](../CLAUDE.md) for agent map and principles.
