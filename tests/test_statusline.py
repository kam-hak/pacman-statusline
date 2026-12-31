import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pacman_statusline as pacman  # noqa: E402
from pacman_statusline import DAY, State, Window  # noqa: E402

SCRIPT = ROOT / "pacman_statusline.py"
NOW = 1_800_000_000
HALF_WEEK = NOW + 7 * DAY // 2
NOWHERE = ([], [])


def plain(segments):
    return "  ".join("".join(piece[0] for piece in segment) for segment in segments)


def line(read, data, place=NOWHERE):
    return plain(pacman.draw(read(data, NOW), NOW, place))


def run(stdin, *args, script=SCRIPT, **env):
    command = [sys.executable, str(script), *args] if script == SCRIPT else ["bash", str(script)]
    return subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=20, env={**os.environ, **env})


def claude(**changes):
    data = {
        "cwd": "/",
        "rate_limits": {"seven_day": {"used_percentage": 50, "resets_at": HALF_WEEK}},
        "context_window": {"remaining_percentage": 50, "context_window_size": 1_000_000, "total_input_tokens": 200_000},
        "prompt_cache": {"caching_observed": True, "warm": True, "ttl": "1h", "expires_at": NOW + 58 * 60},
        "model": {"id": "claude-opus-5-6", "display_name": "Opus 5.6"},
        "effort": {"level": "high"},
    }
    return {**data, **changes}


