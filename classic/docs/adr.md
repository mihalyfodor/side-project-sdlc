# Architecture Decision Records

Append-only log of Architect (user) rulings on design blockers. One line per ruling. Newest first.

Format: `NNN (YYYY-MM-DD, <feature>): <decision>. Reason: <one sentence>.`

## Records

005 (2026-07-02, harness): No .git inside sandbox mount; harness owns all git operations via host-side worktrees. Reason: keeps the sandbox mount immutable/untrusted while git history stays authoritative on the host.
004 (2026-07-02, harness): Local backend uses llama-server directly (no Ollama). Reason: preserves MTP speculative decoding.
003 (2026-07-02, harness): Autonomous-run escalation halts the feature and queues it for user; no skip-and-continue. Reason: unattended runs must never silently drop a blocked decision.
002 (2026-07-02, harness): Harness commits per green task to a feature branch and never touches main; user reviews in IDE and merges manually. Reason: keeps autonomous commits reversible and out of main until human review.
001 (2026-07-02, repo): Split repo into classic/ and harness/ SDLC variants. Reason: classic (interactive orchestrator) and harness (autonomous sandboxed runner) have different operating models and shouldn't share one doc tree.
