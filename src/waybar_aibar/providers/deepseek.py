"""DeepSeek API balance provider."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from .base import BalanceInfo, ProviderResult, resolve_api_key

BALANCE_URL = "https://api.deepseek.com/user/balance"


def parse_deepseek_payload(data: dict[str, Any]) -> ProviderResult:
    infos = data.get("balance_infos") or []
    if not infos:
        return ProviderResult(id="deepseek", name="DeepSeek API", available=False)
    info = infos[0]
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
        return ProviderResult(id="deepseek", name="DeepSeek API", available=False)
    try:
        req = urllib.request.Request(
            BALANCE_URL,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_deepseek_payload(data)
    except Exception:
        return ProviderResult(id="deepseek", name="DeepSeek API", available=False)
