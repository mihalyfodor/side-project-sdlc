Status: implementation

# scope-guard

## Overview

A git pre-commit hook that enforces PRD file scope at commit time. It reads the `## Files in Scope` section from a PRD, compares it against staged files, and blocks commits that touch files not listed. This prevents AI agents (and humans) from silently drifting outside intended scope during implementation — the cheapest place to catch scope violations is before they're committed.

Designed to slot into the side-project-sdlc workflow where every feature has a PRD with an explicit file list.

## User Stories

1. As a developer using an AI agent, I want commits blocked when the agent modifies files outside the PRD scope, so drift is caught immediately instead of during review.
2. As a developer, I want the hook to automatically find the right PRD based on my branch name, so I never have to configure it per feature.
3. As a developer, I want clear output showing exactly which files violated scope, so I can decide whether to update the PRD or revert the changes.
4. As a developer, I want the hook to always allow `.gitignore`, `.gitattributes`, and the matched PRD file, so routine housekeeping isn't blocked.
5. As a developer, I want a single install command that wires everything up once, with no per-feature maintenance.
6. As a developer, I want to bypass the hook when I intentionally need to commit out-of-scope files (e.g. `--no-verify`), because git already supports this and the hook should not fight it.

## UI/UX (CLI)

### Hook invocation (automatic, via git)

The hook runs automatically on `git commit`. No user interaction required.

PRD resolution is automatic: branch `feature/cool-feature` → glob `docs/*-cool-feature.md` → found PRD.

**Happy path — all files in scope:**
```
scope-guard: checking against PRD at docs/01-my-feature.md
scope-guard: 3 staged files, all in scope
```
Exit 0. Commit proceeds.

**Violation — out-of-scope files detected:**
```
scope-guard: checking against PRD at docs/01-my-feature.md
scope-guard: 2 of 5 staged files out of scope:
  - src/unrelated/thing.py
  - config/settings.yaml
scope-guard: update the PRD or unstage these files
```
Exit 1. Commit blocked.

**Not on a feature branch (e.g. `main`):**
```
(no output)
```
Exit 0. Hook is inert.

**On feature branch but no matching PRD found:**
```
scope-guard: no PRD found matching branch 'feature/cool-feature' (looked for docs/*-cool-feature.md)
scope-guard: skipping scope check
```
Exit 0. Fails open.

**PRD exists but has no `## Files in Scope` section:**
```
scope-guard: PRD at docs/01-my-feature.md has no '## Files in Scope' section
scope-guard: skipping scope check
```
Exit 0. Fails open.

### Install command

```bash
./install.sh
```

Behavior depends on the state of `.git/hooks/pre-commit`:

- **No hook file exists:** creates it with a shebang and a marked scope-guard block.
- **Hook file exists, no scope-guard marker:** appends the marked block to the end.
- **Hook file exists, scope-guard marker present:** replaces the existing marked block in place (allows updates).

The marked block:
```bash
# --- scope-guard start ---
python3 scope_guard/main.py
# --- scope-guard end ---
```

To uninstall (removes the marked block, leaves the rest intact):
```bash
./install.sh --uninstall
```

## Technical Approach

**Language:** Python 3.8+, stdlib only, no external dependencies.

**Architecture:** Two modules + a thin CLI entry point.

```
scope_guard/
  main.py          — entry point, orchestration, CLI output, git diff
  prd_parser.py    — reads PRD file, extracts Files in Scope list
tests/
  test_prd_parser.py
  test_main.py
install.sh
README.md
```

Note: these paths are relative to repo root. The current `scope-guard/` subfolder is temporary exploration — implementation will place files at root.

The hook is invoked by git as `.git/hooks/pre-commit`, which calls `python3 scope_guard/main.py`.

### Decisions

- **Branch-based PRD resolution** — the hook reads the current branch name, strips the `feature/` prefix, and globs for `docs/*-<name>.md`. No config files, no env vars, no manual switching between features. Relies on the existing naming convention: branch `feature/<name>` + PRD `docs/<number>-<name>.md`.
- **Assumes PRDs live in `docs/`** — hardcoded to match the side-project-sdlc convention. No configurable PRD directory.
- **Inert on non-feature branches** — on `main` or any branch without a `feature/` prefix, the hook exits 0 silently. No output, no work. Install once, never think about it again.
- **Fails open when PRD not found or lacks scope section** — a guard that blocks all commits when misconfigured would be hostile in an agentic workflow; failing open keeps it non-disruptive.
- **Glob/pattern support for scope entries** — PRD entries like `scope_guard/*.py` match any `.py` file in that directory. Uses `fnmatchcase` from stdlib for consistent cross-platform behavior (case-sensitive on all OSes, including macOS).
- **Hardcoded allow-list: `.gitignore`, `.gitattributes`, matched PRD file** — three items, no more. Anything else should be listed in the PRD's scope section explicitly.
- **Marker-based install into pre-commit hook** — `install.sh` uses `# --- scope-guard start/end ---` markers to append, update, or remove its block without disturbing other pre-commit hook content.
- **No daemon, no background process** — runs synchronously in the pre-commit hook. Must complete in under 500ms.
- **Ambiguous PRD match fails closed** — unlike all other edge cases (which fail open), multiple PRDs matching the same branch name exits 1. Ambiguity is a naming mistake worth surfacing immediately.

