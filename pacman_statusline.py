#!/usr/bin/env python3
"""A status line for Claude Code, Codex and Antigravity that shows the week as a game of Pac-Man.

Claude Code and Antigravity run this file, send JSON on standard input and show the line it prints.
Codex keeps it running as a local MCP server (`--codex`) and asks it to draw. `--explain` prints
an example of everything it can show, with a caption for each.
"""

import datetime
import json
import math
import os
import re
import subprocess
import sys
import time
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

DAY = 24 * 60 * 60
WEEK = 7 * DAY
CELLS = 10

# Private-use characters drawn by the two fonts in fonts/, above the range Nerd Fonts use.
PAC_LEFT, CLAUDE, CODEX, ANTIGRAVITY = "\U000f1b00", "\U000f1b01", "\U000f1b02", "\U000f1b03"
PAC_RIGHT, GHOST, CUP = "\U000f1b04", "\U000f1b05", "\U000f1b06"
MARKS = {"claude": (CLAUDE, "#f0855c"), "codex": (CODEX, "#6b8aff"), "antigravity": (ANTIGRAVITY, "#4285f4")}

DIM, PURPLE, AMBER = "#808080", "#875fff", "#f59e0b"
REPO_COLORS = """#ff0000 #ff5f00 #ffaf00 #ffff00 #afff00 #00ff00 #00ff87 #00ffff
                 #00d7ff #00afff #0087ff #875fff #af00ff #d700af #ff0087 #ff5faf""".split()
MODELS = {"orchestrator": ("orch", "#d787ff"), "neon": ("neon", "#00d7ff"), "carbon": ("carbon", "#af87ff"),
          "helium": ("helium", "#ffd75f"), "hydrogen": ("hydrogen", "#5faf5f"), "fable": ("fable", "#d787ff"),
          "opus": ("opus", "#ffaf00"), "sonnet": ("sonnet", "#5fafff"), "haiku": ("haiku", "#5faf5f")}  # fmt: skip
EFFORTS = {"low": "lo", "medium": "med", "high": "hi", "xhigh": "xhi", "max": "max"}


@dataclass
class Window:
    """One usage limit: percent used, and when it starts again (seconds since 1970)."""

    used: int
    resets_at: Optional[int] = None

    def left(self, now):
        return max(0, self.resets_at - now) if self.resets_at else 0


@dataclass
class State:
    """What any of the three programs says about itself. A field it does not send stays empty."""

    program: str
    cwd: str = ""
    week: Optional[Window] = None
    five_hours: Optional[Window] = None
    credits: str = ""
    context_left: Optional[int] = None
    million: bool = False
    model: str = ""
    effort: str = ""
    cache_left: Optional[int] = None  # seconds; 0 when cold, None when there is nothing to show
    cache_steps: tuple = (1800, 600, 300, 120)  # seconds left at which the cup changes color
    has_history: bool = False
    columns: Optional[int] = None


# Reading what each program sends


