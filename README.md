# pacman-statusline

A Pac-Man themed status line for [Claude Code](https://claude.com/claude-code), [Codex CLI](CODEX.md), and [Antigravity CLI](https://antigravity.google/docs/cli/statusline).

![pacman-statusline across Claude, Antigravity, and Codex](assets/mockup.png)

A mildly opinionated Pac-Man theme shared across all three agent CLIs. Designed around four goals:

- Identifying which harness a terminal pane belongs to at a glance (harness mark + house color at the start of the bar).
- Using (eating) weekly quota without running out (dying).
- Staying out of the context danger zone.
- Knowing when Claude's prompt cache is about to go cold (the coffee cup).

Objects:

- **Harness mark** — sits at the very start of the bar: Claude starburst (`#f0855c`), Codex blossom (`#6b8aff`), or Antigravity pixel-art `A` (full-color `COLRv0` rainbow with `#4285f4` monochrome fallback).
- **Pac-man** — sits at your current usage in the window.
- **Power pellet** — a burn pacer dot representing the ratio of time elapsed (the target).
- **Dots** — quota budget between pac and the pellet you can safely munch on.
- **Dim dots** — anticipated budget past the pellet.
- **Ghost** — appears behind pac when you're under-consuming (move faster), or ahead of pac when you're over-spending (a warning).
- **Reset timer** — time until the window refills (e.g. `3h↻`, `4d↻`). Turns white when pac or the pellet sits in the last cell.

When you outpace the budget, pac flips around (left-facing) and retreats past the pellet. The pacing tier escalates from neutral → yellow → red as the overspend gets worse.

### 7-day pacing

The weekly quota is "use it or lose it", resetting weekly. Being *ahead* of the pellet feels bad; being far *behind* it feels wasteful.

Overspending is scored worst early in the week (it compounds) and underspending worst late (it's wasted). The ghost closes in as the score worsens: green sits 4→3 cells behind pac, purple 3→1 behind, yellow 3→1 ahead, and red is adjacent.

## Segments

```
mark repo branch  7d-gauge  ctx  [cache]  model  [git-stats]
```

- **mark** — harness icon in its house color (`U+F1B01` Claude, `U+F1B02` Codex, `U+F1B03` Antigravity).
- **repo** — current directory, colored by a stable hash of the repo name. Compacts `$HOME` to `~` when outside a repo.
- **branch** — yellow for `main`/`master`, cyan for feature branches.
- **7d gauge / credits state** — mutually exclusive slot. While your subscription has headroom, shows the 10-cell pac-man pacing bar + reset timer (on Antigravity, picks `gemini-weekly` vs `3p-weekly` automatically and renders dim `7d│0%` before a reset window starts). When either the 5h or 7d allowance hits 100%, replaces the gauge with an amber credits/overage badge plus the exact countdown until the subscription comes back online (e.g. ` 14cr · sub 3h↻`, ` 42cr · sub 3h↻`, or ` $2.40 · sub 2d↻`). Shows ` <amount>` standalone on API-key/credits-only sessions with no subscription windows.
- **ctx** — context window remaining. On Claude, autocompact-aware (15% on 200K, 17% on 1M) with a 500K quality-budget display for 1M models. On Codex and Antigravity, raw remaining percentage.
- **cache** *(Claude Code only)* — prompt-cache countdown: coffee cup plus floored minutes left before expiry, cooling from dim amber → gold (≤30m) → blue (≤10m) → white-on-blue (≤5m) → red `!!` (<2m). Dim gray cup means cold; red `▴` beside it means the conversation has history that will pay to re-cache on the next turn. Thresholds scale down for a 5m TTL.
- **model** — short tier name (`fable`/`opus`/`sonnet`/`haiku`, `neon`/`carbon`/`helium`/`hydrogen`/`orch`, or Codex model ID), `·1m` flag when the context window is ≥1M, and reasoning effort (`lo`/`med`/`hi`/`xhi`/`max`). Turns red with `!!` when 7d is in danger.
- **git-stats** — current repo only: `⎇` linked worktree, `!N` modified/staged, `?N` untracked, `Nf +N -N` diffstat against HEAD.

## Install

macOS. Requires [`uv`](https://docs.astral.sh/uv/).

**1. Clone the repo and install the symbol fonts.**

```bash
git clone https://github.com/kam-hak/pacman-statusline.git
cd pacman-statusline
./install.sh
```

`install.sh` builds two small standalone fallback fonts from `assets/*.svg` directly into `~/Library/Fonts/` — no font downloads and no patching of your primary terminal font:

- `PacmanStatuslineSymbols.ttf` — monochrome `glyf` outlines (`U+F1B00` left-facing pac-man, `U+F1B01` Claude, `U+F1B02` Codex)
- `PacmanStatuslineColor.ttf` — `COLRv0` + `CPAL` rainbow Antigravity mark (`U+F1B03`) with a monochrome `glyf` fallback

Because the codepoints sit at `U+F1B00..U+F1B03` (above Nerd Fonts' `U+F0001..U+F1AF0` range), macOS CoreText resolves them automatically as fallback glyphs for **any** primary terminal font (Menlo in Rex, SF Mono, JetBrains Mono, MesloLGS NF, etc.) without colliding with bundled `SymbolsNerdFont`.

Restart your terminal afterwards so macOS reloads the font catalog.

**2. Enable in each harness.**

- **Claude Code**: run `/statusline` and paste `/path/to/pacman-statusline/statusline-command.sh`. Add `"refreshInterval": 60` in `~/.claude/settings.json` so the prompt-cache countdown ticks while idle.
- **Antigravity CLI**: run `/statusline bash /path/to/pacman-statusline/statusline-command.sh` (stores the `statusLine` block in `~/.gemini/antigravity-cli/settings.json`).
- **Codex CLI**: see [CODEX.md](CODEX.md).

## Tests

Run the unit tests (Claude, Antigravity, Codex, and font builder):

```bash
uv run --with fonttools python3 -B -m unittest discover -s tests
```

Run `tests/matrix.sh` to visually inspect synthetic fixtures across pacing tiers, overspend, context gradient, prompt cache, Antigravity models, and git states:

```bash
bash tests/matrix.sh
```

## Regenerating the mockup

```bash
uv run python3 scripts/render-mockup.py
```

Needs `rsvg-convert` (`brew install librsvg`), `MesloLGS NF Regular.ttf`, and the installed `PacmanStatuslineSymbols.ttf` in `~/Library/Fonts/`.

## Implementation notes

- `scripts/build-symbols-font.py` separates monochrome glyphs (`PacmanStatuslineSymbols.ttf`) from `COLRv0` color glyphs (`PacmanStatuslineColor.ttf`) so terminal renderers that inspect font-level color traits still tint left-facing Pac-Man, Claude, and Codex with ANSI foreground colors.
- bash 3.2 has no `\U` escape, so PUA-A glyphs are constructed from UTF-8 bytes.
- Git queries pass `--no-optional-locks` so background status-line refreshes never contend with `index.lock`.

## License

MIT — see [LICENSE](LICENSE).
