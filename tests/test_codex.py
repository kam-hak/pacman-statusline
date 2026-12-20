import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import codex_statusline as sl


def flatten(tree):
    if isinstance(tree, str):
        return tree
    gap = " " * tree["props"].get("gap", 0)
    return gap.join(map(flatten, tree["children"]))


class Footer(unittest.TestCase):
    def test_weekly_pacing(self):
        for used, direction, color in [
            (15, sl.PAC, sl.PURPLE),
            (38, sl.PAC, "green"),
            (50, sl.PAC, "primary"),
            (62, sl.PAC_LEFT, "yellow"),
            (85, sl.PAC_LEFT, "red"),
            (120, sl.PAC_LEFT, "red"),
        ]:
            with self.subTest(used=used):
                meter, alert = sl.gauge(
                    {"used_percent": used, "resets_at": sl.WEEK // 2}, 0
                )
                self.assertEqual(alert, color == "red")
                self.assertIn(sl.text(direction, color), meter["children"])
                self.assertEqual(len(flatten(meter)[3:-3]), 10)
                self.assertTrue(flatten(meter).endswith("4d↻"))
        self.assertEqual(flatten(meter), "7d│         " + sl.PAC_LEFT + "4d↻")

    def test_optional_fields(self):
        self.assertEqual(flatten(sl.render({})), f"{sl.MARK_CODEX}  codex")
        self.assertEqual(flatten(sl.gauge({"used_percent": 12}, 0)[0]), "7d│12%")
        self.assertIsNone(
            sl.weekly_limit(
                {
                    "rate_limits": [
                        {"primary_limit": {"used_percent": 2, "window_minutes": 300}}
                    ]
                }
            )
        )
        for used in (0, 15, 75, 89, 90, 100, 120):
            field = sl.context_field({"used_tokens": used, "context_window_size": 100})
            self.assertEqual(flatten(field), f"ctx:{max(0, 100 - used)}%")

    def test_git(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "demo"
            cwd = root / "some" / "folder" / "here"
            cwd.mkdir(parents=True)

            def git(*args):
                subprocess.run(
                    [
                        "/usr/bin/git",
                        "-c",
                        "core.hooksPath=/dev/null",
                        "-c",
                        "commit.gpgsign=false",
                        "-c",
                        "user.name=Test",
                        "-c",
                        "user.email=test@example.invalid",
                        *args,
                    ],
                    cwd=root,
                    check=True,
                    capture_output=True,
                )

            git("init", "-b", "main")
            (root / "tracked").write_text("one\n")
            git("add", "tracked")
            git("commit", "-m", "test")
            (root / "tracked").write_text("two\nthree\n")
            (root / "new").touch()
            location, stats = sl.repository(str(cwd), 1)
            self.assertEqual(flatten(location), "demo/s/f/here main")
            self.assertEqual(flatten(stats), sl.OCTO + " !1 ?1  1f +2 -1")
            git("worktree", "add", "-b", "other", "../linked")
            location, stats = sl.repository(str(root.parent / "linked"), 2)
            self.assertEqual(flatten(location), "linked other")
            self.assertEqual(flatten(stats), sl.OCTO + " ⎇")

    def test_stdio_switch_threads(self):
        def read(state):
            return (
                "resources/read",
                {"uri": sl.URI, "_meta": {"com.openai/codex-statusline-state": state}},
            )

        limit = {
            "used_percent": 80,
            "window_minutes": 10080,
            "resets_at": int(time.time()) + 4 * 86400,
        }
        thread = {
            "id": "one",
            "workspace": {"cwd": os.getcwd()},
            "model": {"display_name": "GPT-6", "reasoning_level": "high"},
            "usage": {
                "context": {"used_percentage": 34, "context_window_size": 1000000}
            },
        }
        calls = [
            ("initialize", {}),
            ("tools/list", {}),
            read(
                {
                    "account": {"rate_limits": [{"secondary_limit": limit}]},
                    "thread": thread,
                }
            ),
            read({"thread": {"id": "two", "model": {"display_name": "Mini"}}}),
        ]
        messages = "".join(
            json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
            + "\n"
            for i, (method, params) in enumerate(calls)
        )
        result = subprocess.run(
            [sys.executable, "-I", "-u", sl.__file__],
            input=messages,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        init, tools, first, second = [
            json.loads(line)["result"] for line in result.stdout.splitlines()
        ]
        self.assertIn("resources", init["capabilities"])
        (tool,) = tools["tools"]
        self.assertEqual(
            tool["_meta"]["openai/ui"]["entrypoints"],
            [{"type": "statusline", "resourceUri": sl.URI}],
        )

        def footer(response):
            (resource,) = response["contents"]
            self.assertEqual(resource["mimeType"], "application/json")
            self.assertEqual(resource["uri"], sl.URI)
            return flatten(json.loads(resource["text"]))

        first_footer = footer(first)
        self.assertTrue(first_footer.startswith(f"{sl.MARK_CODEX}  "))
        self.assertIn("4d↻  ctx:66%  gpt-6!!·1m·hi", first_footer)
        self.assertEqual(footer(second), f"{sl.MARK_CODEX}  mini")

    def test_credits_mode_replaces_sub_gauge_and_tracks_sub_return(self):
        now = int(time.time())
        # 5h exhausted while 7d has headroom -> credits + 5h sub-return countdown
        out_5h = flatten(
            sl.render(
                {
                    "account": {
                        "rate_limits": [
                            {
                                "limit_id": "codex",
                                "primary_limit": {
                                    "used_percent": 100,
                                    "window_minutes": 300,
                                    "resets_at": now + 3 * 3600,
                                },
                                "secondary_limit": {
                                    "used_percent": 40,
                                    "window_minutes": 10080,
                                    "resets_at": now + 3 * 86400,
                                },
                            }
                        ]
                    },
                    "thread": {
                        "model": {"display_name": "GPT-6"},
                        "usage": {"context": {}, "cost": {"total_credits": 14}},
                    },
                }
            )
        )
        self.assertNotIn("7d│", out_5h)
        self.assertIn(f"{sl.BOLT} 14cr · sub 3h↻", out_5h)
        self.assertNotIn("gpt-6!!", out_5h)

        # Weekly exhausted -> weekly return timer wins + danger alert stays on model
        out_7d = flatten(
            sl.render(
                {
                    "account": {
                        "rate_limits": [
                            {
                                "limit_id": "codex",
                                "primary_limit": {
                                    "used_percent": 100,
                                    "window_minutes": 300,
                                    "resets_at": now + 2 * 3600,
                                },
                                "secondary_limit": {
                                    "used_percent": 102,
                                    "window_minutes": 10080,
                                    "resets_at": now + 2 * 86400,
                                },
                            }
                        ]
                    },
                    "thread": {
                        "model": {"display_name": "GPT-6"},
                        "usage": {"context": {}, "cost": {"total_credits": 22.5}},
                    },
                }
            )
        )
        self.assertNotIn("7d│", out_7d)
        self.assertIn(f"{sl.BOLT} 22.5cr · sub 2d↻", out_7d)
        self.assertIn("gpt-6!!", out_7d)

        # Pure credits / no subscription windows
        out_pure = flatten(
            sl.render(
                {
                    "thread": {
                        "model": {"display_name": "GPT-6"},
                        "usage": {"context": {}, "cost": {"total_credits": 8}},
                    }
                }
            )
        )
        self.assertIn(f"{sl.BOLT} 8cr", out_pure)
        self.assertNotIn("sub ", out_pure)


if __name__ == "__main__":
    unittest.main()