def number(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else None


def percent(value):
    return None if number(value) is None else max(0, round(value))


def seconds(value):
    return None if number(value) is None else int(value)


def section(data, *names):
    """The nested object at `names`, or an empty one where anything is missing or not an object."""
    for name in names:
        data = data.get(name) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def string(value):
    return value if isinstance(value, str) else ""


def read_window(used, resets_at):
    return None if percent(used) is None else Window(percent(used), seconds(resets_at))


def read_claude(data, now):
    limits, context, cache = section(data, "rate_limits"), section(data, "context_window"), section(data, "prompt_cache")
    week, five = section(limits, "seven_day"), section(limits, "five_hour")
    history = (number(context.get("total_input_tokens")) or 0) > 0
    # A resumed session has a history but no cache record until its first request.
    cache_left = 0 if history and not cache else None
    if cache.get("caching_observed") is True:
        warm = cache.get("warm") is True
        cache_left = max(0, (seconds(cache.get("expires_at")) or 0) - now) if warm else 0
    columns = os.environ.get("COLUMNS", "")
    return State(
        "claude",
        week=read_window(week.get("used_percentage"), week.get("resets_at")),
        five_hours=read_window(five.get("used_percentage"), five.get("resets_at")),
        effort=string(section(data, "effort").get("level")),
        cache_left=cache_left,
        cache_steps=(180, 120, 60, 30) if cache.get("ttl") == "5m" else State.cache_steps,
        has_history=history,
        columns=int(columns) - 4 if columns.isdigit() else None,
        **read_shared(data),
    )


def read_antigravity(data, now):
    quota, model = section(data, "quota"), section(data, "model")
    # The limit this model draws on, such as gemini-weekly. Models of other companies have their own.
    family = string(model.get("quota_bucket")).rpartition("-")[0]
    if not family:
        family = "3p" if re.search("claude|opus|sonnet|haiku|fable|gpt", str(model.values()), re.I) else "gemini"

    def bucket(period):
        found = section(quota, f"{family}-{period}")
        fraction = number(found.get("remaining_fraction"))
        if fraction is None or found.get("disabled") is True:
            return None
        resets_at = seconds(found.get("reset_in_seconds"))
        resets_at = now + resets_at if resets_at else iso_seconds(found.get("reset_time"))
        return Window(percent((1 - fraction) * 100), resets_at)

    amounts = [number(b.get("remaining_amount")) for b in quota.values() if isinstance(b, dict) and not b.get("disabled")]
    amount = next((a for a in amounts if a is not None), None)
    columns = seconds(data.get("terminal_width"))
    return State(
        "antigravity",
        week=bucket("weekly"),
        five_hours=bucket("5h"),
        credits="" if amount is None else amount_of(amount) + " credits left",
        effort=string(model.get("effort")),
        columns=columns - 4 if columns else None,
        **read_shared(data),
    )


def read_shared(data):
    """The fields that Claude Code and Antigravity send in the same shape."""
    context, model = section(data, "context_window"), section(data, "model")
    # Both count this against the point where the conversation is compacted, not the full window.
    left = percent(context.get("remaining_percentage"))
    return {
        "cwd": string(section(data, "workspace").get("current_dir")) or string(data.get("cwd")),
        "context_left": None if left is None else min(100, left),
        "million": (number(context.get("context_window_size")) or 0) >= 1_000_000,
        "model": string(model.get("id")) + " " + string(model.get("display_name")),
    }


def read_codex(data, now):
    thread = section(data, "thread")
    context, cost, model = section(thread, "usage", "context"), section(thread, "usage", "cost"), section(thread, "model")
    windows = {}
    limits = section(data, "account").get("rate_limits")
    limits = [limit for limit in limits if isinstance(limit, dict)] if isinstance(limits, list) else []
    for limit in sorted(limits, key=lambda limit: limit.get("limit_id") != "codex"):
        for name in ("primary_limit", "secondary_limit"):
            found = section(limit, name)
            window = read_window(found.get("used_percent"), found.get("resets_at"))
            if window:
                windows.setdefault(number(found.get("window_minutes")), window)
    size, used = number(context.get("context_window_size")), number(context.get("used_percentage"))
    if used is None and size and number(context.get("used_tokens")) is not None:
        used = 100 * context["used_tokens"] / size
    spent = number(cost.get("total_credits"))
    return State(
        "codex",
        cwd=string(section(thread, "workspace").get("cwd")),
        week=windows.get(WEEK // 60),
        five_hours=windows.get(300),
        credits=amount_of(spent) + " credits used" if spent else "",
        context_left=None if used is None else min(100, max(0, 100 - round(used))),
        million=(size or 0) >= 1_000_000,
        model="-".join((string(model.get("display_name")) or string(model.get("id")) or "codex").split()),
        effort=string(model.get("reasoning_level")),
    )


def amount_of(value):
    return f"{value:,.0f}" if value == round(value) else f"{value:,.1f}"


def iso_seconds(value):
    try:
        return int(datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (AttributeError, ValueError):
        return None


# Drawing. A segment is a list of (text, color) or (text, color, background) pieces.


def pace(window, now):
    """How far use is from an even week, and where an even week would be now, in percent.

    Early overspending and late underspending count most: the first grows and the second is lost.
    """
    remaining = min(WEEK, window.left(now)) * 100 // WEEK
    target = 100 - remaining
    weight = remaining if window.used >= target else target
    return int((window.used - target) * (50 + 150 * weight**2 // 10000) / 100), target


def pace_color(score):
    steps = [(-20, PURPLE), (-6, "green"), (6, "primary"), (15, "yellow")]
    return next((color for ceiling, color in steps if score <= ceiling), "red")


def ghost_cell(pac, score):
    """Behind Pac-Man when too little is used, ahead of him when too much is. It closes in as things get worse."""
    if score < -20:
        return pac - max(1, 3 - (-score - 20) // 10)
    if score < -6:
        return pac - max(3, 4 - (-score - 7) // 7)
    if score > 15:
        return pac + 1
    if score > 6:
        return pac + max(1, 3 - (score - 6) // 4)
    return -1


def draw_week(window, now):
    label = (f"7d {window.used}%", DIM)
    if not window.resets_at:
        return [label]
    score, target = pace(window, now)
    color = pace_color(score)
    pac, pellet = (min(CELLS - 1, value * CELLS // 100) for value in (window.used, target))
    ghost = ghost_cell(pac, score)
    out = [label, ("│", DIM)]
    for cell in range(CELLS):
        if cell == pac:
            out.append((PAC_LEFT if score > 6 else PAC_RIGHT, color))
        elif cell == ghost:
            out.append((GHOST, color))
        elif cell < pac:
            out.append((" ", DIM))
        elif cell == pellet:
            out.append(("●", color))
        else:
            out.append(("·", color if cell < pellet else DIM))
    return [*out, ("│", DIM), (timer(window.left(now)), DIM)]


def draw_limit(state, now):
    """The weekly gauge, or what replaces it when a limit is used up."""
    spent = [w for w in (state.week, state.five_hours) if w and w.used >= 100]
    if not spent:
        if state.week:
            return draw_week(state.week, now)
        return [(state.credits, AMBER)] if state.credits else []
    out = [("limit reached", AMBER)]
    if spent[0].left(now):
        out.append((f" back in {timer(spent[0].left(now))[:-1]}", DIM))
    return [*out, (f" {state.credits}", DIM)] if state.credits else out


def timer(left):
    if left < 99 * 60:
        return f"{(left + 30) // 60}m↻"
    return f"{(left + 1800) // 3600}h↻" if left < DAY else f"{(left + DAY // 2) // DAY}d↻"


def draw_context(left):
    if left is None:
        return []
    if left <= 10:
        color = "#ef4444"
    else:  # green to orange between 50 and 20, then to red
        part = max(0, 50 - left) / 30 if left >= 20 else (20 - left) / 20
        start, end = ((34, 197, 94), (234, 88, 12)) if left >= 20 else ((234, 88, 12), (219, 68, 68))
        part = part * (2 - part) if left >= 20 else part
        color = "#" + "".join(f"{round(a + (b - a) * part):02x}" for a, b in zip(start, end))
    return [(f"ctx {left}% left", color)]


def draw_cache(state):
    """Minutes until the prompt cache goes cold. A red mark means that the next message pays for the history again."""
    left = state.cache_left
    if left is None:
        return []
    if not left:
        return [(CUP, DIM), ("▴", "red")] if state.has_history else [(CUP, DIM)]
    minutes, (gold, blue, block, red) = f" {left // 60}m", state.cache_steps
    if left <= block:
        return [(f" {CUP} ", "#ffffff", "#005fff"), (minutes, "red" if left <= red else "primary")]
    if left <= blue:
        return [(CUP, "#00afff"), (minutes, "primary")]
    return [(CUP, "#d7af00" if left <= gold else "#af8700"), (minutes, DIM)]


def draw_model(state, now):
    words = state.model.lower()
    names = [MODELS[key] for key in MODELS if key in words]
    if not words.strip():
        return []
    name, color = names[0] if names else (printable(words.split()[0]), "#8a8a8a")
    if len(names) > 1:
        name += "·" + names[1][0][:4]
    if state.week and (state.week.used >= 100 or state.week.resets_at and pace(state.week, now)[0] > 15):
        name, color = name + "!!", "red"
    out = [(name + ("·1M" if state.million else ""), color)]
    return [*out, ("·" + EFFORTS.get(state.effort, state.effort[:3]), DIM)] if state.effort else out


def git(cwd, *args):
    """Run Git without locks, downloads, or anything that the repository itself could make it run."""
    safe = ("core.fsmonitor=false", "core.hooksPath=/dev/null", "safe.bareRepository=explicit")
    command = ["git", "--no-optional-locks", *(word for setting in safe for word in ("-c", setting)), *args]
    try:
        out = subprocess.run(
            command,
            cwd=cwd,
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=2,
        )
        return out.stdout.decode(errors="replace").rstrip("\n") if out.returncode == 0 else ""
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def cksum(name):
    """The POSIX cksum of a name, which gives each repository a color that never changes."""
    data, crc = name.encode(errors="replace"), 0
    for byte in data + len(data).to_bytes((len(data).bit_length() + 7) // 8, "little"):
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xFFFFFFFF
    return crc ^ 0xFFFFFFFF


@lru_cache(maxsize=16)
def draw_place(cwd, _turn):
    """Return (folder and branch, changes). Codex keeps the process alive, so `_turn` renews this every 20 seconds."""
    if not os.path.isabs(cwd) or "\0" in cwd:
        return [], []
    paths = git(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir", "--show-prefix").split("\n")
    if len(paths) < 3:
        home = str(Path.home())
        shown = "~" + cwd[len(home) :] if (cwd + "/").startswith(home + "/") else cwd
        return [(printable(shown), REPO_COLORS[cksum(shown) % 16])], []
    root, git_dir, common_dir = paths[:3]
    name = Path(root).name
    parts = [part for part in "".join(paths[3:]).split("/") if part]
    shown = "/".join([name, *(part[0] for part in parts[:-1]), *parts[-1:]])
    place, changes = [(printable(shown), REPO_COLORS[cksum(name) % 16])], []

    branch = commit = ""
    modified = untracked = 0
    status = git(cwd, "status", "--porcelain=v2", "--branch", "--no-ahead-behind", "-z")
    if not status:  # too slow, or it failed
        branch = git(cwd, "symbolic-ref", "--short", "HEAD")
        changes.append(("…", DIM))
    records = iter(status.split("\0"))
    for record in records:
        if record.startswith("# branch.head "):
            branch = record[14:]
        elif record.startswith("# branch.oid "):
            commit = record[13:]
        elif record.startswith("? "):
            untracked += 1
        elif record.startswith(("1 ", "2 ", "u ")):
            modified += 1
            if record.startswith("2 "):
                next(records, None)  # the old name of a renamed file
    branch = commit[:7] if branch == "(detached)" else branch
    if branch:
        place.append((" " + printable(branch), "yellow" if branch in ("main", "master") else "cyan"))
    if git_dir != common_dir:
        place.append((" ⎇", DIM))
    added = deleted = 0
    if modified and commit != "(initial)":
        for line in git(cwd, "diff", "--numstat", "--no-ext-diff", "--no-textconv", "HEAD", "--").split("\n"):
            plus, minus = (line + "\t\t").split("\t")[:2]
            added += int(plus) if plus.isdigit() else 0
            deleted += int(minus) if minus.isdigit() else 0
    for count, form, color in ((modified, "!{}", DIM), (untracked, "?{}", DIM), (added, "+{}", "green"), (deleted, "-{}", "red")):
        if count:
            changes.append(((" " if changes else "") + form.format(count), color))
    return place, changes


def printable(text):
    return "".join(c if c.isprintable() else "�" for c in text)[:256]


def width(segments):
    """Columns in a terminal. Chinese, Japanese and emoji characters take two."""
    text = "  ".join("".join(piece[0] for piece in segment) for segment in segments)
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def draw(state, now=None, place=None):
    """The whole line as segments. In a narrow terminal the changes go first, then the branch is cut, then the folder goes."""
    now = int(time.time()) if now is None else now
    where, changes = place or draw_place(state.cwd, int(time.monotonic() // 20))
    before = [[MARKS[state.program]]]
    after = [draw_limit(state, now), draw_context(state.context_left), draw_cache(state), draw_model(state, now)]
    after = [segment for segment in after if segment]
    places = [where, *(shorten(where, length) for length in range(len(where[1][0]) - 1, 5, -1))] if len(where) > 1 else [where]
    for middle, last in [(where, changes), *((p, []) for p in places), (where[:1], []), ([], [])]:
        line = [*before, *([middle] if middle else []), *after, *([last] if last else [])]
        if state.columns is None or width(line) <= state.columns:
            break
    return line


def shorten(where, length):
    """The folder with its branch cut to `length` characters."""
    folder, (branch, color), *rest = where
    return [folder, (branch[: length - 1] + "…", color), *rest]


# Writing


ANSI = {"red": "31", "green": "32", "yellow": "33", "cyan": "36", "primary": "39", DIM: "90"}


def ansi(color, layer=38):
    return ANSI.get(color) or f"{layer};2;" + ";".join(str(int(color[i : i + 2], 16)) for i in (1, 3, 5))


def to_terminal(segments):
    def piece(text, color, background=None):
        return f"\033[{ansi(color)}{';' + ansi(background, 48) if background else ''}m{text}\033[0m"

    return "  ".join("".join(piece(*p) for p in segment) for segment in segments)


def to_codex(segments):
    def text(value, props):
        return {"type": "text", "props": props, "children": value}

    children = [text([text([p[0]], {"color": p[1]}) for p in s], {"preserveWhitespace": True}) for s in segments]
    return {"type": "row", "props": {"gap": 2, "rowGap": 0, "wrap": "wrap"}, "children": children}


# Codex: newline-delimited JSON-RPC over standard input and output


URI = "ui://pacman-statusline/footer"
TOOL = {
    "name": "statusline",
    "title": "Pac-Man",
    "description": "Show weekly pace, context, model and Git changes in the Codex footer.",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {"openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}},
}


def answer(method, params):
    if method == "initialize":
        info = {"name": "pacman-statusline", "version": "1.1"}
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}, "resources": {}}, "serverInfo": info}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call" and params.get("name") == TOOL["name"]:
        return {"content": [{"type": "text", "text": f"The status line is the resource {URI}."}]}
    if method == "resources/list":
        return {"resources": [{"name": "footer", "uri": URI, "mimeType": "application/json"}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read" and params.get("uri") == URI:
        state = read_codex(section(params, "_meta", "com.openai/codex-statusline-state"), int(time.time()))
        text = json.dumps(to_codex(draw(state)), ensure_ascii=False)
        return {"contents": [{"uri": URI, "mimeType": "application/json", "text": text}]}
    return {} if method == "ping" else None


def serve_codex():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
        except ValueError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        else:
            if not isinstance(request, dict) or not isinstance(request.get("method"), str):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                try:
                    result = answer(request["method"], section(request, "params"))
                except Exception as error:  # one bad message must not end the server
                    reply["error"] = {"code": -32603, "message": f"{type(error).__name__}"}
                else:
                    if result is None:
                        reply["error"] = {"code": -32601, "message": "Unknown method, tool or resource"}
                    else:
                        reply["result"] = result
        print(json.dumps(reply), flush=True)


# Examples, with a caption for each. The README's picture is drawn from these.


def examples():
    def state(program, used, left, context, model, effort="high", **more):
        return State(program, week=Window(used, int(left * DAY)), context_left=context, model=model, effort=effort, **more)

    warm = {"cache_left": 58 * 60, "has_history": True}
    clean = ([("my-project", "#ff5faf"), (" main", "yellow")], [])
    busy = ([("my-project", "#ff5faf"), (" fix-login", "cyan")], [("!2", DIM), (" ?1", DIM), (" +48", "green"), (" -9", "red")])
    return [
        ("On pace: Pac-Man is at the pellet", state("claude", 48, 3.5, 60, "opus", million=True, **warm), clean),
        ("A little unused: a ghost follows him", state("antigravity", 45, 3, 86, "neon", million=True), clean),
        ("A lot unused: the ghost is close, and what is left on reset day is lost", state("codex", 52, 1.2, 66, "gpt-6.1-terra"), clean),
        ("Too fast: he turns round, and a ghost is ahead", state("antigravity", 62, 3.5, 42, "carbon", "medium"), clean),
        ("Much too fast: the ghost has him, and the model name warns you", state("codex", 78, 3.5, 24, "gpt-6.1-terra", million=True), clean),
        ("Uncommitted work: 2 files changed, 1 new, 48 lines added, 9 removed", state("claude", 48, 3.5, 60, "sonnet", **warm), busy),
        ("The prompt cache goes cold in 4 minutes", state("claude", 48, 3.5, 31, "opus", cache_left=4 * 60 + 5, has_history=True), clean),
        ("It is cold: your next message pays for the whole conversation again", state("claude", 48, 3.5, 31, "opus", cache_left=0, has_history=True), clean),
        ("The five-hour limit is used up", State("claude", week=Window(48, 3 * DAY), five_hours=Window(100, 2 * 3600), context_left=60, model="opus"), clean),
    ]  # fmt: skip


def explain():
    for caption, state, place in examples():
        print(f"\n{caption}\n  {to_terminal(draw(state, 0, place))}")
    print()


def main():
    if "--codex" in sys.argv:
        return serve_codex()
    if "--explain" in sys.argv:
        return explain()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = section({"input": json.load(sys.stdin)}, "input")
    except ValueError:
        data = {}
    now = int(time.time())
    antigravity = data.get("product") == "antigravity"
    try:
        segments = draw((read_antigravity if antigravity else read_claude)(data, now), now)
    except Exception:  # a bare mark says more than an empty line
        segments = [[MARKS["antigravity" if antigravity else "claude"]]]
    print(to_terminal(segments))


if __name__ == "__main__":
    main()
