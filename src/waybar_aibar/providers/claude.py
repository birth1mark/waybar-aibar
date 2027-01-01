"""Claude Code quota provider using local OAuth credentials."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ..cache import atomic_write_json, locked_file, read_private_json, runtime_path
from .base import ProviderResult, ProviderSection, QuotaWindow, safe_urlopen, status_note_for_exception

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
REFRESH_COOLDOWN = 15.0


def parse_claude_payload(data: dict[str, Any]) -> ProviderResult:
    windows: list[QuotaWindow] = []
    for api_key, label in (("five_hour", "5h"), ("seven_day", "weekly")):
        obj = data.get(api_key)
        if isinstance(obj, dict) and obj.get("utilization") is not None:
            remaining = max(0, min(100, round(100.0 - float(obj["utilization"]))))
            windows.append(
                QuotaWindow(
                    label=label,
                    remaining_pct=remaining,
                    reset_at=obj.get("resets_at"),
                )
            )
    sections = [ProviderSection(title="Claude Code", windows=windows)] if windows else []
    return ProviderResult(
        id="claude",
        name="Claude Code",
        available=bool(sections),
        sections=sections,
    )


def _read_oauth(creds_path: Path) -> tuple[str, float | None]:
    creds = json.loads(creds_path.read_text(encoding="utf-8"))
    oauth = creds.get("claudeAiOauth")
    if not isinstance(oauth, dict):
        return "", None
    token = str(oauth.get("accessToken") or "").strip()
    raw_exp = oauth.get("expiresAt")
    expires_at_ms = float(raw_exp) if isinstance(raw_exp, (int, float)) else None
    return token, expires_at_ms


def _is_expired(expires_at_ms: float | None, now: float | None = None) -> bool:
    if expires_at_ms is None:
        return False
    ref = now if now is not None else time.time()
    return (expires_at_ms / 1000.0) <= ref


def _refresh_via_cli(binary: str, timeout: int) -> bool:
    """Run at most one CLI refresh at a time; reuse a recent outcome."""
    stamp = runtime_path("claude-refresh.json")
    try:
        with locked_file(runtime_path("claude-refresh.lock")):
            last = read_private_json(stamp)
            fail_count = 0
            if isinstance(last, dict):
                fail_count = int(last.get("fail_count", 0))
                backoff = min(1800.0, REFRESH_COOLDOWN * (4 ** max(0, min(fail_count, 4))))
                if 0 <= time.time() - float(last.get("ts", 0)) < backoff:
                    return bool(last.get("ok"))
            ok = _run_claude_cli(binary, timeout)
            fail_count = 0 if ok else fail_count + 1
            atomic_write_json(stamp, {"ts": time.time(), "ok": ok, "fail_count": fail_count})
            return ok
    except (OSError, ValueError, TypeError):
        return False


def _run_claude_cli(binary: str, timeout: int) -> bool:
    # API credentials in the environment would bypass the OAuth session being refreshed.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    try:
        proc = subprocess.run(
            [binary, "-p", "ok", "--model", "haiku", "--no-session-persistence"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=max(timeout, 20),
            check=False,
            env=env,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _request_usage(token: str, timeout: int) -> dict[str, Any]:
    req = urllib.request.Request(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-code/2.0",
        },
    )
    with safe_urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    creds_path = Path(str(cfg.get("credentials_path", "~/.claude/.credentials.json"))).expanduser()
    timeout = int(cfg.get("timeout", 10))
    auto_refresh = bool(cfg.get("auto_refresh_cli", False))
    binary = str(cfg.get("binary", "claude"))

    try:
        token, expires_at_ms = _read_oauth(creds_path)
    except Exception:
        return ProviderResult(id="claude", name="Claude Code", available=False, status_note="missing_creds")

    if not token:
        return ProviderResult(id="claude", name="Claude Code", available=False, status_note="missing_creds")

    refreshed = False
    if _is_expired(expires_at_ms):
        if auto_refresh and _refresh_via_cli(binary, timeout):
            refreshed = True
            try:
                token, expires_at_ms = _read_oauth(creds_path)
            except Exception:
                return ProviderResult(id="claude", name="Claude Code", available=False, status_note="missing_creds")
        if not token or _is_expired(expires_at_ms):
            return ProviderResult(id="claude", name="Claude Code", available=False, status_note="token_expired")

    try:
        data = _request_usage(token, timeout)
        return parse_claude_payload(data)
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            if auto_refresh and not refreshed and _refresh_via_cli(binary, timeout):
                try:
                    token, _ = _read_oauth(creds_path)
                    if token:
                        return parse_claude_payload(_request_usage(token, timeout))
                except urllib.error.HTTPError as retry_exc:
                    if retry_exc.code == 429:
                        return ProviderResult(id="claude", name="Claude Code", available=False, status_note="rate_limited")
                except Exception:
                    pass
            return ProviderResult(id="claude", name="Claude Code", available=False, status_note="token_expired")
        if exc.code == 429:
            return ProviderResult(id="claude", name="Claude Code", available=False, status_note="rate_limited")
        return ProviderResult(id="claude", name="Claude Code", available=False, status_note=status_note_for_exception(exc))
    except Exception as exc:
        return ProviderResult(id="claude", name="Claude Code", available=False, status_note=status_note_for_exception(exc))
