# pacman-statusline

A status line for Claude Code, Codex and Antigravity that shows your week as a game of Pac-Man, so you use your whole allowance and don't run out early.

![Nine example status lines, each with a caption, from "on pace" to "the five-hour limit is used up"](assets/statusline.png)

## How to read it

**The board is your week.** Pac-Man is where your use is. The pellet is where an even pace would be now. After the board comes the time until the limit starts again.

| You see | It means |
|---|---|
| White | You are on pace |
| Green, then purple, with a ghost behind him | You are leaving some unused, and it is lost at the reset |
| Yellow, then red, and he has turned round | You are using it too fast |
| `limit reached` | A five-hour or weekly limit is used up, and when it is back |

The ghost closes in as it gets worse. Going too fast counts most early in the week, and leaving some unused counts most late.

**The rest of the line:**

- **The mark** says which program this is.
- **`ctx 60% left`** is the room before the conversation is compacted, as the program reports it.
- **The cup** (Claude Code only) is the minutes until the prompt cache goes cold. A red `▴` means that your next message pays for the whole conversation again.
- **`opus·1m·hi`** is the model, a context window of a million tokens, and the effort. It turns red with `!!` when you are far too fast.
- **`!2 ?1 +48 -9`** is 2 files changed, 1 new, and the lines added and removed. `⎇` after the branch means a linked worktree.

In a narrow terminal the changes go first, then the folder. To see every state in your own terminal, run `python3 pacman_statusline.py --explain`.

## Install

You need Python 3.9 or newer, Git, and a plan with a weekly limit.

```bash
git clone https://github.com/kam-hak/pacman-statusline.git
cd pacman-statusline
./install.sh
```

The installer asks before it copies two small fonts (7 KB) with the symbols. They work beside the font you already use. Then it prints the setting for each program and changes nothing else.

| Program | Setting |
|---|---|
| Claude Code | In `~/.claude/settings.json`: `"statusLine": {"type": "command", "command": "python3 /path/to/pacman_statusline.py", "refreshInterval": 60}` |
| Antigravity | In `agy`: `/statusline python3 /path/to/pacman_statusline.py` |
| Codex | `codex mcp add pacman-statusline -- python3 /path/to/pacman_statusline.py --codex`, then in a new conversation `/statusline`, **Choose a status line provider**, **Pac-Man** |

To remove it, delete the setting and the two `PacmanStatusline*.ttf` files from `~/Library/Fonts`, or from `~/.local/share/fonts` on Linux.

## What it reads

Only what the program hands it, and `git status` and `git diff` in the current folder. It makes no network requests and stores nothing.

## Limits

- Tested on macOS with Claude Code 2.1.358, Codex 0.179.0 and Antigravity 1.6.6. The tests also run on Linux, but nobody has looked at the fonts there.
- Codex and Antigravity do not report a prompt cache, so they have no cup.
- With an API key and no plan there is no week to draw, so the board is left out.

## Development

```bash
python3 -m unittest discover -s tests                                        # no dependencies
uv run --with fonttools==4.60.1 python3 scripts/build-symbols-font.py        # after changing a drawing
uv run --with playwright python3 scripts/draw-picture.py                     # after changing how the line looks
```

`pacman_statusline.py` is the whole program. It reads each program's data into one `State`, draws that once, and writes it for a terminal or for Codex.

## Credits

MIT, see [LICENSE](LICENSE). Pac-Man, the ghost and the cup are from [Material Design Icons](https://github.com/Templarian/MaterialDesign) by Pictogrammers, under [Apache 2.0](assets/LICENSE-APACHE-2.0). The marks of Claude, Codex and Antigravity belong to their owners and only show which program is running. This project is not connected with them, or with Pac-Man's owner.
