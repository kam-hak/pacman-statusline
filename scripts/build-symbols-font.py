#!/usr/bin/env python3
"""Build the two fonts in fonts/ from assets/*.svg. Run it after changing a drawing:

    uv run --with fonttools python3 scripts/build-symbols-font.py

  - PacmanStatuslineSymbols.ttf (one color: both Pac-Men, ghost, cup, Claude, Codex)
  - PacmanStatuslineColor.ttf   (COLRv0 + CPAL with glyf fallback: Antigravity)

Keeping monochrome and color glyphs in separate fonts guarantees every terminal
tints monochrome symbols with ANSI foreground colors while rendering the
Antigravity mark in full color where COLRv0 is supported.
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.transform import Transform
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import SVGPath

UPM = 2048
ASC = 1638
DESC = -410
ADV = 1624
CENTER_X = ADV / 2
CENTER_Y = 605.0

# Code point, glyph name, drawing and size of each one-color symbol.
SYMBOLS = [
    (0xF1B00, "pacman_left", "pacman-left.svg", 1400.0),
    (0xF1B01, "claude_mark", "claude.svg", 1440.0),
    (0xF1B02, "codex_mark", "codex.svg", 1380.0),
    (0xF1B04, "pacman_right", "pacman-right.svg", 1400.0),
    (0xF1B05, "ghost", "ghost.svg", 1400.0),
    (0xF1B06, "cup", "cup.svg", 1400.0),
]
CP_ANTIGRAVITY = 0xF1B03


def hex_to_rgba(color: str) -> tuple[float, float, float, float]:
    h = color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
        1.0,
    )


def svg_path_to_glyph(svg_path: Path, target_size: float = 1580.0):
    parsed = SVGPath(str(svg_path))
    bpen = BoundsPen(None)
    parsed.draw(bpen)
    if bpen.bounds is None:
        raise RuntimeError(f"no drawable paths in {svg_path}")
    xmin, ymin, xmax, ymax = bpen.bounds
    width, height = xmax - xmin, ymax - ymin
    scale = target_size / max(width, height)
    cx = (xmin + xmax) / 2.0
    cy = (ymin + ymax) / 2.0
    xform = Transform(
        scale,
        0,
        0,
        -scale,
        CENTER_X - cx * scale,
        CENTER_Y + cy * scale,
    )
    tt_pen = TTGlyphPen(None)
    cu2qu = Cu2QuPen(tt_pen, max_err=1.0, reverse_direction=True)
    parsed.draw(TransformPen(cu2qu, xform))
    return tt_pen.glyph()


def rect_glyph(x0: int, y0: int, x1: int, y1: int):
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()
    return pen.glyph()


def parse_color_rects(svg_path: Path, target_width: float = 1620.0):
    root = ET.parse(svg_path).getroot()
    vb = [float(v) for v in root.attrib["viewBox"].split()]
    vb_w, vb_h = vb[2], vb[3]
    scale = target_width / vb_w
    origin_x = CENTER_X - (vb_w * scale) / 2.0
    origin_y = CENTER_Y - (vb_h * scale) / 2.0

    fb_pen = TTGlyphPen(None)
    layer_glyphs = {}
    palette_idx: dict[str, int] = {}
    palette: list[tuple[float, float, float, float]] = []
    layers: list[tuple[str, int]] = []

    for idx, elem in enumerate(root.iter()):
        if not elem.tag.endswith("rect"):
            continue
        rx = float(elem.attrib["x"])
        ry = float(elem.attrib["y"])
        rw = float(elem.attrib["width"])
        rh = float(elem.attrib["height"])
        fill = elem.attrib["fill"]

        x0 = round(origin_x + rx * scale)
        x1 = round(origin_x + (rx + rw) * scale)
        y1 = round(origin_y + (vb_h - ry) * scale)
        y0 = round(origin_y + (vb_h - ry - rh) * scale)

        fb_pen.moveTo((x0, y0))
        fb_pen.lineTo((x0, y1))
        fb_pen.lineTo((x1, y1))
        fb_pen.lineTo((x1, y0))
        fb_pen.closePath()

        if fill not in palette_idx:
            palette_idx[fill] = len(palette)
            palette.append(hex_to_rgba(fill))
        lname = f"layer_{idx}"
        layer_glyphs[lname] = rect_glyph(x0, y0, x1, y1)
        layers.append((lname, palette_idx[fill]))

    return fb_pen.glyph(), layer_glyphs, palette, layers


def finalize_font(
    out_path: Path,
    family: str,
    ps_name: str,
    glyph_order: list[str],
    cmap: dict[int, str],
    glyf_map: dict,
    colr: tuple | None = None,
) -> None:
    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyf_map)

    hmtx = {}
    for name in glyph_order:
        g = fb.font["glyf"][name]
        g.recalcBounds(fb.font["glyf"])
        lsb = g.xMin if getattr(g, "numberOfContours", 0) > 0 else 0
        hmtx[name] = (ADV, lsb)

    fb.setupHorizontalMetrics(hmtx)
    fb.setupHorizontalHeader(ascent=ASC, descent=DESC)
    fb.setupNameTable(
        {
            "familyName": family,
            "styleName": "Regular",
            "uniqueFontIdentifier": ps_name,
            "fullName": f"{family} Regular",
            "version": "Version 1.0",
            "psName": ps_name,
        }
    )
    fb.setupOS2(
        sTypoAscender=ASC,
        sTypoDescender=DESC,
        usWinAscent=ASC,
        usWinDescent=-DESC,
    )
    fb.setupPost()

    if colr is not None:
        glyph_name, palette, layers = colr
        fb.font["CPAL"] = buildCPAL([palette])
        fb.font["COLR"] = buildCOLR({glyph_name: layers}, version=0)

    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3_849_984_000  # 2026-01-01, so that the same drawings give the same bytes
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fb.font.save(out_path)


def build_fonts(assets_dir: Path, out_dir: Path) -> tuple[Path, Path]:
    mono_path = out_dir / "PacmanStatuslineSymbols.ttf"
    color_path = out_dir / "PacmanStatuslineColor.ttf"

    finalize_font(
        mono_path,
        family="PacmanStatusline Symbols",
        ps_name="PacmanStatuslineSymbols-Regular",
        glyph_order=[".notdef", *(name for _, name, _, _ in SYMBOLS)],
        cmap={code: name for code, name, _, _ in SYMBOLS},
        glyf_map={
            ".notdef": TTGlyphPen(None).glyph(),
            **{name: svg_path_to_glyph(assets_dir / svg, size) for _, name, svg, size in SYMBOLS},
        },
    )

    ag_fb, ag_layers, palette, colr_layers = parse_color_rects(
        assets_dir / "antigravity.svg", target_width=1600.0
    )
    color_glyf = {
        ".notdef": TTGlyphPen(None).glyph(),
        "antigravity_mark": ag_fb,
        **ag_layers,
    }
    finalize_font(
        color_path,
        family="PacmanStatusline Color",
        ps_name="PacmanStatuslineColor-Regular",
        glyph_order=[".notdef", "antigravity_mark", *ag_layers.keys()],
        cmap={CP_ANTIGRAVITY: "antigravity_mark"},
        glyf_map=color_glyf,
        colr=("antigravity_mark", palette, colr_layers),
    )

    return mono_path, color_path


def main() -> int:
    repo = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--out-dir", type=Path, default=repo / "fonts")
    args = ap.parse_args()
    mono, color = build_fonts(repo / "assets", args.out_dir)
    print(mono)
    print(color)
    return 0


if __name__ == "__main__":
    sys.exit(main())