## Data Model / State Shape

**No persistent state.** Everything is derived at runtime:

1. **PRD path** — resolved from the current branch name:
   - `git branch --show-current` → e.g. `feature/scope-guard`
   - Strip `feature/` prefix → `scope-guard`
   - Glob `docs/*-scope-guard.md` → `docs/01-scope-guard.md`
   - If not on a `feature/` branch: exit 0, no output
   - If no matching PRD file found: exit 0, skip message
   - If multiple matches: exit 1 with error listing the matches (ambiguity is a mistake)

2. **Scope list** — `list[str]` of file path patterns parsed from the PRD's `## Files in Scope` section. Each line starting with `- ` under that heading until the next `##` heading or EOF. Leading `- ` is stripped. Blank lines are skipped.

   Example PRD section:
   ```markdown
   ## Files in Scope
   - src/main.py
   - src/utils/*.py
   - tests/test_main.py
   ```
   Produces: `["src/main.py", "src/utils/*.py", "tests/test_main.py"]`

3. **Staged files** — `list[str]` of relative paths from `git diff --cached --name-only`. One path per line.

4. **Verdict** — each staged file is checked against the scope list + allow-list (`.gitignore`, `.gitattributes`, matched PRD file). A file is "in scope" if it matches any scope entry (exact match or `fnmatchcase` glob match) or appears in the allow-list.

## Files in Scope

- scope_guard/main.py
- scope_guard/prd_parser.py
- tests/test_prd_parser.py
- tests/test_main.py
- install.sh
- README.md
- docs/01-scope-guard.md

## Test Scenarios

### prd_parser

1. **Parses a well-formed PRD** — given a PRD with `## Files in Scope` containing 3 file entries, returns exactly those 3 paths as strings.
2. **Strips leading `- ` and whitespace** — given entries like `- src/main.py `, returns `src/main.py` with no leading/trailing whitespace.
3. **Stops at next heading** — given a PRD where `## Out of Scope` follows `## Files in Scope`, only returns entries from the Files in Scope section.
4. **Returns empty list when section is missing** — given a PRD with no `## Files in Scope` heading, returns an empty list.
5. **Skips blank lines within the section** — given blank lines between file entries, returns only the non-blank entries.
6. **Handles glob patterns as plain strings** — given `- src/*.py`, returns `src/*.py` literally (glob resolution happens elsewhere).

### main (integration / orchestration)

7. **All files in scope — exits 0** — given staged files `["src/main.py", "src/utils.py"]` and scope `["src/main.py", "src/utils.py"]`, exits 0.
8. **Out-of-scope file — exits 1 and lists violators** — given staged file `"config/secret.yaml"` not in scope, exits 1 and output contains `config/secret.yaml`.
9. **Glob match works** — given scope entry `src/*.py` and staged file `src/helpers.py`, the file is considered in scope (exit 0).
10. **Glob does not match subdirectories** — given scope entry `src/*.py` and staged file `src/sub/deep.py`, the file is out of scope (exit 1). Use `src/**/*.py` for recursive matching.
11. **Not on feature branch — exits 0 silently** — when on `main`, exits 0 with no output.
12. **On feature branch, no matching PRD — exits 0 with skip message** — when on `feature/foo` but no `docs/*-foo.md` exists, exits 0 and output contains "skipping".
13. **Multiple PRDs match branch — exits 1 with error** — when `docs/01-auth.md` and `docs/02-auth.md` both match branch `feature/auth`, exits 1 and output lists the ambiguous matches.
14. **PRD exists but no scope section — exits 0 with skip message** — when the PRD has no `## Files in Scope` section, exits 0 and output contains "skipping".
15. **Allow-listed files never flagged** — given staged files `.gitignore` and `.gitattributes` not in scope list, both are allowed (exit 0).
16. **Mixed in-scope and out-of-scope — only out-of-scope files listed** — given 3 staged files where 1 is out of scope, output lists only the 1 violator.
17. **PRD file itself is always allowed** — when the matched PRD file is staged but not listed in its own scope section, it is still allowed.

## Out of Scope

- Config file support (no `.scope-guard` file, no env vars — branch name is the only input)
- Remote PRD fetching
- IDE plugins or editor integrations
- Any network calls
- Support for non-git version control
- Multiple simultaneous PRDs (one active PRD at a time)
- Auto-updating the PRD when out-of-scope files are detected
- Commit message modification or annotation
- Integration with CI/CD (this is a local pre-commit hook only)
- Configurable PRD directory (hardcoded to `docs/`)
- Configurable allow-list (hardcoded to `.gitignore`, `.gitattributes`, matched PRD file)