class Week(unittest.TestCase):
    def week(self, used, resets_at=HALF_WEEK):
        return plain([pacman.draw_week(Window(used, resets_at), NOW)])

    def test_he_turns_round_when_he_goes_too_fast(self):
        for used, pac, color in [
            (15, pacman.PAC_RIGHT, pacman.PURPLE),
            (38, pacman.PAC_RIGHT, "green"),
            (50, pacman.PAC_RIGHT, "primary"),
            (62, pacman.PAC_LEFT, "yellow"),
            (85, pacman.PAC_LEFT, "red"),
            (120, pacman.PAC_LEFT, "red"),
        ]:
            with self.subTest(used=used):
                self.assertIn((pac, color), pacman.draw_week(Window(used, HALF_WEEK), NOW))

    def test_the_board_always_has_ten_cells_and_one_pac_man(self):
        for used in range(0, 131):
            for left in range(0, 8 * DAY, DAY // 3):
                text = self.week(used, NOW + left)
                board = text.split("│")[1]
                self.assertEqual(len(board), 10, text)
                self.assertEqual(sum(c in (pacman.PAC_LEFT, pacman.PAC_RIGHT) for c in board), 1)

    def test_unused_time_counts_more_at_the_end_and_haste_more_at_the_start(self):
        score = lambda used, left: pacman.pace(Window(used, NOW + int(left * DAY)), NOW)[0]  # noqa: E731
        self.assertLess(score(70, 1), score(1, 5))
        self.assertGreater(score(34, 6), score(94, 1.4))

    def test_without_a_reset_time_only_the_number_is_shown(self):
        self.assertEqual(self.week(12, None), "7d 12%")


class ClaudeCode(unittest.TestCase):
    def test_a_whole_line(self):
        self.assertEqual(
            line(pacman.read_claude, claude()),
            f"{pacman.CLAUDE}  7d 50%│     {pacman.PAC_RIGHT}····│4d↻  ctx 50% left  {pacman.CUP} 58m  opus·1m·hi",
        )

    def test_context_is_shown_as_claude_code_counts_it(self):
        # Since 2.1.336 it counts against the compaction point. Subtracting for compaction again gave 0% here.
        self.assertIn("ctx 50% left", line(pacman.read_claude, claude()))

    def test_no_cup_when_caching_is_off(self):
        text = line(pacman.read_claude, claude(prompt_cache={"caching_observed": False, "warm": False}))
        self.assertNotIn(pacman.CUP, text)

    def test_a_cold_cache_warns_only_when_there_is_a_history_to_pay_for(self):
        cold = {"caching_observed": True, "warm": False}
        empty = {"remaining_percentage": 100, "total_input_tokens": 0}
        self.assertIn(pacman.CUP + "▴", line(pacman.read_claude, claude(prompt_cache=cold)))
        self.assertNotIn("▴", line(pacman.read_claude, claude(prompt_cache=cold, context_window=empty)))
        resumed = claude()
        del resumed["prompt_cache"]
        self.assertIn(pacman.CUP + "▴", line(pacman.read_claude, resumed))

    def test_the_cup_cools(self):
        cup = lambda left, ttl=3600: pacman.draw_cache(State("claude", cache_left=left, cache_ttl=ttl))  # noqa: E731
        self.assertEqual([cup(m * 60)[0][1] for m in (58, 25, 9, 4)], ["#af8700", "#d7af00", "#00afff", "#ffffff"])
        self.assertEqual(cup(90)[1], (" 1m", "red"))
        self.assertEqual(cup(200, 300)[0][1], "#af8700")

    def test_a_used_up_limit_says_when_it_is_back_and_no_price(self):
        limits = {
            "five_hour": {"used_percentage": 100, "resets_at": NOW + 7200},
            "seven_day": {"used_percentage": 45, "resets_at": HALF_WEEK},
        }
        text = line(pacman.read_claude, claude(rate_limits=limits, cost={"total_cost_usd": 2.4}))
        self.assertIn("limit reached back in 2h  ", text)
        self.assertNotIn("$", text)

    def test_the_first_moment_of_a_session(self):
        early = {"cwd": "/", "context_window": {"used_percentage": None, "remaining_percentage": None}}
        self.assertEqual(line(pacman.read_claude, early), pacman.CLAUDE)


class Antigravity(unittest.TestCase):
    def data(self, model="Gemini Neon (High)", **quota):
        return {
            "product": "antigravity",
            "model": {"id": model, "display_name": model, "effort": "high"},
            "context_window": {"context_window_size": 1_048_576, "remaining_percentage": 85.76},
            "quota": {name.replace("_", "-"): value for name, value in quota.items()},
        }

    def test_each_model_has_its_own_limit(self):
        limits = {
            "gemini_weekly": {"remaining_fraction": 0.15, "reset_in_seconds": 302400},
            "3p_weekly": {"remaining_fraction": 1.0},
        }
        text = line(pacman.read_antigravity, self.data(**limits))
        self.assertIn("7d 85%│", text)
        self.assertIn("ctx 86% left  neon!!·1m·hi", text)
        self.assertIn("7d 0%  ", line(pacman.read_antigravity, self.data("Claude Opus 5.5 (High)", **limits)))

    def test_the_limit_that_antigravity_names_wins_over_the_model_name(self):
        data = self.data("Something New", gemini_weekly={"remaining_fraction": 0.9}, **{"3p_weekly": {"remaining_fraction": 0.4}})
        data["model"]["quota_bucket"] = "3p-weekly"
        self.assertIn("7d 60%", line(pacman.read_antigravity, data))

    def test_reset_time_as_a_date(self):
        date = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + 2 * DAY))
        limit = {"remaining_fraction": 0.5, "reset_time": date}
        self.assertIn("│2d↻", line(pacman.read_antigravity, self.data(gemini_weekly=limit)))

    def test_credits_when_the_limit_is_used_up(self):
        text = line(
            pacman.read_antigravity,
            self.data(gemini_5h={"remaining_fraction": 0, "reset_in_seconds": 10800}, ai_credits={"remaining_amount": 42}),
        )
        self.assertIn("limit reached back in 3h 42 credits left", text)

    def test_no_model_yet(self):
        self.assertEqual(line(pacman.read_antigravity, {"product": "antigravity", "model": None}), pacman.ANTIGRAVITY)

    def test_two_part_model_names(self):
        self.assertIn("orch·neon", line(pacman.read_antigravity, self.data("Orchestrator (Neon)")))


