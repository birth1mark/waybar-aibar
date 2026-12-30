"""Unit tests for waybar-aibar using synthetic fixture data only."""

from __future__ import annotations

import io
import json
import os
import stat
import tempfile
import time
import tomllib
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from waybar_aibar.assets import init_user_setup, iter_icon_files
from waybar_aibar.cache import clear_cache, get_or_fetch
from waybar_aibar.cli import build_waybar_snippet, main
from waybar_aibar.config import DEFAULT_CONFIG, load_config
from waybar_aibar.notify import process_notifications
from waybar_aibar.providers import PROVIDERS, get_dashboard_url
from waybar_aibar.providers.antigravity import parse_antigravity_payload
from waybar_aibar.providers.base import BalanceInfo, ProviderResult, ProviderSection, QuotaWindow
from waybar_aibar.providers import claude as claude_provider
from waybar_aibar.providers.claude import parse_claude_payload
from waybar_aibar.providers.codex import parse_codex_payload
from waybar_aibar.providers.copilot import parse_copilot_payload
from waybar_aibar.providers.deepseek import parse_deepseek_payload
from waybar_aibar.providers.moonshot import parse_moonshot_payload
from waybar_aibar.providers.ollama import parse_ollama_payload
from waybar_aibar.providers.openai_costs import parse_openai_costs_payload
from waybar_aibar.providers.openrouter import parse_openrouter_payload
from waybar_aibar.providers.siliconflow import parse_siliconflow_payload
from waybar_aibar.render import (
    render_json_export,
    render_plain,
    render_polybar,
    render_waybar_payload,
)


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
                                    "window": "weekly",
                                    "remaining_fraction": 0.80,
                                    "reset_time": "2026-01-05T10:00:00Z",
                                },
                                {
                                    "window": "5h",
                                    "remaining_fraction": 0.64,
                                    "reset_time": "2026-01-01T12:00:00Z",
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
        self.assertEqual(res.sections[0].windows[0].label, "5h")
        self.assertEqual(res.sections[0].windows[0].remaining_pct, 64)
        self.assertEqual(res.sections[0].windows[1].label, "weekly")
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

    def test_claude_expired_token_and_auto_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            creds = Path(tmp) / "creds.json"
            past_ms = (time.time() - 60.0) * 1000.0
            future_ms = (time.time() + 3600.0) * 1000.0
            creds.write_text(
                json.dumps({"claudeAiOauth": {"accessToken": "tok-old", "expiresAt": past_ms}}),
                encoding="utf-8",
            )

            with mock.patch("waybar_aibar.providers.claude._request_usage") as req_mock:
                res_exp = claude_provider.fetch({"credentials_path": str(creds), "auto_refresh_cli": False})
                req_mock.assert_not_called()
            self.assertFalse(res_exp.available)
            self.assertEqual(res_exp.status_note, "token_expired")

            roundtrip = ProviderResult.from_dict(res_exp.to_dict())
            self.assertEqual(roundtrip.status_note, "token_expired")

            def _fake_refresh(binary: str, timeout: int) -> bool:
                creds.write_text(
                    json.dumps({"claudeAiOauth": {"accessToken": "tok-new", "expiresAt": future_ms}}),
                    encoding="utf-8",
                )
                return True

            sample = {"five_hour": {"utilization": 10.0, "resets_at": "2026-01-01T12:00:00+00:00"}}
            with (
                mock.patch("waybar_aibar.providers.claude._refresh_via_cli", side_effect=_fake_refresh) as cli_mock,
                mock.patch("waybar_aibar.providers.claude._request_usage", return_value=sample) as req_mock,
            ):
                res_ok = claude_provider.fetch({"credentials_path": str(creds), "auto_refresh_cli": True})
            cli_mock.assert_called_once()
            req_mock.assert_called_once_with("tok-new", 10)
            self.assertTrue(res_ok.available)
            self.assertEqual(res_ok.sections[0].windows[0].remaining_pct, 90)

    def test_claude_http_401_and_429(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            creds = Path(tmp) / "creds.json"
            future_ms = (time.time() + 3600.0) * 1000.0
            creds.write_text(
                json.dumps({"claudeAiOauth": {"accessToken": "tok-ok", "expiresAt": future_ms}}),
                encoding="utf-8",
            )
            err_401 = urllib.error.HTTPError("https://example.test", 401, "Unauthorized", {}, None)
            with mock.patch("waybar_aibar.providers.claude._request_usage", side_effect=err_401):
                res_401 = claude_provider.fetch({"credentials_path": str(creds), "auto_refresh_cli": False})
            self.assertFalse(res_401.available)
            self.assertEqual(res_401.status_note, "token_expired")

            err_429 = urllib.error.HTTPError("https://example.test", 429, "Too Many Requests", {}, None)
            with mock.patch("waybar_aibar.providers.claude._request_usage", side_effect=err_429):
                res_429 = claude_provider.fetch({"credentials_path": str(creds)})
            self.assertFalse(res_429.available)
            self.assertEqual(res_429.status_note, "rate_limited")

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

    def test_parse_codex(self) -> None:
        sample = {
            "rate_limit": {
                "primary_window": {"used_percent": 25.0, "limit_window_seconds": 18000, "reset_at": 1767268800},
                "secondary_window": {"used_percent": 10.0, "limit_window_seconds": 604800, "reset_at": 1767600000},
            }
        }
        res = parse_codex_payload(sample)
        self.assertTrue(res.available)
        self.assertEqual(res.sections[0].windows[0].label, "5h")
        self.assertEqual(res.sections[0].windows[0].remaining_pct, 75)
        self.assertEqual(res.sections[0].windows[1].label, "weekly")
        self.assertEqual(res.sections[0].windows[1].remaining_pct, 90)

    def test_parse_copilot(self) -> None:
        sample = {
            "quota_snapshots": {
                "premium_interactions": {"percent_remaining": 81.66, "reset_date": "2027-02-01T00:00:00Z", "unlimited": False},
                "chat": {"unlimited": True},
            }
        }
        res = parse_copilot_payload(sample)
        self.assertTrue(res.available)
        self.assertEqual(res.sections[0].windows[0].label, "premium")
        self.assertEqual(res.sections[0].windows[0].remaining_pct, 82)

    def test_parse_moonshot(self) -> None:
        sample = {"available_balance": 14.5, "cash_balance": 10.0, "voucher_balance": 4.5}
        res = parse_moonshot_payload(sample)
        self.assertTrue(res.available)
        assert res.balance is not None
        self.assertEqual(res.balance.total, 14.5)
        self.assertEqual(res.balance.granted, 4.5)

    def test_parse_siliconflow(self) -> None:
        sample = {"code": 20000, "data": {"balance": "0.88", "chargeBalance": "88.00", "totalBalance": "88.88"}}
        res = parse_siliconflow_payload(sample)
        self.assertTrue(res.available)
        assert res.balance is not None
        self.assertAlmostEqual(res.balance.total, 88.88)

    def test_parse_ollama_active_and_idle(self) -> None:
        idle = parse_ollama_payload({"models": []})
        self.assertTrue(idle.available)
        self.assertEqual(idle.short_override, "idle")

        active = parse_ollama_payload(
            {"models": [{"name": "qwen2.5:7b", "size": 5000000000, "size_vram": 5000000000}]}
        )
        self.assertTrue(active.available)
        self.assertEqual(active.short_override, "4.7G")
        self.assertEqual(active.detail_rows[0][0], "qwen2.5:7b")

    def test_parse_openai_costs_with_budget(self) -> None:
        sample = {
            "data": [
                {"results": [{"amount": {"value": 12.5, "currency": "usd"}}]},
                {"results": [{"amount": {"value": 2.5, "currency": "usd"}}]},
            ]
        }
        res = parse_openai_costs_payload(sample, monthly_budget_usd=60.0)
        self.assertTrue(res.available)
        self.assertEqual(res.short_override, "$15.00")
        self.assertEqual(res.sections[0].windows[0].remaining_pct, 75)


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

    def test_unified_rich_tooltip_pango_xml_and_plain_mode(self) -> None:
        r_claude = ProviderResult(
            id="claude",
            name="Claude Code",
            available=True,
            sections=[ProviderSection(title="Claude Code", windows=[QuotaWindow(label="5h", remaining_pct=92)])],
        )
        r_ds = ProviderResult(
            id="deepseek",
            name="DeepSeek API",
            available=True,
            balance=BalanceInfo(total=7.50, currency="USD"),
        )
        out_rich = render_waybar_payload(
            [r_claude],
            {**DEFAULT_CONFIG, "rich_tooltip": True},
            "12:00",
            tooltip_results=[r_claude, r_ds],
            highlight_id="claude",
        )
        self.assertEqual(out_rich["text"], "92%")
        self.assertIn("▸ Claude Code", out_rich["tooltip"])
        self.assertIn("DeepSeek API", out_rich["tooltip"])
        self.assertIn("#86a789", out_rich["tooltip"])
        ET.fromstring(f"<root>{out_rich['tooltip']}</root>")

        out_plain = render_waybar_payload(
            [r_claude],
            {**DEFAULT_CONFIG, "rich_tooltip": False},
            "12:00",
            tooltip_results=[r_claude, r_ds],
            highlight_id="deepseek",
        )
        self.assertNotIn("<span", out_plain["tooltip"])
        self.assertIn("▸ DeepSeek API", out_plain["tooltip"])
        ET.fromstring(f"<root>{out_plain['tooltip']}</root>")

    def test_offline_and_html_escape(self) -> None:
        res = ProviderResult(id="deepseek", name="DeepSeek <API>", available=False)
        out = render_waybar_payload([res], DEFAULT_CONFIG, "12:00")
        self.assertEqual(out["text"], "--")
        self.assertEqual(out["class"], "offline")
        self.assertIn("&lt;API&gt;", out["tooltip"])

    def test_status_note_localization_and_pango_xml(self) -> None:
        res = ProviderResult(id="claude", name="Claude Code", available=False, status_note="token_expired")
        out_en = render_waybar_payload([res], {**DEFAULT_CONFIG, "locale": "en"}, "12:00")
        self.assertIn("token expired (run claude)", out_en["tooltip"])
        ET.fromstring(f"<root>{out_en['tooltip']}</root>")

        out_pt = render_waybar_payload([res], {**DEFAULT_CONFIG, "locale": "pt"}, "12:00")
        self.assertIn("token expirado (executa claude)", out_pt["tooltip"])
        ET.fromstring(f"<root>{out_pt['tooltip']}</root>")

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
        self.assertIn("waybar-aibar --open claude", snippet)
        self.assertIn("#ai-quota {", snippet)
        self.assertIn("background: transparent;", snippet)
        self.assertIn('url("icons/claude.svg")', snippet)
        self.assertEqual(main(["--list-providers"]), 0)
        # Ensure cache JSON serialization never embeds secrets when rendering
        payload_json = json.dumps(DEFAULT_CONFIG)
        self.assertNotIn("sk-", payload_json)

    def test_open_dashboard_and_custom_url(self) -> None:
        self.assertEqual(
            get_dashboard_url("claude", {"dashboard_url": "https://example.test/usage"}),
            "https://example.test/usage",
        )
        with mock.patch("waybar_aibar.cli.subprocess.Popen") as popen_mock:
            rc = main(["--open", "deepseek"])
            self.assertEqual(rc, 0)
            popen_mock.assert_called_once()
            args, _ = popen_mock.call_args
            self.assertEqual(args[0], ["xdg-open", "https://platform.deepseek.com/usage"])
        self.assertEqual(main(["--open", "nonexistent"]), 1)

    def test_bar_metric_and_export_formats(self) -> None:
        res = ProviderResult(
            id="antigravity",
            name="Antigravity",
            available=True,
            sections=[
                ProviderSection(
                    title="Antigravity · Gemini",
                    windows=[QuotaWindow(label="5h", remaining_pct=30), QuotaWindow(label="weekly", remaining_pct=70)],
                )
            ],
        )
        self.assertEqual(render_plain([res], {**DEFAULT_CONFIG, "bar_metric": "lowest"}, include_names=False), "30%")
        self.assertEqual(render_plain([res], {**DEFAULT_CONFIG, "bar_metric": "weekly"}, include_names=False), "70%")
        poly = render_polybar([res], {**DEFAULT_CONFIG, "bar_metric": "lowest", "thresholds": {"warn_pct": 40, "crit_pct": 10}})
        self.assertIn("%{F#d4a373}", poly)
        exported = json.loads(render_json_export([res], DEFAULT_CONFIG, "12:00"))
        self.assertEqual(exported["providers"][0]["short"], "30%")

    def test_notifications_transitions_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            sent: list[tuple[str, str, str]] = []
            cfg = {**DEFAULT_CONFIG, "notifications": {"enabled": True, "on_warn": True, "on_crit": True, "on_reset": True}}

            def _send(urg: str, title: str, body: str) -> None:
                sent.append((urg, title, body))

            def _mk(pct: int) -> list[ProviderResult]:
                return [
                    ProviderResult(
                        id="claude",
                        name="Claude Code",
                        available=True,
                        sections=[ProviderSection(title="Claude Code", windows=[QuotaWindow(label="5h", remaining_pct=pct)])],
                    )
                ]

            self.assertEqual(process_notifications(_mk(50), cfg, state_path=state_path, sender=_send), [])
            process_notifications(_mk(15), cfg, state_path=state_path, sender=_send)
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], "normal")
            # Repeated warn does not spam
            process_notifications(_mk(14), cfg, state_path=state_path, sender=_send)
            self.assertEqual(len(sent), 1)
            # Drop to crit fires once
            process_notifications(_mk(5), cfg, state_path=state_path, sender=_send)
            self.assertEqual(len(sent), 2)
            self.assertEqual(sent[1][0], "critical")
            # Reset back to 100% fires reset notice
            process_notifications(_mk(100), cfg, state_path=state_path, sender=_send)
            self.assertEqual(len(sent), 3)
            self.assertEqual(sent[2][0], "low")

    def test_bundled_icons_and_init_setup(self) -> None:
        icons = dict(iter_icon_files())
        for pid in PROVIDERS:
            fname = f"{pid}.svg"
            self.assertIn(fname, icons)
            ET.fromstring(icons[fname])

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "waybar-aibar" / "config.toml"
            icons_dir = Path(tmp) / "waybar" / "icons"
            res = init_user_setup(force=False, config_path=cfg_file, waybar_icons_dir=icons_dir)
            self.assertTrue(res["config_created"])
            self.assertEqual(len(res["icons_copied"]), len(icons))
            with cfg_file.open("rb") as f:
                parsed = tomllib.load(f)
            self.assertIn("enabled", parsed)

            res2 = init_user_setup(force=False, config_path=cfg_file, waybar_icons_dir=icons_dir)
            self.assertFalse(res2["config_created"])
            self.assertEqual(len(res2["icons_copied"]), 0)
            self.assertEqual(len(res2["icons_skipped"]), len(icons))

    def test_check_command_safe_output(self) -> None:
        fake_fetch = {
            "ts": 1.0,
            "updated": "12:00",
            "providers": {
                "antigravity": ProviderResult(id="antigravity", name="Antigravity", available=True, short_override="50%").to_dict(),
                "claude": ProviderResult(id="claude", name="Claude Code", available=False).to_dict(),
                "deepseek": ProviderResult(id="deepseek", name="DeepSeek API", available=True, balance=BalanceInfo(total=9.0)).to_dict(),
            },
        }
        buf = io.StringIO()
        with mock.patch("waybar_aibar.cli._fetch_enabled", return_value=fake_fetch):
            with redirect_stdout(buf):
                rc = main(["--check"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("antigravity", out)
        self.assertIn("ok (50%)", out)
        self.assertIn("offline (--)", out)
        self.assertNotIn("sk-", out)


if __name__ == "__main__":
    unittest.main()
