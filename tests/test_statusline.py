import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

REPO = Path(__file__).resolve().parent.parent
SL = REPO / "statusline-command.sh"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

PAC_R = "\U000f0baf"
PAC_L = "\U000f1b00"
MARK_CLAUDE = "\U000f1b01"
MARK_CODEX = "\U000f1b02"
MARK_AGY = "\U000f1b03"


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text).rstrip("\n")


def run_sl(payload: dict, env_extra: dict | None = None) -> tuple[str, str]:
    env = {**os.environ, **(env_extra or {})}
    res = subprocess.run(
        ["bash", str(SL)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        env=env,
        timeout=5,
    )
    return res.stdout.rstrip("\n"), strip_ansi(res.stdout)


class StatuslineTests(unittest.TestCase):
    def test_claude_badge_and_overspend_uses_collision_free_pac_left(self):
        now = int(time.time())
        raw, plain = run_sl(
            {
                "workspace": {"current_dir": os.environ["HOME"]},
                "rate_limits": {
                    "seven_day": {"used_percentage": 85, "resets_at": now + 302400}
                },
                "context_window": {
                    "remaining_percentage": 60,
                    "context_window_size": 1_000_000,
                },
                "model": {"id": "claude-opus-5-5", "display_name": "Opus"},
                "effort": {"level": "high"},
            }
        )
        self.assertIn(f"\x1b[38;2;240;133;92m{MARK_CLAUDE}\x1b[0m", raw)
        self.assertTrue(plain.startswith(f"{MARK_CLAUDE}  ~  7d│"))
        self.assertIn(PAC_L, plain)
        self.assertIn("ctx:20%", plain)
        self.assertIn("opus!!·1m·hi", plain)

    def test_home_prefix_does_not_mangle_sibling_directory(self):
        sibling = os.environ["HOME"] + "2/project"
        _, plain = run_sl({"workspace": {"current_dir": sibling}})
        self.assertTrue(plain.startswith(f"{MARK_CLAUDE}  {sibling}"))

    def test_antigravity_gemini_weekly_raw_ctx_no_cache_and_effort(self):
        now = int(time.time())
        raw, plain = run_sl(
            {
                "product": "antigravity",
                "workspace": {"current_dir": os.environ["HOME"]},
                "model": {
                    "id": "Gemini Neon (High)",
                    "display_name": "Gemini Neon (High)",
                    "effort": "high",
                },
                "context_window": {
                    "total_input_tokens": 88000,
                    "context_window_size": 1_048_576,
                    "remaining_percentage": 85.76,
                },
                "quota": {
                    "gemini-weekly": {
                        "remaining_fraction": 0.15,
                        "reset_in_seconds": 302400,
                    },
                    "3p-weekly": {"remaining_fraction": 1.0},
                },
            }
        )
        self.assertIn(f"\x1b[38;2;66;133;244m{MARK_AGY}\x1b[0m", raw)
        self.assertTrue(plain.startswith(f"{MARK_AGY}  ~  7d│"))
        self.assertIn(PAC_L, plain)
        self.assertIn("4d↻", plain)
        self.assertIn("ctx:86%", plain)
        self.assertIn("neon!!·1m·hi", plain)
        self.assertNotIn("\U000f0176", plain)
        self.assertNotIn("▴", plain)

    def test_antigravity_3p_model_uses_3p_weekly_without_reset_time(self):
        _, plain = run_sl(
            {
                "product": "antigravity",
                "workspace": {"current_dir": os.environ["HOME"]},
                "model": {
                    "id": "Claude Opus 5.5 (Medium)",
                    "display_name": "Claude Opus 5.5 (Medium)",
                    "effort": "medium",
                },
                "context_window": {
                    "context_window_size": 1_000_000,
                    "remaining_percentage": 72,
                },
                "quota": {
                    "gemini-weekly": {
                        "remaining_fraction": 0.5,
                        "reset_in_seconds": 302400,
                    },
                    "3p-weekly": {"remaining_fraction": 1.0},
                },
            }
        )
        self.assertIn("7d│0%", plain)
        self.assertIn("ctx:72%", plain)
        self.assertIn("opus·1m·med", plain)

    def test_antigravity_orchestrator_and_iso_reset_time(self):
        future = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 172800))
        _, plain = run_sl(
            {
                "product": "antigravity",
                "workspace": {"current_dir": os.environ["HOME"]},
                "model": {
                    "id": "Orchestrator (Neon)",
                    "display_name": "Orchestrator (Neon)",
                },
                "quota": {
                    "gemini-weekly": {
                        "remaining_fraction": 0.75,
                        "reset_time": future,
                    }
                },
            }
        )
        self.assertIn(PAC_R, plain)
        self.assertIn("2d↻", plain)
        self.assertIn("orch·neon", plain)

    def test_claude_off_sub_shows_cost_and_sub_return_timer(self):
        now = int(time.time())
        _, plain = run_sl(
            {
                "workspace": {"current_dir": os.environ["HOME"]},
                "rate_limits": {
                    "five_hour": {"used_percentage": 100, "resets_at": now + 7200},
                    "seven_day": {"used_percentage": 45, "resets_at": now + 302400},
                },
                "cost": {"total_cost_usd": 2.4},
                "model": {"id": "claude-opus-5-5", "display_name": "Opus"},
            }
        )
        self.assertNotIn("7d│", plain)
        self.assertIn("\uf0e7 $2.40 · sub 2h↻", plain)

    def test_antigravity_off_sub_shows_remaining_credits_and_sub_return(self):
        _, plain = run_sl(
            {
                "product": "antigravity",
                "workspace": {"current_dir": os.environ["HOME"]},
                "model": {
                    "id": "Gemini Neon (High)",
                    "display_name": "Gemini Neon (High)",
                    "effort": "high",
                },
                "quota": {
                    "gemini-5h": {"remaining_fraction": 0, "reset_in_seconds": 10800},
                    "gemini-weekly": {
                        "remaining_fraction": 0.6,
                        "reset_in_seconds": 259200,
                    },
                    "ai-credits": {"remaining_amount": 42},
                },
            }
        )
        self.assertNotIn("7d│", plain)
        self.assertIn("\uf0e7 42cr · sub 3h↻", plain)

    def test_antigravity_weekly_exhausted_falls_back_to_cost_usd(self):
        _, plain = run_sl(
            {
                "product": "antigravity",
                "workspace": {"current_dir": os.environ["HOME"]},
                "model": {"id": "Gemini Neon (High)", "display_name": "Gemini Neon (High)"},
                "quota": {
                    "gemini-5h": {"remaining_fraction": 0, "reset_in_seconds": 3600},
                    "gemini-weekly": {
                        "remaining_fraction": 0,
                        "reset_in_seconds": 172800,
                    },
                },
                "cost": {"total_usd": 0.85},
            }
        )
        self.assertNotIn("7d│", plain)
        self.assertIn("\uf0e7 $0.85 · sub 2d↻", plain)

    def test_symbol_font_builder_separates_monochrome_and_color(self):
        builder = REPO / "scripts" / "build-symbols-font.py"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            subprocess.run(
                ["uv", "run", "--quiet", "--with", "fonttools", "python3", str(builder), "-o", str(out_dir)],
                check=True,
                capture_output=True,
                timeout=20,
            )
            mono = TTFont(out_dir / "PacmanStatuslineSymbols.ttf")
            color = TTFont(out_dir / "PacmanStatuslineColor.ttf")

            self.assertNotIn("COLR", mono)
            self.assertEqual(set(mono.getBestCmap().keys()), {0xF1B00, 0xF1B01, 0xF1B02})

            self.assertIn("COLR", color)
            self.assertIn("CPAL", color)
            self.assertEqual(set(color.getBestCmap().keys()), {0xF1B03})
            self.assertGreater(len(color["CPAL"].palettes[0]), 20)


if __name__ == "__main__":
    unittest.main()
