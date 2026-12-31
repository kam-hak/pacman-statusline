#!/usr/bin/env python3
"""Draw assets/statusline.png from the examples in pacman_statusline.py, with the fonts in fonts/.

    uv run --with playwright python3 scripts/draw-picture.py

Needs Google Chrome.
"""

import base64
import html
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pacman_statusline as pacman  # noqa: E402

COLORS = {"red": "#f7768e", "green": "#9ece6a", "yellow": "#e0af68", "cyan": "#7dcfff", "primary": "#dcdfe4"}


def font(name, file):
    data = base64.b64encode((ROOT / "fonts" / file).read_bytes()).decode()
    return f"@font-face{{font-family:{name};src:url(data:font/ttf;base64,{data})}}"


def piece(text, color, background=None):
    style = f"color:{COLORS.get(color, color)}" + (f";background:{background}" if background else "")
    return f'<span style="{style}">{html.escape(text)}</span>'


NAMES = {"claude": "Claude Code", "codex": "Codex", "antigravity": "Antigravity"}
KEY = ["program", "folder, branch", "week: percent used, pace, time to reset", "context left", "cache stays warm", "model, effort", "Git changes"]


def draw(state, place):
    return ["".join(piece(*p) for p in segment) for segment in pacman.draw(state, 0, place)]


examples = pacman.examples()
rows = "".join(f"<div><pre>{line}</pre><p>{label}</p></div>" for label, line in zip(KEY, draw(*examples[5][1:])))
rows = f"<section>{rows}</section>"
for caption, state, place in examples[:5] + examples[7:]:
    rows += f"<p>{NAMES[state.program]}. {html.escape(caption)}</p><pre>{'  '.join(draw(state, place))}</pre>"
page_html = f"""<meta charset="utf-8"><style>{font("Symbols", "PacmanStatuslineSymbols.ttf")}{font("Color", "PacmanStatuslineColor.ttf")}
body{{margin:0;background:#1a1b26;width:1230px;padding:14px 30px 26px;box-sizing:border-box}}
p{{font:14px -apple-system,sans-serif;color:#9aa0b5;margin:18px 0 5px}}
section{{display:flex;gap:22px;padding-bottom:12px;border-bottom:1px solid #3b3d52}}section p{{margin:0;white-space:nowrap}}
pre{{font:19px/1.5 Symbols,Color,Menlo,monospace;margin:0}}</style>{rows}"""

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1230, "height": 400}, device_scale_factor=2)
    page.set_content(page_html)
    page.evaluate("document.fonts.ready")
    page.screenshot(path=str(ROOT / "assets/statusline.png"), full_page=True)
    browser.close()
