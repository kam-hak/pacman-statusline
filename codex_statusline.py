"""A Codex statusline provider using newline-delimited MCP over stdio."""

import json
import os
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path

URI = "ui://pacman-statusline/footer"
TOOL = {
    "name": "statusline",
    "title": "Pac-Man",
    "description": "Show weekly pacing, context, model and Git details in the Codex footer.",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {
        "openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}
    },
}


WEEK = 7 * 24 * 60 * 60
FIVE_HOUR = 5 * 60 * 60
DIM = "#808080"
PURPLE = "#875fff"
AMBER = "#f59e0b"
REPO_COLORS = (
    "#ff0000",
    "#ff5f00",
    "#ffaf00",
    "#ffff00",
    "#afff00",
    "#00ff00",
    "#00ff87",
    "#00ffff",
    "#00d7ff",
    "#00afff",
    "#0087ff",
    PURPLE,
    "#af00ff",
    "#d700af",
    "#ff0087",
    "#ff5faf",
)
PAC, GHOST, OCTO, BOLT = "\U000f0baf", "\U000f02a0", "\uf113", "\uf0e7"
CODEX_COLOR = "#6b8aff"


def load_codepoints():
    values = {"PAC_L_CODEPOINT": "\U000f1b00", "MARK_CODEX_CODEPOINT": "\U000f1b02"}
    config = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        for line in (config / "pacman-statusline/config").read_text().splitlines():
            for key in values:
                if line.startswith(f"{key}="):
                    value = int(line.split("=", 1)[1], 0)
                    if 0xF0000 <= value <= 0xFFFFD:
                        values[key] = chr(value)
    except (OSError, ValueError):
        pass
    return values["PAC_L_CODEPOINT"], values["MARK_CODEX_CODEPOINT"]


PAC_LEFT, MARK_CODEX = load_codepoints()


def text(value, color):
    return {"type": "text", "props": {"color": color}, "children": [value]}


def group(*parts):
    return {"type": "text", "props": {"preserveWhitespace": True}, "children": parts}


def label(value):
    return "".join(c if c.isprintable() else "�" for c in value)[:256]


def limit_windows(account):
    limits = account.get("rate_limits") or []
    weekly = five_hour = None
    for limit in sorted(limits, key=lambda item: item.get("limit_id") != "codex"):
        for key in ("primary_limit", "secondary_limit"):
            window = limit.get(key)
            if not window:
                continue
            mins = window.get("window_minutes")
            if weekly is None and mins == WEEK // 60:
                weekly = window
            elif five_hour is None and mins == FIVE_HOUR // 60:
                five_hour = window
    return weekly, five_hour


def weekly_limit(account):
    return limit_windows(account)[0]


def credits_label(cost):
    if not isinstance(cost, dict):
        return None
    credits = cost.get("total_credits")
    if isinstance(credits, (int, float)) and credits > 0:
        if float(credits).is_integer():
            return f"{int(credits)}cr"
        return f"{credits:.1f}cr"
    usd = cost.get("total_cost_usd")
    if isinstance(usd, (int, float)) and usd > 0:
        return f"${usd:.2f}"
    return None


def credits_badge(amount_label, sub_resets_at, now):
    parts = [text(f"{BOLT} {amount_label}" if amount_label else f"{BOLT} limit", AMBER)]
    if sub_resets_at:
        left = max(0, int(sub_resets_at) - now)
        if left > 0:
            parts.append(text(f" · sub {timer(left)}", DIM))
    return group(*parts)


def timer(seconds):
    if seconds < 5940:
        return f"{(seconds + 30) // 60}m↻"
    if seconds < 86400:
        return f"{(seconds + 1800) // 3600}h↻"
    return f"{(seconds + 43200) // 86400}d↻"


