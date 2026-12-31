#!/usr/bin/env bash
# Kept for settings that already point here. New ones can run pacman_statusline.py directly.
self="$(readlink -f "${BASH_SOURCE[0]}")" || exit 1
command -v python3 >/dev/null || { echo "pacman-statusline needs python3"; exit 0; }
exec python3 "$(dirname "$self")/pacman_statusline.py"
