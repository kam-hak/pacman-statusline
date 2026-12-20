# Pac-Man for Codex

The Codex app server starts the local `pacman-statusline` MCP server as the
signed-in Mac user. The server uses the absolute Python and script paths
resolved at registration. Codex requests `ui://pacman-statusline/footer` over
the child's standard input and output. No DNS, socket, port or network
permission is involved. The selected tool is `statusline`.

Each read uses the displayed thread's snapshot. The provider reads the local
font codepoint setting, then uses the system Git in the thread's working
directory to inspect the worktree. Git data is reused for up to 20 seconds
per worktree. The provider does not store snapshots or call a quota API.

## Enable

Run the following from this checkout on the Mac hosting the Codex app server.

```sh
codex mcp add pacman-statusline -- "$(command -v python3)" -I -u "$PWD/codex_statusline.py"
```

Start a new Codex conversation, open `/statusline`, choose **Choose a status
line provider**, and select **Pac-Man**. Select **Default status line** there
to restore your built-in fields. Restart the provider after editing the file.

A trailing `…` means Git status was unavailable on this refresh.

The gauge uses the seven-day Codex limit, when available. When either the 5h or
7d subscription limit hits 100%, the gauge is replaced by an amber credits badge
(` <N>cr · sub <reset>`) using `thread.usage.cost.total_credits` (Codex's
statusline snapshot does not expose remaining account credit balance) and the
reset timer for whichever exhausted window brings the subscription back online.
The context number is the remaining fraction of Codex's window. Claude's
compaction buffer and prompt-cache timer have no equivalent in this snapshot.
The footer opens with the Codex mark in house blue (`#6b8aff`) and shares the
standalone fallback symbol fonts installed by `./install.sh`.

Run `python3 -B -m unittest discover -s tests` to check the provider locally.
