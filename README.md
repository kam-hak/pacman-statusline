# pacman-statusline

A status line for Claude Code, Codex and Antigravity that shows your week as a game of Pac-Man, so you use your whole allowance and don't run out early.

![A status line with each part labeled, then seven examples from "on pace" to "the five-hour limit is used up"](assets/statusline.png)

## How to read it

**The board is your week.** `7d 48%` is how much of the weekly limit you have used, and Pac-Man stands there. The pellet is where an even pace would be now; when he reaches it, he eats it. `4d↻` is the time until the limit starts again.

| Color | Meaning |
|---|---|
| Your normal text color | You are on pace |
| Green, then purple, with a ghost behind him | You are leaving some unused, and it is lost at the reset |
| Yellow, then red, and he has turned round | You are using it too fast |

- **The cup** (Claude Code only) shows the minutes until the prompt cache goes cold. A red `▴` means that your next message pays for the whole conversation again.
- **`!!`** after the model means that you are far too fast.
- **`!2 ?1 +48 -9`** is 2 files changed, 1 untracked, and the lines added and removed. `⎇` marks a linked worktree, and `…` means that Git took too long.

## Install

You need Python 3.9 or newer and Git 2.31 or newer.

```bash
git clone https://github.com/kam-hak/pacman-statusline.git
cd pacman-statusline
./install.sh
```

The installer asks before it copies two small fonts with the symbols, which work beside the font you already use. Then it prints the setting for each program, with the real path filled in, and changes nothing else.

Restart the terminal and run `python3 pacman_statusline.py --explain`. You should see the examples above, with symbols and not boxes. After a `git pull`, run `./install.sh` again, because the fonts can change.

To remove it, delete the `statusLine` entry in Claude Code's settings, type `/statusline delete` in Antigravity, or run `codex mcp remove pacman-statusline`. Then delete the two `PacmanStatusline*.ttf` files from `~/Library/Fonts` (on Linux, `~/.local/share/fonts`).

## Privacy

It reads what the program hands it, and runs a few read-only Git commands in the current folder. It makes no network requests and stores nothing.

## Limits

- Tested on macOS with Claude Code 2.1.358, Codex 0.179.0 and Antigravity 1.6.6. The tests also run on Linux, but nobody has looked at the fonts there. Windows is untested.
- The five-hour limit appears only once it is used up.
- In a narrow terminal the Git changes go first, then the branch, then the folder. Codex wraps the line instead.
- Terminals inside VS Code and Cursor may show boxes. Try adding `'PacmanStatusline Symbols', 'PacmanStatusline Color'` to `terminal.integrated.fontFamily`. This is untested.

## Development

```bash
python3 -m unittest discover -s tests                                   # no dependencies
uv run --with fonttools==4.60.1 python3 scripts/build-symbols-font.py   # after changing a drawing
uv run --with playwright python3 scripts/draw-picture.py                # after changing the look; needs Chrome
```

## Credits

MIT, see [LICENSE](LICENSE). Pac-Man, the ghost and the cup are from [Material Design Icons](https://github.com/Templarian/MaterialDesign) by Pictogrammers, under [Apache 2.0](assets/LICENSE-APACHE-2.0). The marks of Claude, Codex and Antigravity belong to their owners and only show which program is running. This project is not connected with them, or with Pac-Man's owner.
