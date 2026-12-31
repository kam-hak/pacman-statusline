#!/usr/bin/env bash
# Copies two small fonts, after asking, and prints the setting for each program. Changes nothing else.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "$(uname -s)" in
  Darwin) fonts="$HOME/Library/Fonts" ;;
  *)      fonts="${XDG_DATA_HOME:-$HOME/.local/share}/fonts" ;;
esac

read -r -p "Copy PacmanStatuslineSymbols.ttf and PacmanStatuslineColor.ttf to $fonts? [y/N] " reply || reply=n
if [[ "$reply" == [yY]* ]]; then
  mkdir -p "$fonts"
  cp "$here"/fonts/PacmanStatusline*.ttf "$fonts/"
  if command -v fc-cache >/dev/null; then fc-cache "$fonts"; fi
  echo "Copied. Restart your terminal to see them."
fi

python3 - "$here/pacman_statusline.py" <<'EOF'
import json, shlex, sys

command = "python3 " + shlex.quote(sys.argv[1])
setting = {"type": "command", "command": command, "refreshInterval": 60}
print(f"""
Claude Code: add this to ~/.claude/settings.json
  "statusLine": {json.dumps(setting)}

Antigravity: type this in agy
  /statusline {command}

Codex: run this, start a new conversation, type /statusline, pick "Choose a status line provider", then "Pac-Man"
  codex mcp add pacman-statusline -- {command} --codex
""")
EOF
