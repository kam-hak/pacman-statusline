#!/usr/bin/env bash
# Kept for settings that already point here. New ones can run pacman_statusline.py directly.
exec python3 "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/pacman_statusline.py"
