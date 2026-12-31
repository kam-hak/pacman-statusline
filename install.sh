#!/usr/bin/env bash
# Copies two small fonts, after asking, and prints the setting for each program. Changes nothing else.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
script="$here/pacman_statusline.py"
case "$(uname -s)" in
  Darwin) fonts="$HOME/Library/Fonts" ;;
  *)      fonts="${XDG_DATA_HOME:-$HOME/.local/share}/fonts" ;;
esac

read -r -p "Copy PacmanStatuslineSymbols.ttf and PacmanStatuslineColor.ttf to $fonts? [y/N] " reply
if [[ "$reply" == [yY]* ]]; then
  mkdir -p "$fonts"
  cp "$here"/fonts/PacmanStatusline*.ttf "$fonts/"
  if command -v fc-cache >/dev/null; then fc-cache "$fonts"; fi
  echo "Copied. Restart your terminal to see them. To remove them, delete those two files."
fi

cat <<EOF

Claude Code: put this in ~/.claude/settings.json
  "statusLine": {"type": "command", "command": "python3 '$script'", "refreshInterval": 60}

Antigravity: type this in agy
  /statusline python3 '$script'

Codex: run this, start a new conversation, then choose /statusline, a status line provider, Pac-Man
  codex mcp add pacman-statusline -- python3 '$script' --codex
EOF