def ghost_position(pos, score):
    if score < -20:
        return pos - max(1, 3 - (-score - 20) // 10)
    if score < -6:
        return pos - max(3, 4 - (-score - 7) // 7)
    if score > 15:
        return pos + 1
    if score > 6:
        return pos + max(1, 3 - (score - 6) // 4)
    return -1


def gauge(window, now):
    used = max(0, round(window["used_percent"]))
    if not window.get("resets_at"):
        return text(f"7d│{used}%", DIM), False
    left = max(0, min(WEEK, int(window["resets_at"]) - now))
    remaining = left * 100 // WEEK
    target = 100 - remaining
    # Early overspending and late underspending weigh more, as in the Bash gauge.
    weight = remaining if used >= target else target
    score = int((used - target) * (50 + 150 * weight**2 // 10000) / 100)
    color = next(
        (
            c
            for ceiling, c in [
                (-20, PURPLE),
                (-6, "green"),
                (6, "primary"),
                (15, "yellow"),
            ]
            if score <= ceiling
        ),
        "red",
    )
    pos, pellet = min(9, used // 10), min(9, target // 10)
    ghost = ghost_position(pos, score)
    cells = [text("7d│", DIM)]
    for i in range(10):
        if i == pos:
            cells.append(text(PAC_LEFT if score > 6 else PAC, color))
        elif i == ghost:
            cells.append(text(GHOST, color))
        elif i < pos:
            cells.append(" ")
        elif i == pellet:
            cells.append(text("●", color))
        else:
            cells.append(text("·", color if i < pellet else DIM))
    if left:
        cells.append(text(timer(left), "primary" if max(pos, pellet) == 9 else DIM))
    return group(*cells), score > 15


def git(cwd, *args, timeout=0.75):
    try:
        return subprocess.check_output(
            [
                "/usr/bin/git",
                "--no-optional-locks",
                "--no-lazy-fetch",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=cwd,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            errors="replace",
        ).rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        return ""


@lru_cache(maxsize=64)
def repo_color(name):
    try:
        result = subprocess.check_output(
            ["/usr/bin/cksum"], input=name.encode(), timeout=0.3
        )
        return REPO_COLORS[int(result.split()[0]) % len(REPO_COLORS)]
    except (OSError, subprocess.SubprocessError):
        return "status-path"


@lru_cache(maxsize=16)
def repository(cwd, interval):
    paths = git(
        cwd,
        "rev-parse",
        "--path-format=absolute",
        "--show-toplevel",
        "--git-dir",
        "--git-common-dir",
    ).splitlines()
    if len(paths) != 3:
        loc = cwd
        if Path(cwd).is_relative_to(Path.home()):
            loc = str(Path("~") / Path(cwd).relative_to(Path.home()))
        return text(label(loc), repo_color(loc)), None
    root, git_dir, common_dir = paths
    name = Path(root).name
    parts = Path(os.path.relpath(os.path.realpath(cwd), root)).parts
    loc = "/".join([name, *(p[0] for p in parts[:-1]), *parts[-1:]])
    place = [text(label(loc), repo_color(name))]
    branch, stats = git_summary(root, git_dir != common_dir, interval)
    if branch:
        color = "yellow" if branch in ("main", "master") else "cyan"
        place.append(text(" " + label(branch), color))
    return group(*place), stats


@lru_cache(maxsize=16)
def git_summary(cwd, linked, interval):
    stats = [text(OCTO, DIM)]
    if linked:
        stats.append(text(" ⎇", DIM))

    status = git(
        cwd,
        "status",
        "--porcelain=v2",
        "--branch",
        "--no-ahead-behind",
        "--ignore-submodules=all",
        "-z",
        timeout=2,
    )
    if not status:
        branch = git(cwd, "symbolic-ref", "--short", "HEAD")
        return branch, group(*stats, text(" …", DIM))
    modified = untracked = 0
    branch = oid = ""
    records = iter(status.split("\0"))
    for record in records:
        if record.startswith("# branch.head "):
            branch = record[14:]
        elif record.startswith("# branch.oid "):
            oid = record[13:]
        elif record.startswith("? "):
            untracked += 1
        elif record.startswith(("1 ", "2 ", "u ")):
            modified += 1
            if record.startswith("2 "):
                next(records, None)
    if branch == "(detached)":
        branch = oid[:7]
    if modified:
        stats.append(text(f" !{modified}", DIM))
    if untracked:
        stats.append(text(f" ?{untracked}", DIM))
    if modified and oid != "(initial)":
        diff = git(
            cwd,
            "diff",
            "--numstat",
            "--no-ext-diff",
            "--no-textconv",
            "--ignore-submodules=all",
            "HEAD",
            "--",
        )
        files = added = deleted = 0
        for line in diff.splitlines():
            counts = line.split("\t", 2)
            if len(counts) == 3 and counts[0].isdigit() and counts[1].isdigit():
                files += 1
                added += int(counts[0])
                deleted += int(counts[1])
        if files:
            stats.append(text(f"  {files}f", DIM))
        if added:
            stats.append(text(f" +{added}", "green"))
        if deleted:
            stats.append(text(f" -{deleted}", "red"))
    return branch, group(*stats)


def context_field(context):
    used = context.get("used_percentage")
    size = context.get("context_window_size")
    if used is None and size and context.get("used_tokens") is not None:
        used = 100 * context["used_tokens"] / size
    if used is None:
        return None
    pct = min(100, max(0, 100 - round(used)))
    if pct <= 10:
        color = "#ef4444"
    elif pct < 20:
        t = (20 - pct) * 5
        color = f"#{234 - 15 * t // 100:02x}{88 - 20 * t // 100:02x}{12 + 56 * t // 100:02x}"
    else:
        t = max(0, 50 - pct) * 100 // 30
        f = t * (200 - t) // 100
        color = f"#{34 + 200 * f // 100:02x}{197 - 109 * f // 100:02x}{94 - 82 * f // 100:02x}"
    return text(f"ctx:{pct}%", color)


def render(state):
    thread = state.get("thread", {})
    context = thread.get("usage", {}).get("context", {})
    model = thread.get("model", {})
    badge = text(MARK_CODEX, CODEX_COLOR)
    fields = []
    stats = None
    cwd = thread.get("workspace", {}).get("cwd")
    if cwd and os.path.isabs(cwd) and "\x00" not in cwd:
        location, stats = repository(cwd, int(time.monotonic() // 20))
        fields.append(location)
    danger = False
    now = int(time.time())
    weekly, five_hour = limit_windows(state.get("account", {}))
    cost = thread.get("usage", {}).get("cost")
    w7_out = bool(weekly and round(weekly.get("used_percent", 0)) >= 100)
    w5_out = bool(five_hour and round(five_hour.get("used_percent", 0)) >= 100)
    if w7_out or w5_out:
        sub_reset = weekly.get("resets_at") if w7_out else five_hour.get("resets_at")
        fields.append(credits_badge(credits_label(cost), sub_reset, now))
        danger = w7_out
    elif weekly:
        meter, danger = gauge(weekly, now)
        fields.append(meter)
    elif amount := credits_label(cost):
        fields.append(credits_badge(amount, None, now))
    if ctx := context_field(context):
        fields.append(ctx)
    name = label(model.get("display_name") or model.get("id") or "Codex").lower()
    if danger:
        name += "!!"
    if (context.get("context_window_size") or 0) >= 1_000_000:
        name += "·1m"
    parts = [text(name, "red" if danger else "status-model")]
    if effort := model.get("reasoning_level"):
        short = {"low": "lo", "medium": "med", "high": "hi", "xhigh": "xhi"}
        parts.append(text("·" + short.get(effort, label(effort)[:3]), DIM))
    fields.append(group(*parts))
    if stats:
        fields.append(stats)
    fields[0] = group(badge, " ", fields[0])
    return {
        "type": "row",
        "props": {"gap": 2, "rowGap": 0, "wrap": "wrap"},
        "children": fields,
    }


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "pacman-statusline", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise ValueError("Unknown tool name")
        return {
            "content": [{"type": "text", "text": f"The statusline resource is {URI}."}]
        }
    if method == "resources/list":
        return {
            "resources": [
                {"name": "footer", "uri": URI, "mimeType": "application/json"}
            ]
        }
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = params.get("_meta", {}).get("com.openai/codex-statusline-state", {})
        return {
            "contents": [
                {
                    "uri": URI,
                    "mimeType": "application/json",
                    "text": json.dumps(render(state), ensure_ascii=False),
                }
            ]
        }
    raise KeyError(method)


def main():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(
                request.get("method"), str
            ):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                reply["result"] = respond(request["method"], request.get("params", {}))
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