class Codex(unittest.TestCase):
    def state(self, used=80, **usage):
        window = {"used_percent": used, "window_minutes": 10080, "resets_at": int(time.time()) + 4 * DAY}
        return {
            "account": {"rate_limits": [{"limit_id": "codex", "primary_limit": None, "secondary_limit": window}]},
            "thread": {
                "model": {"display_name": "GPT-6", "reasoning_level": "high"},
                "usage": {"context": {"used_percentage": 34, "context_window_size": 1_000_000}, **usage},
            },
        }

    def ask(self, *calls):
        messages = [{"jsonrpc": "2.0", "id": i, "method": m, "params": p} for i, (m, p) in enumerate(calls)]
        result = run("".join(json.dumps(m) + "\n" for m in messages), "--codex")
        self.assertEqual(result.stderr, "")
        return [json.loads(reply) for reply in result.stdout.splitlines()]

    def read(self, state):
        return "resources/read", {"uri": pacman.URI, "_meta": {"com.openai/codex-statusline-state": state}}

    def footer(self, reply):
        flat = lambda x: x if isinstance(x, str) else "".join(map(flat, x["children"]))  # noqa: E731
        row = json.loads(reply["result"]["contents"][0]["text"])
        self.assertEqual((row["type"], row["props"]["gap"]), ("row", 2))
        return "  ".join(map(flat, row["children"]))

    def test_a_conversation(self):
        start, tools, first, second, unknown = self.ask(
            ("initialize", {}), ("tools/list", {}), self.read(self.state()), self.read({}), ("nonsense", {})
        )
        self.assertIn("resources", start["result"]["capabilities"])
        entry = tools["result"]["tools"][0]["_meta"]["openai/ui"]["entrypoints"][0]
        self.assertEqual(entry, {"type": "statusline", "resourceUri": pacman.URI})
        self.assertRegex(self.footer(first), "7d 80%│.{10}│4d↻  ctx 66% left  gpt-6!!·1m·hi")
        self.assertEqual(self.footer(second), pacman.CODEX + "  codex")
        self.assertEqual(unknown["error"]["code"], -32601)

    def test_it_survives_rubbish(self):
        replies = run('not json\n[1]\n{"method":"ping"}\n{"id":7,"method":"ping"}\n', "--codex").stdout.splitlines()
        self.assertEqual([json.loads(r).get("error", {}).get("code") for r in replies], [-32700, -32600, None])

    def test_credits_when_the_week_is_used_up(self):
        text = plain(pacman.draw(pacman.read_codex(self.state(102, cost={"total_credits": 22.5}), NOW), None, NOWHERE))
        self.assertIn("limit reached back in 4d 22.5 credits used", text)


