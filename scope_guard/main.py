"""scope-guard: pre-commit hook that enforces PRD file scope."""

import glob
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from scope_guard.prd_parser import parse_scope

ALLOW_LIST = {".gitignore", ".gitattributes"}
PREFIX = "scope-guard:"


def get_branch() -> str | None:
    """Return the current git branch name, or None on failure."""
    result = subprocess.run(
        ["git", "branch", "--show-current"],
        capture_output=True, text=True,
    )
    branch = result.stdout.strip()
    return branch if branch else None


def resolve_prd(feature_name: str) -> list[str]:
    """Glob for PRD files matching the feature name."""
    return sorted(glob.glob(f"docs/*-{feature_name}.md"))


def get_staged_files() -> list[str]:
    """Return list of staged file paths."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        capture_output=True, text=True,
    )
    return [f for f in result.stdout.strip().split("\n") if f]


def _matches_pattern(filepath: str, pattern: str) -> bool:
    """Check if filepath matches pattern, respecting directory boundaries.

    '*' does not cross '/' boundaries. '**' matches any number of directories.
    """
    if filepath == pattern:
        return True
    if "**" in pattern:
        return fnmatchcase(filepath, pattern)
    # For patterns without **, match each path component separately
    fp = PurePosixPath(filepath)
    pp = PurePosixPath(pattern)
    if len(fp.parts) != len(pp.parts):
        return False
    return all(fnmatchcase(f, p) for f, p in zip(fp.parts, pp.parts))


def check_scope(staged_files: list[str], scope: list[str], prd_path: str) -> list[str]:
    """Return list of staged files that are out of scope."""
    allow = ALLOW_LIST | {prd_path}
    out = []
    for f in staged_files:
        if f in allow:
            continue
        if any(_matches_pattern(f, pattern) for pattern in scope):
            continue
        out.append(f)
    return out


def main() -> int:
    branch = get_branch()
    if not branch or not branch.startswith("feature/"):
        return 0

    feature_name = branch[len("feature/"):]
    matches = resolve_prd(feature_name)

    if not matches:
        print(f"{PREFIX} no PRD found matching branch '{branch}' (looked for docs/*-{feature_name}.md)")
        print(f"{PREFIX} skipping scope check")
        return 0

    if len(matches) > 1:
        print(f"{PREFIX} multiple PRDs match branch '{branch}':")
        for m in matches:
            print(f"  - {m}")
        print(f"{PREFIX} resolve the ambiguity by renaming PRD files")
        return 1

    prd_path = matches[0]
    scope = parse_scope(prd_path)

    if not scope:
        print(f"{PREFIX} PRD at {prd_path} has no '## Files in Scope' section")
        print(f"{PREFIX} skipping scope check")
        return 0

    staged = get_staged_files()
    if not staged:
        return 0

    print(f"{PREFIX} checking against PRD at {prd_path}")

    violations = check_scope(staged, scope, prd_path)

    if not violations:
        print(f"{PREFIX} {len(staged)} staged files, all in scope")
        return 0

    print(f"{PREFIX} {len(violations)} of {len(staged)} staged files out of scope:")
    for v in violations:
        print(f"  - {v}")
    print(f"{PREFIX} update the PRD or unstage these files")
    return 1


if __name__ == "__main__":
    sys.exit(main())
