#!/usr/bin/env python3
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import codex_statusline  # noqa: E402

SL = REPO / "statusline-command.sh"
FONT = Path.home() / "Library/Fonts/MesloLGS NF Regular.ttf"
SYMBOLS_FONT = Path.home() / "Library/Fonts/PacmanStatuslineSymbols.ttf"
AGY_SVG = REPO / "assets/antigravity.svg"
CACHE_ROOT = Path.home() / "Library/Caches/pacman-statusline-mockup"
FAKE_REPO = CACHE_ROOT / "pacman-statusline"
OUTPUT_SVG = REPO / "assets" / "mockup.svg"
OUTPUT_PNG = REPO / "assets" / "mockup.png"
PNG_WIDTH = 3000

D = 604_800
MARK_AGY = "\U000f1b03"


def setup_fake_repo() -> str:
    if FAKE_REPO.exists():
        import shutil
        shutil.rmtree(FAKE_REPO)
    FAKE_REPO.mkdir(parents=True)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "mock", "GIT_AUTHOR_EMAIL": "mock@local",
        "GIT_COMMITTER_NAME": "mock", "GIT_COMMITTER_EMAIL": "mock@local",
    }
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=FAKE_REPO, check=True)
    subprocess.run(
        ["git", "commit", "-q", "--allow-empty", "-m", "init"],
        cwd=FAKE_REPO, env=env, check=True,
    )
    root = subprocess.run(
        ["git", "-C", str(FAKE_REPO), "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return root


def claude_fixture(
    cwd: str, u7: int, tl7: int, ctx: int, model: str,
    cache_left: int | None = None, ttl: str = "1h",
    ctx_size: int = 200_000, effort: str = "high",
) -> str:
    now = int(time.time())
    data = {
        "workspace": {"current_dir": cwd},
        "rate_limits": {
            "seven_day": {"used_percentage": u7, "resets_at": now + tl7},
        },
        "context_window": {
            "remaining_percentage": ctx,
            "context_window_size": ctx_size,
        },
        "model": {"id": f"claude-{model.lower()}-5-5", "display_name": model},
        "effort": {"level": effort},
    }
    if cache_left is not None:
        data["prompt_cache"] = {
            "caching_observed": True, "warm": cache_left > 0, "ttl": ttl,
            "expires_at": now + cache_left,
        }
    return json.dumps(data)


def agy_fixture(
    cwd: str, used_pct: int, tl7: int, ctx: int, model: str,
    effort: str = "high", ctx_size: int = 1_048_576,
) -> str:
    return json.dumps({
        "product": "antigravity",
        "workspace": {"current_dir": cwd},
        "quota": {
            "gemini-weekly": {
                "remaining_fraction": max(0.0, (100 - used_pct) / 100.0),
                "reset_in_seconds": tl7,
            },
        },
        "context_window": {
            "remaining_percentage": ctx,
            "context_window_size": ctx_size,
            "total_input_tokens": 88_000,
        },
        "model": {"id": model, "display_name": model, "effort": effort},
    })


def run_statusline(fixture_json: str) -> str:
    result = subprocess.run(
        ["bash", str(SL)],
        input=fixture_json, capture_output=True, text=True, check=True,
    )
    return result.stdout.rstrip("\n")


CODEX_COLORS = {
    "primary": "#cccccc",
    "green": "#4ec9b0",
    "yellow": "#e8d166",
    "red": "#cc3333",
    "cyan": "#11a8cd",
    "status-model": "#93c5fd",
    "status-path": "#cccccc",
}


def codex_tree_to_spans(node, default_color="#cccccc"):
    if isinstance(node, str):
        yield node, default_color, False, False, None
        return
    ntype = node["type"]
    props = node.get("props", {})
    if ntype == "row":
        gap = " " * props.get("gap", 0)
        for idx, child in enumerate(node["children"]):
            if idx:
                yield gap, default_color, False, False, None
            yield from codex_tree_to_spans(child, default_color)
        return
    col = props.get("color", default_color)
    col = CODEX_COLORS.get(col, col)
    for child in node["children"]:
        yield from codex_tree_to_spans(child, col)


def run_codex_spans(cwd: str, u7: int, tl7: int, ctx_used: int, model: str, effort: str):
    now = int(time.time())
    state = {
        "account": {
            "rate_limits": [
                {
                    "limit_id": "codex",
                    "secondary_limit": {
                        "used_percent": u7,
                        "window_minutes": 10080,
                        "resets_at": now + tl7,
                    },
                }
            ]
        },
        "thread": {
            "workspace": {"cwd": cwd},
            "model": {"display_name": model, "reasoning_level": effort},
            "usage": {
                "context": {
                    "used_percentage": ctx_used,
                    "context_window_size": 1_000_000,
                }
            },
        },
    }
    return list(codex_tree_to_spans(codex_statusline.render(state)))


ANSI_RE = re.compile(r"\x1b\[([0-9;]*)m")

ANSI_16 = {
    30: "#2e3436", 31: "#cc3333", 32: "#4ec9b0", 33: "#e8d166",
    34: "#3b8eea", 35: "#bc3fbc", 36: "#11a8cd", 37: "#cccccc",
    90: "#6e6a86", 91: "#f14c4c", 92: "#23d18b", 93: "#f5f543",
    94: "#3b8eea", 95: "#d670d6", 96: "#29b8db", 97: "#f5f5f5",
}


def xterm256_to_hex(n: int) -> str:
    if n < 16:
        base = 30 + n if n < 8 else 90 + (n - 8)
        return ANSI_16.get(base, "#cccccc")
    if n >= 232:
        v = 8 + (n - 232) * 10
        return f"#{v:02x}{v:02x}{v:02x}"
    n -= 16
    r = (n // 36) % 6
    g = (n // 6) % 6
    b = n % 6

    def c(x: int) -> int:
        return 0 if x == 0 else 55 + x * 40

    return f"#{c(r):02x}{c(g):02x}{c(b):02x}"


def dim_hex(hex_color: str) -> str:
    r = int(hex_color[1:3], 16) // 2
    g = int(hex_color[3:5], 16) // 2
    b = int(hex_color[5:7], 16) // 2
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_ansi(text: str):
    fg, dim, bold, bg = "#cccccc", False, False, None
    parts = ANSI_RE.split(text)
    for i, part in enumerate(parts):
        if i % 2 == 0:
            if part:
                yield part, fg, dim, bold, bg
            continue
        codes = [int(c) for c in part.split(";") if c] or [0]
        j = 0
        while j < len(codes):
            c = codes[j]
            if c == 0:
                fg, dim, bold, bg = "#cccccc", False, False, None
            elif c == 1:
                bold = True
            elif c == 2:
                dim = True
            elif c == 22:
                dim = bold = False
            elif 30 <= c <= 37 or 90 <= c <= 97:
                fg = ANSI_16.get(c, "#cccccc")
            elif c in (38, 48) and j + 1 < len(codes):
                mode = codes[j + 1]
                color = None
                if mode == 5 and j + 2 < len(codes):
                    color = xterm256_to_hex(codes[j + 2])
                    j += 2
                elif mode == 2 and j + 4 < len(codes):
                    r, g, b = codes[j + 2], codes[j + 3], codes[j + 4]
                    color = f"#{r:02x}{g:02x}{b:02x}"
                    j += 4
                if color:
                    if c == 38:
                        fg = color
                    else:
                        bg = color
            j += 1


def xml_escape(s: str) -> str:
    return (s.replace("&", "&amp;")
             .replace("<", "&lt;")
             .replace(">", "&gt;"))


def spans_to_row(parsed_spans):
    rects, spans, has_agy_mark = [], [], False
    col_x = 0.0
    sym_w = FONT_SIZE * (1624.0 / 2048.0)
    for s, fg, dim, bold, bg in parsed_spans:
        if MARK_AGY in s:
            has_agy_mark = True
            s = s.replace(MARK_AGY, " ")
        color = dim_hex(fg) if dim else fg
        weight = ' font-weight="bold"' if bold else ""
        spans.append(f'<tspan fill="{color}"{weight}>{xml_escape(s)}</tspan>')
        w = sum(sym_w if ch in "\U000f1b00\U000f1b01\U000f1b02" else CELL_W for ch in s)
        if bg:
            rects.append((col_x, w, bg))
        col_x += w
    return rects, "".join(spans), has_agy_mark


def load_agy_rects():
    root = ET.parse(AGY_SVG).getroot()
    out = []
    for elem in root.iter():
        if elem.tag.endswith("rect"):
            out.append((
                float(elem.attrib["x"]),
                float(elem.attrib["y"]),
                float(elem.attrib["width"]),
                float(elem.attrib["height"]),
                elem.attrib["fill"],
            ))
    return out


def build_rows(cwd: str):
    mid7 = D // 2
    rows = []
    for caption, fix in [
        ("claude — on pace, fable 1M, cache fresh",
         claude_fixture(cwd, u7=48, tl7=mid7, ctx=80, model="Fable", cache_left=3500,
                        ctx_size=1_000_000)),
        ("claude — deep underspend, purple ghost chasing",
         claude_fixture(cwd, u7=18, tl7=mid7, ctx=80, model="Sonnet", cache_left=1500)),
        ("claude — red alert, overspend, last cache minute",
         claude_fixture(cwd, u7=82, tl7=mid7, ctx=22, model="Opus", cache_left=45)),
        ("antigravity — neon 1M, under-pacing green",
         agy_fixture(cwd, used_pct=32, tl7=mid7, ctx=86, model="Gemini Neon (High)", effort="high")),
        ("antigravity — carbon 1M, mild overspend yellow",
         agy_fixture(cwd, used_pct=62, tl7=mid7, ctx=42, model="Gemini Carbon (Medium)", effort="medium")),
    ]:
        rows.append((caption, spans_to_row(parse_ansi(run_statusline(fix)))))

    codex_spans = run_codex_spans(cwd, u7=78, tl7=mid7, ctx_used=34, model="GPT-6.1-Terra", effort="high")
    rows.append(("codex — overspend red, 1M context", spans_to_row(codex_spans)))

    codex_cred = codex_tree_to_spans(
        codex_statusline.render(
            {
                "account": {
                    "rate_limits": [
                        {
                            "limit_id": "codex",
                            "primary_limit": {
                                "used_percent": 100,
                                "window_minutes": 300,
                                "resets_at": int(time.time()) + 3 * 3600,
                            },
                            "secondary_limit": {
                                "used_percent": 45,
                                "window_minutes": 10080,
                                "resets_at": int(time.time()) + mid7,
                            },
                        }
                    ]
                },
                "thread": {
                    "workspace": {"cwd": cwd},
                    "model": {"display_name": "GPT-6.1-Terra", "reasoning_level": "high"},
                    "usage": {
                        "context": {"used_percentage": 28, "context_window_size": 1_000_000},
                        "cost": {"total_credits": 14},
                    },
                },
            }
        )
    )
    rows.append(("codex — off subscription, running on credits", spans_to_row(codex_cred)))
    return rows


SVG_BG = "#161622"
SVG_FG_CAPTION = "#6e6a86"
FONT_SIZE = 20
CELL_W = FONT_SIZE * 0.602
CAPTION_SIZE = 11
ROW_GAP = 18
ROW_BLOCK = FONT_SIZE + CAPTION_SIZE + 8 + ROW_GAP
PAD_X = 36
PAD_Y = 36


def build_svg(rows) -> str:
    for path in (FONT, SYMBOLS_FONT):
        if not path.exists():
            sys.exit(f"error: font not found at {path}")
    font_b64 = base64.b64encode(FONT.read_bytes()).decode()
    sym_b64 = base64.b64encode(SYMBOLS_FONT.read_bytes()).decode()
    agy_rects = load_agy_rects()

    width = 1060
    height = PAD_Y * 2 + len(rows) * ROW_BLOCK - ROW_GAP

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<defs><style>",
        "@font-face {",
        '  font-family: "MesloLGS NF";',
        f'  src: url("data:font/ttf;base64,{font_b64}") format("truetype");',
        "}",
        "@font-face {",
        '  font-family: "PacmanStatusline Symbols";',
        f'  src: url("data:font/ttf;base64,{sym_b64}") format("truetype");',
        "}",
        'text.mono { font-family: "MesloLGS NF", "PacmanStatusline Symbols", "Menlo", monospace;',
        f'            font-size: {FONT_SIZE}px; }}',
        "text.caption { font-family: -apple-system, BlinkMacSystemFont, "
        '"SF Pro Text", sans-serif;',
        f'            font-size: {CAPTION_SIZE}px; '
        f'fill: {SVG_FG_CAPTION}; letter-spacing: 0.5px; }}',
        "</style></defs>",
        f'<rect width="{width}" height="{height}" fill="{SVG_BG}"/>',
    ]

    y = PAD_Y + CAPTION_SIZE
    for caption, (rects, tspans, has_agy_mark) in rows:
        out.append(
            f'<text x="{PAD_X}" y="{y}" class="caption">'
            f'{xml_escape(caption.upper())}</text>'
        )
        for rx, rw, bg in rects:
            out.append(
                f'<rect x="{PAD_X + rx:.1f}" y="{y + 10}" '
                f'width="{rw:.1f}" height="{FONT_SIZE + 1}" fill="{bg}"/>'
            )
        if has_agy_mark:
            scale = 1.32
            ox = PAD_X - 1.5
            oy = y + 11.5
            for rx, ry, rw, rh, fill in agy_rects:
                out.append(
                    f'<rect x="{ox + rx * scale:.2f}" y="{oy + ry * scale:.2f}" '
                    f'width="{rw * scale + 0.1:.2f}" height="{rh * scale + 0.1:.2f}" fill="{fill}"/>'
                )
        text_x = PAD_X + (FONT_SIZE * (1624.0 / 2048.0) - CELL_W) if has_agy_mark else PAD_X
        out.append(
            f'<text x="{text_x:.1f}" y="{y + FONT_SIZE + 6}" class="mono" '
            f'xml:space="preserve">{tspans}</text>'
        )
        y += ROW_BLOCK

    out.append("</svg>")
    return "\n".join(out)


def rasterize_to_png() -> None:
    subprocess.run(
        [
            "rsvg-convert",
            "-w", str(PNG_WIDTH),
            "-o", str(OUTPUT_PNG),
            str(OUTPUT_SVG),
        ],
        capture_output=True, check=True,
    )


def main() -> int:
    cwd = setup_fake_repo()
    rows = build_rows(cwd)

    svg = build_svg(rows)
    OUTPUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_SVG.write_text(svg)
    svg_kb = OUTPUT_SVG.stat().st_size / 1024
    print(f"wrote {OUTPUT_SVG.relative_to(REPO)} ({svg_kb:.1f} KB, {len(rows)} rows)")

    rasterize_to_png()
    png_kb = OUTPUT_PNG.stat().st_size / 1024
    print(f"wrote {OUTPUT_PNG.relative_to(REPO)} ({png_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
