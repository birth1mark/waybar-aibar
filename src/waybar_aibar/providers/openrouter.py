"""OpenRouter API credits provider."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from .base import BalanceInfo, ProviderResult, resolve_api_key, safe_urlopen, status_note_for_exception

CREDITS_URL = "https://openrouter.ai/api/v1/credits"


def parse_openrouter_payload(data: dict[str, Any]) -> ProviderResult:
    payload = data.get("data")
    if not isinstance(payload, dict) or "total_credits" not in payload:
        return ProviderResult(id="openrouter", name="OpenRouter", available=False)
    total_credits = float(payload.get("total_credits", 0.0))
    total_usage = float(payload.get("total_usage", 0.0))
    remaining = max(0.0, total_credits - total_usage)
    return ProviderResult(
        id="openrouter",
        name="OpenRouter",
        available=True,
        balance=BalanceInfo(
            total=remaining,
            currency="USD",
            topped_up=total_credits,
            granted=0.0,
        ),
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    env_var = str(cfg.get("env_var", "OPENROUTER_API_KEY"))
    scan_rc = bool(cfg.get("scan_shell_rc", True))
    timeout = int(cfg.get("timeout", 10))
    key = resolve_api_key(env_var, scan_shell_rc=scan_rc)
    if not key:
        return ProviderResult(id="openrouter", name="OpenRouter", available=False, status_note="missing_creds")
    try:
        req = urllib.request.Request(
            CREDITS_URL,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )
        with safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_openrouter_payload(data)
    except Exception as exc:
        return ProviderResult(id="openrouter", name="OpenRouter", available=False, status_note=status_note_for_exception(exc))
