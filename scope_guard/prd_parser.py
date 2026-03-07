"""Parses a PRD file and extracts the Files in Scope list."""


def parse_scope(prd_path: str) -> list[str]:
    """Read a PRD file and return the list of file patterns from '## Files in Scope'.

    Returns an empty list if the section is missing.
    """
    with open(prd_path) as f:
        lines = f.readlines()

    in_section = False
    scope = []

    for line in lines:
        stripped = line.strip()

        if stripped == "## Files in Scope":
            in_section = True
            continue

        if in_section:
            if stripped.startswith("## "):
                break
            if stripped.startswith("- "):
                entry = stripped[2:].strip()
                if entry:
                    scope.append(entry)

    return scope
