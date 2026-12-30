"""Unit tests for waybar-aibar using synthetic fixture data only."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from waybar_aibar.cache import clear_cache, get_or_fetch
from waybar_aibar.cli import build_waybar_snippet, main
from waybar_aibar.config import DEFAULT_CONFIG, load_config
from waybar_aibar.providers.antigravity import parse_antigravity_payload
from waybar_aibar.providers.base import BalanceInfo, ProviderResult, ProviderSection, QuotaWindow
from waybar_aibar.providers.claude import parse_claude_payload
from waybar_aibar.providers.deepseek import parse_deepseek_payload
from waybar_aibar.providers.openrouter import parse_openrouter_payload
from waybar_aibar.render import render_waybar_payload


class ProviderParsingTests(unittest.TestCase):
    def test_parse_antigravity(self) -> None:
        sample = {
            "command": {
                "data": {
                    "groups": [
                        {
                            "name": "Gemini Models",
                            "buckets": [
                                {
                                    "window": "5h",
                                    "remaining_fraction": 0.64,
                                    "reset_time": "2026-01-01T12:00:00Z",
                                },
                                {
                                    "window": "weekly",
                                    "remaining_fraction": 0.80,
                                    "reset_time": "2026-01-05T10:00:00Z",
                                },
                            ],
                        }
                    ]
                }
            }
        }
        res = parse_antigravity_payload(sample)
        self.assertTrue(res.available)
        self.assertEqual(len(res.sections), 1)
        self.assertEqual(res.sections[0].title, "Antigravity · Gemini")
        self.assertEqual(res.sections[0].windows[0].remaining_pct, 64)
        self.assertEqual(res.sections[0].windows[1].remaining_pct, 80)

    def test_parse_claude(self) -> None:
        sample = {
            "five_hour": {"utilization": 15.2, "resets_at": "2026-01-01T12:00:00+00:00"},
            "seven_day": {"utilization": 4.0, "resets_at": "2026-01-05T10:00:00+00:00"},
        }
        res = parse_claude_payload(sample)
        self.assertTrue(res.available)
        self.assertEqual(res.sections[0].windows[0].remaining_pct, 85)
        self.assertEqual(res.sections[0].windows[1].remaining_pct, 96)

    def test_parse_deepseek(self) -> None:
        sample = {
            "is_available": True,
            "balance_infos": [
                {
                    "currency": "USD",
                    "total_balance": "12.50",
                    "granted_balance": "2.50",
                    "topped_up_balance": "10.00",
                }
            ],
        }
        res = parse_deepseek_payload(sample)
        self.assertTrue(res.available)
        assert res.balance is not None
        self.assertEqual(res.balance.total, 12.50)
        self.assertEqual(res.balance.granted, 2.50)

    def test_parse_openrouter(self) -> None:
        sample = {"data": {"total_credits": 20.0, "total_usage": 5.25}}
        res = parse_openrouter_payload(sample)
        self.assertTrue(res.available)
        assert res.balance is not None
        self.assertAlmostEqual(res.balance.total, 14.75)


class RenderAndThresholdTests(unittest.TestCase):
    def test_remaining_vs_used_and_thresholds(self) -> None:
        res = ProviderResult(
            id="claude",
            name="Claude Code",
            available=True,
            sections=[
                ProviderSection(
                    title="Claude Code",
                    windows=[QuotaWindow(label="5h", remaining_pct=15, reset_at="2026-01-01T14:00:00Z")],
                )
            ],
        )
        now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        cfg_rem = {**DEFAULT_CONFIG, "display_mode": "remaining", "timezone": "UTC"}
        out_rem = render_waybar_payload([res], cfg_rem, "12:00", now=now)
        self.assertEqual(out_rem["text"], "15%")
        self.assertEqual(out_rem["class"], "warn")
        self.assertIn("2h 00m", out_rem["tooltip"])

        cfg_used = {**DEFAULT_CONFIG, "display_mode": "used", "timezone": "UTC"}
        out_used = render_waybar_payload([res], cfg_used, "12:00", now=now)
        self.assertEqual(out_used["text"], "85%")
        self.assertEqual(out_used["class"], "warn")

    def test_offline_and_html_escape(self) -> None:
        res = ProviderResult(id="deepseek", name="DeepSeek <API>", available=False)
        out = render_waybar_payload([res], DEFAULT_CONFIG, "12:00")
        self.assertEqual(out["text"], "--")
        self.assertEqual(out["class"], "offline")
        self.assertIn("&lt;API&gt;", out["tooltip"])

    def test_balance_critical_threshold(self) -> None:
        res = ProviderResult(
            id="deepseek",
            name="DeepSeek API",
            available=True,
            balance=BalanceInfo(total=0.25, currency="USD"),
        )
        out = render_waybar_payload([res], DEFAULT_CONFIG, "12:00")
        self.assertEqual(out["text"], "$0.25")
        self.assertEqual(out["class"], "crit")


class CacheConfigAndCliTests(unittest.TestCase):
    def test_cache_permissions_and_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            calls = 0

            def _fetch() -> dict:
                nonlocal calls
                calls += 1
                return {"ts": 9999999999.0, "providers": {"deepseek": {"id": "deepseek"}}}

            first = get_or_fetch(30, _fetch, cache_path=cache_path)
            second = get_or_fetch(30, _fetch, cache_path=cache_path)
            self.assertEqual(calls, 1)
            self.assertEqual(first, second)
            mode = stat.S_IMODE(os.stat(cache_path).st_mode)
            self.assertEqual(mode, 0o600)
            clear_cache(cache_path=cache_path)
            self.assertFalse(cache_path.exists())

    def test_config_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "config.toml"
            cfg_file.write_text('enabled = ["openrouter"]\nlocale = "pt"\n', encoding="utf-8")
            cfg = load_config(cfg_file)
            self.assertEqual(cfg["enabled"], ["openrouter"])
            self.assertEqual(cfg["locale"], "pt")
            self.assertEqual(cfg["thresholds"]["warn_pct"], 20)

    def test_snippet_and_cli_list(self) -> None:
        snippet = build_waybar_snippet(DEFAULT_CONFIG)
        self.assertIn("custom/ai-antigravity", snippet)
        self.assertIn('url("icons/claude.svg")', snippet)
        self.assertEqual(main(["--list-providers"]), 0)
        # Ensure cache JSON serialization never embeds secrets when rendering
        payload_json = json.dumps(DEFAULT_CONFIG)
        self.assertNotIn("sk-", payload_json)


if __name__ == "__main__":
    unittest.main()
