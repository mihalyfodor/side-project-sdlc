#!/bin/sh
set -e

HOOK_FILE=".git/hooks/pre-commit"
START_MARKER="# --- scope-guard start ---"
END_MARKER="# --- scope-guard end ---"
HOOK_BLOCK="$START_MARKER
python3 scope_guard/main.py
$END_MARKER"

if [ ! -d ".git" ]; then
    echo "Error: not a git repository. Run this from the repo root."
    exit 1
fi

mkdir -p .git/hooks

if [ "$1" = "--uninstall" ]; then
    if [ -f "$HOOK_FILE" ] && grep -q "$START_MARKER" "$HOOK_FILE"; then
        # Remove the scope-guard block
        sed -i.bak "/$START_MARKER/,/$END_MARKER/d" "$HOOK_FILE"
        rm -f "${HOOK_FILE}.bak"
        # Remove the file if it's empty (or just a shebang)
        if [ ! -s "$HOOK_FILE" ] || [ "$(cat "$HOOK_FILE")" = "#!/bin/sh" ]; then
            rm -f "$HOOK_FILE"
        fi
        echo "scope-guard: uninstalled"
    else
        echo "scope-guard: not installed, nothing to do"
    fi
    exit 0
fi

if [ -f "$HOOK_FILE" ]; then
    if grep -q "$START_MARKER" "$HOOK_FILE"; then
        # Update existing block
        # Create temp file with replacement
        tmpfile=$(mktemp)
        awk -v start="$START_MARKER" -v end="$END_MARKER" -v block="$HOOK_BLOCK" '
            $0 == start { skip=1; print block; next }
            $0 == end { skip=0; next }
            !skip { print }
        ' "$HOOK_FILE" > "$tmpfile"
        mv "$tmpfile" "$HOOK_FILE"
        chmod +x "$HOOK_FILE"
        echo "scope-guard: updated"
    else
        # Append to existing hook
        printf "\n%s\n" "$HOOK_BLOCK" >> "$HOOK_FILE"
        echo "scope-guard: installed (appended to existing pre-commit hook)"
    fi
else
    # Create new hook file
    printf "#!/bin/sh\n\n%s\n" "$HOOK_BLOCK" > "$HOOK_FILE"
    chmod +x "$HOOK_FILE"
    echo "scope-guard: installed"
fi
