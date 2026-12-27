#!/bin/sh
# Copies skills/orchestrate, agents/ and hooks/ into ~/.claude. Never edits settings.json
# (merge hooks/settings-snippet.json by hand). Refuses to overwrite a file that already
# exists and differs, unless --force; nothing is copied if any file would be refused.
set -eu
cd "$(dirname "$0")"
DEST="${CLAUDE_HOME:-$HOME/.claude}"
FORCE=0; [ "${1:-}" = "--force" ] && FORCE=1
FILES=$(find skills/orchestrate agents hooks -type f ! -name .DS_Store ! -name '*.pyc' ! -name settings-snippet.json)

clash=0
for f in $FILES; do
  if [ -e "$DEST/$f" ] && ! cmp -s "$f" "$DEST/$f" && [ "$FORCE" = 0 ]; then
    echo "exists and differs: $DEST/$f"; clash=1
  fi
done
[ "$clash" = 0 ] || { echo "Nothing copied. Re-run with --force to overwrite."; exit 1; }

for f in $FILES; do
  mkdir -p "$DEST/$(dirname "$f")"
  cp "$f" "$DEST/$f"
done
chmod +x "$DEST/skills/orchestrate/bin/orch.py" "$DEST/hooks/subagent-model-guard.py"
echo "Installed into $DEST."
echo "Next: merge hooks/settings-snippet.json into $DEST/settings.json by hand (see README.md)."
