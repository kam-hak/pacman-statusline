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


rows = ""
for caption, state, place in pacman.examples():
    line = "  ".join("".join(piece(*p) for p in segment) for segment in pacman.draw(state, 0, place))
    rows += f"<p>{html.escape(caption)}</p><pre>{line}</pre>"
page_html = f"""<meta charset="utf-8"><style>{font("Symbols", "PacmanStatuslineSymbols.ttf")}{font("Color", "PacmanStatuslineColor.ttf")}
body{{margin:0;background:#1a1b26;width:1140px;padding:14px 30px 26px;box-sizing:border-box}}
p{{font:14px -apple-system,sans-serif;color:#9aa0b5;margin:18px 0 5px}}
pre{{font:19px/1.5 Symbols,Color,Menlo,monospace;margin:0}}</style>{rows}"""

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1140, "height": 400}, device_scale_factor=2)
    page.set_content(page_html)
    page.evaluate("document.fonts.ready")
    page.screenshot(path=str(ROOT / "assets/statusline.png"), full_page=True)
    browser.close()
