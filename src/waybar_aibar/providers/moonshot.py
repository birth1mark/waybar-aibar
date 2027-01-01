"""Moonshot AI (Kimi) API balance provider."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

from .base import BalanceInfo, ProviderResult, resolve_api_key, safe_urlopen, status_note_for_exception

DEFAULT_BASE_URL = "https://api.moonshot.ai"


def parse_moonshot_payload(data: dict[str, Any], currency: str = "USD") -> ProviderResult:
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    if not isinstance(payload, dict) or "available_balance" not in payload:
        return ProviderResult(id="moonshot", name="Moonshot", available=False)
    total = float(payload.get("available_balance", 0.0))
    cash = float(payload.get("cash_balance", 0.0))
    voucher = float(payload.get("voucher_balance", 0.0))
    return ProviderResult(
        id="moonshot",
        name="Moonshot",
        available=True,
        balance=BalanceInfo(
            total=total,
            currency=currency,
            topped_up=cash,
            granted=voucher,
        ),
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    env_var = str(cfg.get("env_var", "MOONSHOT_API_KEY"))
    scan_rc = bool(cfg.get("scan_shell_rc", True))
    base_url = str(cfg.get("base_url", DEFAULT_BASE_URL)).rstrip("/")
    currency = str(cfg.get("currency") or "").strip().upper()
    if not currency:
        host = (urllib.parse.urlparse(base_url).hostname or "").lower()
        currency = "CNY" if host.endswith(".cn") else "USD"
    timeout = int(cfg.get("timeout", 10))
    key = resolve_api_key(env_var, scan_shell_rc=scan_rc)
    if not key:
        return ProviderResult(id="moonshot", name="Moonshot", available=False, status_note="missing_creds")
    try:
        req = urllib.request.Request(
            f"{base_url}/v1/users/me/balance",
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )
        with safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_moonshot_payload(data, currency=currency)
    except Exception as exc:
        return ProviderResult(id="moonshot", name="Moonshot", available=False, status_note=status_note_for_exception(exc))