class Everywhere(unittest.TestCase):
    def test_all_three_programs_draw_the_same_state_the_same_way(self):
        lines = {
            plain(pacman.draw(State(p, week=Window(62, HALF_WEEK), context_left=42, model="opus"), NOW, NOWHERE)[1:])
            for p in pacman.MARKS
        }
        self.assertEqual(len(lines), 1)

    def test_the_terminal_and_codex_get_the_same_text(self):
        for caption, state, place in pacman.examples():
            segments = pacman.draw(state, 0, place)
            text = re.sub(r"\033\[[0-9;]*m", "", pacman.to_terminal(segments))
            flat = lambda x: x if isinstance(x, str) else "".join(map(flat, x["children"]))  # noqa: E731
            self.assertEqual(text, "  ".join(map(flat, pacman.to_codex(segments)["children"])), caption)

    def test_a_narrow_terminal_loses_the_least_useful_part_first(self):
        place = ([("some-project main", "red")], [("!2 +48 -9", "red")])
        state = State("claude", week=Window(50, HALF_WEEK), context_left=50, model="opus")
        width = lambda columns: len(plain(pacman.draw(State(**{**vars(state), "columns": columns}), NOW, place)))  # noqa: E731
        whole = plain(pacman.draw(state, NOW, place))
        self.assertEqual(width(len(whole)), len(whole))
        self.assertEqual(width(len(whole) - 1), len(whole) - len("  !2 +48 -9"))
        self.assertEqual(width(45), len(whole) - len("  !2 +48 -9") - len("  some-project main"))

    def test_any_input_gives_one_line(self):
        junk = [None, True, -1, 1e999, float("nan"), 10**30, "", "x", "a[$(touch /tmp/no)]", [], [1], {}, {"a": 1}]
        rng = random.Random(1)

        def scramble(value):
            if rng.random() < 0.25:
                return rng.choice(junk)
            return {k: scramble(v) for k, v in value.items()} if isinstance(value, dict) else value

        agy = Antigravity().data(gemini_weekly={"remaining_fraction": 0.5, "reset_in_seconds": 9}, x={"remaining_amount": 3})
        for read, good in ((pacman.read_claude, claude()), (pacman.read_antigravity, agy), (pacman.read_codex, Codex().state())):
            for _ in range(3000):
                data = scramble(good)
                with self.subTest(data=data):
                    segments = pacman.draw(read(data if isinstance(data, dict) else {}, NOW), NOW, NOWHERE)
                    self.assertNotIn("\n", pacman.to_terminal(segments))
                    json.dumps(pacman.to_codex(segments))
        for text in ("", "null", "[]", "3", "{", '{"product": []}', '{"cwd": "relative"}'):
            result = run(text)
            self.assertEqual((result.returncode, result.stdout.count("\n"), result.stderr), (0, 1, ""), text)

    def test_the_old_script_name_still_works_through_a_link(self):
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "statusline.sh"
            link.symlink_to(ROOT / "statusline-command.sh")
            self.assertEqual(run('{"cwd": "/"}', script=link).stdout, run('{"cwd": "/"}').stdout)

    def test_every_caption_is_printed(self):
        text = run("", "--explain").stdout
        for caption, _, _ in pacman.examples():
            self.assertIn(caption, text)


class Folder(unittest.TestCase):
    def setUp(self):
        pacman.draw_place.cache_clear()

    def git(self, folder, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        command = ["git", "-c", "core.hooksPath=/dev/null", *identity, *args]
        subprocess.run(command, cwd=folder, check=True, capture_output=True)

    def test_a_repository(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "demo"
            deep = root / "some" / "folder" / "here"
            deep.mkdir(parents=True)
            self.git(root, "init", "-b", "main")
            (root / "old name").write_text("one\n")
            self.git(root, "add", ".")
            self.git(root, "commit", "-m", "x")
            self.git(root, "mv", "old name", "new\nname")
            (root / "new\nname").write_text("one\ntwo\n")
            (root / "extra").touch()
            place, changes = pacman.draw_place(str(deep), 0)
            self.assertEqual(plain([place]), "demo/s/f/here main")
            self.assertEqual(plain([changes]), "!1 ?1 +1")
            self.git(root, "worktree", "add", "-b", "other", "../linked")
            self.assertEqual(plain([pacman.draw_place(str(root.parent / "linked"), 0)[0]]), "linked other ⎇")

    def test_home_is_shortened_and_its_neighbours_are_not(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, HOME=home):
            for path, shown in ((home, "~"), (home + "/a", "~/a"), (home + "2/a", home + "2/a")):
                self.assertEqual(plain([pacman.draw_place(path, 0)[0]]), shown)

    def test_a_folder_name_cannot_change_the_terminal(self):
        self.assertEqual(plain([pacman.draw_place("/tmp/\033[31mred\n", 0)[0]]), "/tmp/�[31mred�")

    def test_a_repository_keeps_its_color(self):
        for name in ("", "a", "pacman-statusline", "über", "x" * 300):
            expected = subprocess.run(["cksum"], input=name.encode(), capture_output=True, check=True).stdout.split()[0]
            self.assertEqual(pacman.cksum(name), int(expected))


if __name__ == "__main__":
    unittest.main()
