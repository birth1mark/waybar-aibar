"""Unit tests for waybar-aibar using synthetic fixture data only."""

from __future__ import annotations

import io
import json
import os
import shlex
import ssl
import stat
import subprocess
import tempfile
import threading
import time
import tomllib
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from waybar_aibar.assets import init_user_setup, iter_icon_files
from waybar_aibar.cache import (
    cache_path_for_config,
    clear_cache,
    default_cache_path,
    get_or_fetch,
    locked_file,
)
from waybar_aibar.cli import _load_results, build_waybar_snippet, main
from waybar_aibar.config import DEFAULT_CONFIG, ConfigError, load_config
from waybar_aibar.notify import _default_sender, process_notifications
from waybar_aibar.providers import PROVIDERS, fetch_provider, get_dashboard_url
from waybar_aibar.providers.antigravity import parse_antigravity_payload
from waybar_aibar.providers.base import (
    BalanceInfo,
    ProviderResult,
    ProviderSection,
    QuotaWindow,
    resolve_api_key,
    safe_urlopen,
    status_note_for_exception,
)
from waybar_aibar.providers import claude as claude_provider
from waybar_aibar.providers import copilot as copilot_provider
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


class _Isolated(unittest.TestCase):
    """Temporary HOME, config and runtime dirs with an empty environment."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        isolated = {
            "HOME": tmp.name,
            "XDG_CONFIG_HOME": str(self.tmp / ".config"),
            "XDG_RUNTIME_DIR": tmp.name,
        }
        env = mock.patch.dict(os.environ, isolated, clear=True)
        env.start()
        self.addCleanup(env.stop)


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


class CacheConfigAndCliTests(_Isolated):
    def test_cache_permissions_and_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "cache.json"
            calls = 0

            def _fetch() -> dict:
                nonlocal calls
                calls += 1
                os.environ["DEEPSEEK_API_KEY"] = "sk-synthetic-test-key"
                body = json.dumps({"balance_infos": [{"currency": "USD", "total_balance": "1"}]}).encode()
                with mock.patch(OPEN, return_value=io.BytesIO(body)):
                    result = fetch_provider("deepseek", {})
                return {"ts": time.time(), "providers": {"deepseek": result.to_dict()}}

            first = get_or_fetch(30, _fetch, cache_path=cache_path)
            second = get_or_fetch(30, _fetch, cache_path=cache_path)
            self.assertEqual(calls, 1)
            self.assertEqual(first, second)
            self.assertNotIn("sk-", cache_path.read_text(encoding="utf-8"))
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


OPEN = "urllib.request.OpenerDirector.open"


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.test", code, "err", {}, None)


def _quota(pid: str = "claude", **pcts: int) -> ProviderResult:
    windows = [QuotaWindow(label=k, remaining_pct=v) for k, v in pcts.items()]
    return ProviderResult(id=pid, name=pid, available=True, sections=[ProviderSection(title=pid, windows=windows)])


class ApiKeyTests(_Isolated):
    def _resolve(self, content: str, mode: int = 0o600) -> str:
        rc = self.tmp / ".bashrc"
        rc.write_text(content, encoding="utf-8")
        rc.chmod(mode)
        return resolve_api_key("API_KEY")

    def test_comments_suffixes_and_last_occurrence(self) -> None:
        content = (
            "# export API_KEY=commented\n"
            "export OTHER_API_KEY=suffix\n"
            "export API_KEY=first\n"
            '  API_KEY="second" # note\n'
        )
        self.assertEqual(self._resolve(content), "second")

    def test_rejects_expansions_and_empty_values(self) -> None:
        content = "export API_KEY='good'\nAPI_KEY=$(pass show x)\nAPI_KEY=\"$OTHER\"\nAPI_KEY=`cmd`\nAPI_KEY=\n"
        self.assertEqual(self._resolve(content), "good")
        self.assertEqual(self._resolve("API_KEY=$(pass show x)\n"), "")

    def test_rejects_world_writable_rc(self) -> None:
        self.assertEqual(self._resolve("export API_KEY=secret\n", mode=0o666), "")


class CopilotTests(_Isolated):
    def _write_apps(self, data: dict) -> None:
        cfg_dir = self.tmp / ".config" / "github-copilot"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "apps.json").write_text(json.dumps(data), encoding="utf-8")

    def test_lookup_order_and_host_filter(self) -> None:
        os.environ["GITHUB_TOKEN"] = "generic"
        check = "waybar_aibar.providers.copilot.subprocess.check_output"
        self._write_apps({"ghe.example.test": {"oauth_token": "enterprise"}, "github.com.example.test": {"oauth_token": "fake"}})
        with mock.patch(check, side_effect=FileNotFoundError):
            self.assertEqual(copilot_provider._resolve_copilot_token({}), "generic")
        with mock.patch(check, return_value="from-gh\n") as gh:
            self.assertEqual(copilot_provider._resolve_copilot_token({}), "from-gh")
            self.assertEqual(gh.call_args.args[0], ["gh", "auth", "token", "--hostname", "github.com"])
            self.assertNotIn("GITHUB_TOKEN", gh.call_args.kwargs["env"])
            self._write_apps({"github.com:Iv1.abc": {"oauth_token": "editor"}})
            self.assertEqual(copilot_provider._resolve_copilot_token({}), "editor")
            os.environ["COPILOT_GITHUB_TOKEN"] = "explicit"
            self.assertEqual(copilot_provider._resolve_copilot_token({}), "explicit")

    def test_quota_reset_date_fallback(self) -> None:
        res = copilot_provider.parse_copilot_payload(
            {
                "quota_reset_date": "2027-01-01",
                "quota_snapshots": {
                    "premium_interactions": {"percent_remaining": 50},
                    "chat": {"percent_remaining": 40},
                    "completions": {"percent_remaining": 30},
                },
            }
        )
        self.assertEqual([w.reset_at for w in res.sections[0].windows], ["2027-01-01"] * 3)


class StatusNoteTests(_Isolated):
    def test_missing_credentials(self) -> None:
        with mock.patch("waybar_aibar.providers.copilot.subprocess.check_output", side_effect=FileNotFoundError):
            for pid in ("codex", "copilot", "deepseek", "openrouter", "moonshot", "siliconflow", "openai_costs"):
                cfg = {**DEFAULT_CONFIG["providers"][pid], "auth_path": str(self.tmp / "none.json")}
                self.assertEqual(fetch_provider(pid, cfg).status_note, "missing_creds", pid)

    def test_http_and_network_errors(self) -> None:
        for name in ("DEEPSEEK_API_KEY", "OPENROUTER_API_KEY", "MOONSHOT_API_KEY", "SILICONFLOW_API_KEY", "OPENAI_ADMIN_KEY", "COPILOT_GITHUB_TOKEN"):
            os.environ[name] = "dummy"
        auth = self.tmp / "auth.json"
        auth.write_text(json.dumps({"tokens": {"access_token": "dummy"}}), encoding="utf-8")
        cases = [(_http_error(401), "auth_error"), (_http_error(403), "auth_error"), (_http_error(429), "rate_limited"), (_http_error(500), None), (urllib.error.URLError("down"), "network_error")]
        for exc, note in cases:
            with mock.patch(OPEN, side_effect=exc):
                for pid in ("codex", "copilot", "deepseek", "openrouter", "moonshot", "siliconflow", "openai_costs", "ollama"):
                    cfg = {**DEFAULT_CONFIG["providers"][pid], "auth_path": str(auth)}
                    self.assertEqual(fetch_provider(pid, cfg).status_note, note, (pid, exc))

    def test_antigravity_cli_missing(self) -> None:
        res = fetch_provider("antigravity", {"binary": str(self.tmp / "no-agy")})
        self.assertEqual(res.status_note, "cli_missing")

    def test_labels(self) -> None:
        for note, text in (("auth_error", "erro de autenticação"), ("network_error", "erro de rede"), ("cli_missing", "CLI não encontrado")):
            res = ProviderResult(id="codex", name="Codex", available=False, status_note=note)
            self.assertIn(text, render_waybar_payload([res], {**DEFAULT_CONFIG, "locale": "pt"}, "12:00")["tooltip"])

    def test_claude_refresh_cooldown(self) -> None:
        with mock.patch("waybar_aibar.providers.claude._run_claude_cli", return_value=True) as run:
            self.assertTrue(claude_provider._refresh_via_cli("claude", 1))
            self.assertTrue(claude_provider._refresh_via_cli("claude", 1))
        run.assert_called_once()


class CurrencyTests(_Isolated):
    def _balance(self, total: float, currency: str) -> ProviderResult:
        return ProviderResult(id="deepseek", name="DeepSeek", available=True, balance=BalanceInfo(total=total, currency=currency))

    def test_symbols_and_thresholds(self) -> None:
        for currency, text in (("CNY", "¥0.25"), ("EUR", "€0.25"), ("GBP", "£0.25"), ("CHF", "CHF 0.25")):
            out = render_waybar_payload([self._balance(0.25, currency)], DEFAULT_CONFIG, "12:00")
            self.assertEqual((out["text"], out["class"]), (text, "ok"))
        cfg = {**DEFAULT_CONFIG, "thresholds": {**DEFAULT_CONFIG["thresholds"], "warn_cny": 15, "crit_cny": 4}}
        self.assertEqual(render_waybar_payload([self._balance(10, "CNY")], cfg, "12:00")["class"], "warn")
        self.assertEqual(render_waybar_payload([self._balance(1, "CNY")], cfg, "12:00")["class"], "crit")

    def test_deepseek_balance_selection(self) -> None:
        data = {"balance_infos": [{"currency": "CNY", "total_balance": "50"}, {"currency": "USD", "total_balance": "0"}]}
        self.assertEqual(parse_deepseek_payload(data).balance.currency, "CNY")
        self.assertEqual(parse_deepseek_payload(data, currency="usd").balance.currency, "USD")
        data["balance_infos"][1]["total_balance"] = "3"
        self.assertEqual(parse_deepseek_payload(data).balance.currency, "USD")

    def test_cn_endpoint_defaults_to_cny(self) -> None:
        os.environ["MOONSHOT_API_KEY"] = os.environ["SILICONFLOW_API_KEY"] = "dummy"
        body = json.dumps({"data": {"available_balance": 1, "totalBalance": "1"}}).encode()
        for pid in ("moonshot", "siliconflow"):
            for tld, expected in (("cn", "CNY"), ("com", "USD")):
                cfg = {**load_config(self.tmp / "none.toml")["providers"][pid], "base_url": f"https://api.example.{tld}"}
                with mock.patch(OPEN, side_effect=lambda *a, **k: io.BytesIO(body)):
                    self.assertEqual(fetch_provider(pid, cfg).balance.currency, expected)


class NotificationStateTests(_Isolated):
    CFG = {**DEFAULT_CONFIG, "notifications": {"enabled": True}}

    def _run(self, *results: ProviderResult) -> list[tuple[str, str]]:
        return process_notifications(list(results), self.CFG, state_path=self.tmp / "state.json", sender=lambda *a: None)

    def test_state_survives_offline_and_absent_providers(self) -> None:
        self.assertEqual(len(self._run(_quota(**{"5h": 5}))), 1)
        self.assertEqual(self._run(ProviderResult(id="claude", name="claude", available=False)), [])
        self.assertEqual(self._run(_quota("codex", weekly=90)), [])
        self.assertEqual(self._run(_quota(**{"5h": 5})), [])

    def test_reset_is_detected_per_window(self) -> None:
        self._run(_quota(**{"5h": 40, "weekly": 50}))
        sent = self._run(_quota(**{"5h": 100, "weekly": 50}))
        self.assertEqual(sent, [("low", "claude quota refreshed to 100%")])

    def test_check_does_not_notify(self) -> None:
        with mock.patch("waybar_aibar.cli.process_notifications") as notify, mock.patch(
            "waybar_aibar.cli.fetch_provider", side_effect=lambda pid, cfg: _quota(pid, weekly=5)
        ), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--check"]), 0)
        notify.assert_not_called()


class CliAndCacheTests(_Isolated):
    def test_refresh_uses_exact_pkill_and_clears_variants(self) -> None:
        stale = [default_cache_path().with_name(n) for n in ("waybar-aibar-cache.claude.json", "waybar-aibar-cache-abcd1234.claude.json")]
        for path in stale:
            path.write_text("{}", encoding="utf-8")
        with mock.patch("waybar_aibar.cli.subprocess.run") as run:
            self.assertEqual(main(["--refresh", "--signal", "9"]), 0)
        self.assertEqual(run.call_args.args[0], ["pkill", "-x", "-RTMIN+9", r"^(waybar|\.waybar-wrapped)$"])
        self.assertFalse(any(p.exists() for p in stale))

    def test_snippet_state_classes(self) -> None:
        snippet = build_waybar_snippet(DEFAULT_CONFIG)
        for state in ("warn", "crit", "offline"):
            self.assertIn(f"#custom-ai-claude.{state}", snippet)

    def test_invalid_config(self) -> None:
        bad = self.tmp / "<bad>.toml"
        bad.write_text("enabled = [", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["--config", str(bad)]), 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual((payload["text"], payload["class"]), ("!", "crit"))
        ET.fromstring(payload["tooltip"])
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(main(["--config", str(bad), "--format", "plain"]), 1)
        self.assertIn("Config error", err.getvalue())

    def test_cache_path_per_config(self) -> None:
        self.assertEqual(cache_path_for_config(None), default_cache_path())
        self.assertEqual(cache_path_for_config(""), default_cache_path())
        first = cache_path_for_config(self.tmp / "a.toml")
        self.assertRegex(first.name, r"^waybar-aibar-cache-[0-9a-f]{8}\.json$")
        self.assertNotEqual(first, cache_path_for_config(self.tmp / "b.toml"))

    def test_lock_refuses_symlink(self) -> None:
        victim = self.tmp / "victim"
        victim.write_text("keep", encoding="utf-8")
        link = self.tmp / "cache.lock"
        link.symlink_to(victim)
        with self.assertRaises(OSError):
            with locked_file(link):
                pass
        data = get_or_fetch(30, lambda: {"ts": 1.0}, cache_path=self.tmp / "cache.json")
        self.assertEqual(data, {"ts": 1.0})
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep")

    def test_failures_use_short_ttl(self) -> None:
        for extra in ({"providers": {"a": {"available": False}}}, {"ttl_override": 5}):
            path = self.tmp / "cache.json"
            path.unlink(missing_ok=True)
            fetcher = mock.Mock(side_effect=lambda: {"ts": time.time() - 10, **extra})
            get_or_fetch(60, fetcher, cache_path=path)
            get_or_fetch(60, fetcher, cache_path=path)
            self.assertEqual(fetcher.call_count, 2)

    def test_slow_provider_does_not_hold_other_locks(self) -> None:
        cfg = {**DEFAULT_CONFIG, "enabled": ["claude", "deepseek"], "tooltip_scope": "provider"}
        base = default_cache_path()
        with locked_file(base.with_name(f"{base.stem}.claude.lock")), mock.patch(
            "waybar_aibar.cli.fetch_provider", side_effect=lambda pid, c: _quota(pid, weekly=50)
        ):
            primary, _, _ = _load_results(cfg, pid="deepseek")
        self.assertTrue(primary[0].available)


class SafeUrlopenTests(_Isolated):
    def test_redirect_is_blocked(self) -> None:
        paths: list[str] = []

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                paths.append(self.path)
                self.send_response(int(self.path.strip("/")))
                self.send_header("Location", "/target")
                self.end_headers()

            def log_message(self, *args: object) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for code in (301, 302, 303, 307, 308):
            req = urllib.request.Request(
                f"http://127.0.0.1:{server.server_port}/{code}", headers={"Authorization": "Bearer synthetic"}
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                safe_urlopen(req, timeout=5, allow_http_loopback=True)
            self.assertEqual(ctx.exception.code, code)
            ctx.exception.close()
            self.assertIn("Authorization", req.unredirected_hdrs)
            self.assertNotIn("Authorization", req.headers)
        self.assertNotIn("/target", paths)

    def test_rejects_unsafe_urls(self) -> None:
        with mock.patch(OPEN) as opened:
            for url, loopback in (
                ("http://example.test/", False),
                ("http://example.test/", True),
                ("http://127.0.0.1/", False),
                ("file:///etc/hostname", True),
            ):
                with self.assertRaises(ValueError, msg=url):
                    safe_urlopen(urllib.request.Request(url), timeout=1, allow_http_loopback=loopback)
        opened.assert_not_called()

    def test_tls_error(self) -> None:
        os.environ["DEEPSEEK_API_KEY"] = "dummy"
        error = ssl.SSLCertVerificationError("bad certificate")
        self.assertEqual(status_note_for_exception(error), "tls_error")
        with mock.patch(OPEN, side_effect=urllib.error.URLError(error)):
            res = fetch_provider("deepseek", {})
        self.assertEqual(res.status_note, "tls_error")
        tooltip = render_waybar_payload([res], {**DEFAULT_CONFIG, "locale": "pt"}, "12:00")["tooltip"]
        self.assertIn("erro TLS", tooltip)


class NotificationFailureTests(_Isolated):
    CFG = {**DEFAULT_CONFIG, "notifications": {"enabled": True}}

    def test_missing_or_hanging_notify_send(self) -> None:
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("notify-send", 3)):
            with mock.patch("waybar_aibar.notify.subprocess.run", side_effect=error) as run:
                _default_sender("normal", "title", "--body")
            self.assertEqual(run.call_args.args[0][-3:], ["--", "title", "--body"])

    def test_write_failure_sends_nothing(self) -> None:
        sender = mock.Mock()
        with mock.patch("waybar_aibar.notify.atomic_write_json", side_effect=OSError):
            sent = process_notifications(
                [_quota(weekly=5)], self.CFG, state_path=self.tmp / "state.json", sender=sender
            )
        self.assertEqual(sent, [])
        sender.assert_not_called()

    def test_empty_balance_is_critical_in_any_currency(self) -> None:
        for currency in ("CNY", "EUR"):
            for total in (0.0, -1.0):
                res = ProviderResult(
                    id=f"p-{currency}-{total}",
                    name="Balance",
                    available=True,
                    balance=BalanceInfo(total=total, currency=currency),
                )
                self.assertEqual(render_waybar_payload([res], DEFAULT_CONFIG, "12:00")["class"], "crit")
                sent = process_notifications([res], self.CFG, sender=lambda *a: None)
                self.assertEqual([urgency for urgency, _ in sent], ["critical"])


class ConfigValidationTests(_Isolated):
    def test_invalid_values_raise_config_error(self) -> None:
        path = self.tmp / "config.toml"
        for content in (
            'enabled = "claude"',
            'enabled = [""]',
            "cache_ttl = -1",
            "bar_width = true",
            "signal = 32",
            'rich_tooltip = "yes"',
            "locale = 1",
            "[thresholds]\nwarn_pct = 5",
            '[notifications]\nenabled = "false"',
            "[providers.claude]\ntimeout = 0",
        ):
            path.write_text(content, encoding="utf-8")
            with self.assertRaises(ConfigError, msg=content):
                load_config(path)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["--config", str(path)]), 0)
        self.assertEqual(json.loads(buf.getvalue())["class"], "crit")


class ProviderHardeningTests(_Isolated):
    def test_claude_refresh_drops_api_credentials(self) -> None:
        os.environ["ANTHROPIC_API_KEY"] = os.environ["ANTHROPIC_AUTH_TOKEN"] = "dummy"
        with mock.patch("waybar_aibar.providers.claude.subprocess.run") as run:
            claude_provider._run_claude_cli("claude", 1)
        env = run.call_args.kwargs["env"]
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", env)
        self.assertIn("HOME", env)

    def test_claude_refresh_backoff(self) -> None:
        clock = [1000.0]
        with mock.patch("waybar_aibar.providers.claude.time.time", side_effect=lambda: clock[0]), mock.patch(
            "waybar_aibar.providers.claude._run_claude_cli", return_value=False
        ) as run:

            def _after(seconds: float) -> int:
                clock[0] += seconds
                claude_provider._refresh_via_cli("claude", 1)
                return run.call_count

            self.assertEqual(_after(0), 1)
            for calls, delay in enumerate((60, 240, 960, 1800), start=1):
                self.assertEqual(_after(delay - 1), calls, delay)
                self.assertEqual(_after(1), calls + 1, delay)
            run.return_value = True
            self.assertEqual(_after(1800), 6)
            # A success restores the 15 second cooldown.
            self.assertEqual(_after(14), 6)
            self.assertEqual(_after(1), 7)

    def test_openai_costs_pagination_and_currency(self) -> None:
        os.environ["OPENAI_ADMIN_KEY"] = "dummy"
        urls: list[str] = []

        def _page(req: urllib.request.Request, *args: object, **kwargs: object) -> io.BytesIO:
            urls.append(req.full_url)
            bucket = {"results": [{"amount": {"value": 1.5, "currency": "eur"}}]}
            return io.BytesIO(json.dumps({"data": [bucket], "has_more": True, "next_page": "p 2"}).encode())

        with mock.patch(OPEN, side_effect=_page):
            res = fetch_provider("openai_costs", {})
        self.assertEqual(len(urls), 5)
        self.assertIn("&page=p%202", urls[1])
        self.assertEqual(res.short_override, "€7.50")

    def test_siliconflow_null_and_ollama_cpu(self) -> None:
        res = parse_siliconflow_payload({"data": {"totalBalance": "2", "chargeBalance": None, "balance": None}})
        self.assertEqual((res.balance.total, res.balance.topped_up, res.balance.granted), (2.0, 0.0, 0.0))
        cpu = parse_ollama_payload({"models": [{"name": "m", "size": 5000000000, "size_vram": 0}]})
        self.assertEqual(cpu.short_override, "CPU")


class RenderAndCliHardeningTests(_Isolated):
    def test_bar_text_is_escaped(self) -> None:
        res = ProviderResult(id="x", name="X", available=True, short_override="<1&")
        self.assertEqual(render_waybar_payload([res], DEFAULT_CONFIG, "12:00")["text"], "&lt;1&amp;")

    def test_bar_metric_picks_lowest_across_sections(self) -> None:
        sections = [
            ProviderSection(title=title, windows=[QuotaWindow(label="5h", remaining_pct=pct)])
            for title, pct in (("a", 80), ("b", 30))
        ]
        res = ProviderResult(id="x", name="X", available=True, sections=sections)
        self.assertEqual(render_plain([res], {**DEFAULT_CONFIG, "bar_metric": "5h"}, include_names=False), "30%")

    def test_updated_prefers_available_entries(self) -> None:
        cfg = {**DEFAULT_CONFIG, "enabled": ["claude", "deepseek"], "cache_ttl": 0}
        for claude_ok, expected in ((True, "12:00"), (False, "13:00")):

            def _entry(c: dict, ids: list[str], **kwargs: object) -> dict:
                failed = ids[0] == "deepseek"
                res = ProviderResult(id=ids[0], name=ids[0], available=claude_ok and not failed)
                return {
                    "ts": 2.0 if failed else 1.0,
                    "updated": "13:00" if failed else "12:00",
                    "providers": {ids[0]: res.to_dict()},
                }

            with mock.patch("waybar_aibar.cli._fetch_enabled", side_effect=_entry):
                self.assertEqual(_load_results(cfg)[2], expected)

    def test_dashboard_url_scheme_and_cn_hosts(self) -> None:
        self.assertIsNone(get_dashboard_url("claude", {"dashboard_url": "file:///etc/hostname"}))
        self.assertIn("moonshot.cn", get_dashboard_url("moonshot", {"base_url": "https://api.moonshot.cn"}))
        self.assertIn("siliconflow.cn", get_dashboard_url("siliconflow", {"base_url": "https://api.siliconflow.cn/"}))
        path = self.tmp / "config.toml"
        path.write_text('[providers.claude]\ndashboard_url = "file:///etc/hostname"\n', encoding="utf-8")
        with mock.patch("waybar_aibar.cli.subprocess.Popen") as popen, redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--config", str(path), "--open", "claude"]), 1)
        popen.assert_not_called()

    def test_snippet_uses_absolute_quoted_config(self) -> None:
        relative = "my config.toml"
        quoted = shlex.quote(str(Path(relative).resolve()))
        snippet = build_waybar_snippet(DEFAULT_CONFIG, relative)
        for action in ("--provider claude", "--refresh", "--open claude"):
            self.assertIn(json.dumps(f"waybar-aibar --config {quoted} {action}"), snippet)

    def test_cache_from_the_future_is_refetched(self) -> None:
        fetcher = mock.Mock(side_effect=lambda: {"ts": time.time() + 3600})
        get_or_fetch(60, fetcher, cache_path=self.tmp / "cache.json")
        get_or_fetch(60, fetcher, cache_path=self.tmp / "cache.json")
        self.assertEqual(fetcher.call_count, 2)

    def test_clear_cache_is_limited_to_one_config(self) -> None:
        mine, other, default = (cache_path_for_config(p) for p in (self.tmp / "a.toml", self.tmp / "b.toml", None))

        def _files(base: Path) -> list[Path]:
            names = (f"{base.stem}.claude.json", f"{base.stem}.claude.lock")
            return [base, base.with_suffix(".lock"), *(base.with_name(n) for n in names)]

        for base in (mine, other, default):
            for path in _files(base):
                path.write_text("{}", encoding="utf-8")
        clear_cache(mine)
        self.assertFalse(any(p.exists() for p in _files(mine)))
        self.assertTrue(all(p.exists() for p in _files(other) + _files(default)))


if __name__ == "__main__":
    unittest.main()
