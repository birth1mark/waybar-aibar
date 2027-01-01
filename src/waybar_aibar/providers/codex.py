"""OpenAI Codex CLI / ChatGPT quota provider."""

from __future__ import annotations

import base64
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .base import ProviderResult, ProviderSection, QuotaWindow, safe_urlopen, status_note_for_exception

USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"


def _extract_account_id(tokens: dict[str, Any]) -> str:
    direct = str(tokens.get("account_id") or "").strip()
    if direct:
        return direct
    id_token = str(tokens.get("id_token") or "")
    parts = id_token.split(".")
    if len(parts) < 2:
        return ""
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        auth_claim = claims.get("https://api.openai.com/auth")
        if isinstance(auth_claim, dict):
            return str(auth_claim.get("chatgpt_account_id") or "").strip()
    except Exception:
        return ""
    return ""


def _unix_to_iso(ts: Any) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def _window_label(win: dict[str, Any], default: str) -> str:
    secs = win.get("limit_window_seconds")
    if isinstance(secs, int):
        if secs <= 21600:
            return f"{max(1, round(secs / 3600))}h"
        if secs >= 500000:
            return "weekly"
    return default


def parse_codex_payload(data: dict[str, Any]) -> ProviderResult:
    rate_limit = data.get("rate_limit")
    if not isinstance(rate_limit, dict):
        return ProviderResult(id="codex", name="Codex", available=False)

    windows: list[QuotaWindow] = []
    for key, default_label in (("primary_window", "5h"), ("secondary_window", "weekly")):
        win = rate_limit.get(key)
        if isinstance(win, dict) and win.get("used_percent") is not None:
            rem = max(0, min(100, round(100.0 - float(win["used_percent"]))))
            windows.append(
                QuotaWindow(
                    label=_window_label(win, default_label),
                    remaining_pct=rem,
                    reset_at=_unix_to_iso(win.get("reset_at")),
                )
            )

    sections = [ProviderSection(title="OpenAI Codex", windows=windows)] if windows else []
    return ProviderResult(
        id="codex",
        name="Codex",
        available=bool(sections),
        sections=sections,
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    auth_path = Path(str(cfg.get("auth_path", "~/.codex/auth.json"))).expanduser()
    timeout = int(cfg.get("timeout", 10))
    missing = ProviderResult(id="codex", name="Codex", available=False, status_note="missing_creds")
    try:
        auth = json.loads(auth_path.read_text(encoding="utf-8"))
        tokens = auth.get("tokens") if isinstance(auth.get("tokens"), dict) else auth
        access_token = str(tokens.get("access_token") or "").strip()
    except Exception:
        return missing
    if not access_token:
        return missing
    try:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "User-Agent": "waybar-aibar",
        }
        account_id = _extract_account_id(tokens)
        if account_id:
            headers["ChatGPT-Account-Id"] = account_id
        req = urllib.request.Request(USAGE_URL, headers=headers)
        with safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_codex_payload(data)
    except Exception as exc:
        return ProviderResult(id="codex", name="Codex", available=False, status_note=status_note_for_exception(exc))
