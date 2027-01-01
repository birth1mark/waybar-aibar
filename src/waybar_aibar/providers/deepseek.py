"""DeepSeek API balance provider."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from .base import BalanceInfo, ProviderResult, resolve_api_key, safe_urlopen, status_note_for_exception

BALANCE_URL = "https://api.deepseek.com/user/balance"


def _pick_balance(infos: list[dict[str, Any]], currency: str) -> dict[str, Any]:
    def _code(info: dict[str, Any]) -> str:
        return str(info.get("currency", "USD")).upper()

    wanted = currency.strip().upper()
    if wanted:
        for info in infos:
            if _code(info) == wanted:
                return info
    funded = [i for i in infos if float(i.get("total_balance") or 0.0) > 0]
    for info in funded:
        if _code(info) == "USD":
            return info
    return funded[0] if funded else infos[0]


def parse_deepseek_payload(data: dict[str, Any], currency: str = "") -> ProviderResult:
    infos = data.get("balance_infos") or []
    if not infos:
        return ProviderResult(id="deepseek", name="DeepSeek API", available=False)
    info = _pick_balance(infos, currency)
    return ProviderResult(
        id="deepseek",
        name="DeepSeek API",
        available=True,
        balance=BalanceInfo(
            total=float(info.get("total_balance", 0.0)),
            currency=str(info.get("currency", "USD")),
            topped_up=float(info.get("topped_up_balance", 0.0)),
            granted=float(info.get("granted_balance", 0.0)),
        ),
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    env_var = str(cfg.get("env_var", "DEEPSEEK_API_KEY"))
    scan_rc = bool(cfg.get("scan_shell_rc", True))
    timeout = int(cfg.get("timeout", 10))
    key = resolve_api_key(env_var, scan_shell_rc=scan_rc)
    if not key:
        return ProviderResult(id="deepseek", name="DeepSeek API", available=False, status_note="missing_creds")
    try:
        req = urllib.request.Request(
            BALANCE_URL,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )
        with safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_deepseek_payload(data, currency=str(cfg.get("currency") or ""))
    except Exception as exc:
        return ProviderResult(id="deepseek", name="DeepSeek API", available=False, status_note=status_note_for_exception(exc))
