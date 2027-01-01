"""OpenAI Organization monthly costs provider (/v1/organization/costs)."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from .base import ProviderResult, ProviderSection, QuotaWindow, currency_symbol, resolve_api_key, safe_urlopen, status_note_for_exception

COSTS_URL = "https://api.openai.com/v1/organization/costs"
MAX_PAGES = 5


def parse_openai_costs_payload(
    data: dict[str, Any], monthly_budget_usd: float = 0.0
) -> ProviderResult:
    buckets = data.get("data")
    if not isinstance(buckets, list):
        return ProviderResult(id="openai_costs", name="OpenAI Costs", available=False)

    total_spend = 0.0
    currency = "USD"
    for bucket in buckets:
        if not isinstance(bucket, dict):
            continue
        for item in bucket.get("results") or []:
            if not isinstance(item, dict):
                continue
            amount = item.get("amount")
            if isinstance(amount, dict) and amount.get("value") is not None:
                total_spend += float(amount["value"])
                if amount.get("currency"):
                    currency = str(amount["currency"]).upper()

    sections: list[ProviderSection] = []
    rows = [("Month", f"{total_spend:.2f} {currency}")]
    if monthly_budget_usd > 0:
        rem_pct = max(0, min(100, round(100.0 - (total_spend * 100.0 / monthly_budget_usd))))
        rows.append(("Budget", f"{monthly_budget_usd:.2f} {currency}"))
        sections.append(
            ProviderSection(
                title="OpenAI Costs",
                windows=[QuotaWindow(label="monthly", remaining_pct=rem_pct)],
            )
        )

    return ProviderResult(
        id="openai_costs",
        name="OpenAI Costs",
        available=True,
        sections=sections,
        short_override=f"{currency_symbol(currency)}{total_spend:.2f}",
        detail_rows=rows,
        spend_usd=total_spend,
        budget_usd=monthly_budget_usd if monthly_budget_usd > 0 else None,
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    env_var = str(cfg.get("env_var", "OPENAI_ADMIN_KEY"))
    scan_rc = bool(cfg.get("scan_shell_rc", True))
    budget = float(cfg.get("monthly_budget_usd", 0.0))
    timeout = int(cfg.get("timeout", 10))
    key = resolve_api_key(env_var, scan_shell_rc=scan_rc)
    if not key:
        return ProviderResult(id="openai_costs", name="OpenAI Costs", available=False, status_note="missing_creds")
    try:
        now = datetime.now(timezone.utc)
        month_start = int(now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())
        url = f"{COSTS_URL}?start_time={month_start}&bucket_width=1d&limit=31"
        buckets: list[Any] = []
        page_url = url
        for _ in range(MAX_PAGES):
            req = urllib.request.Request(page_url, headers={"Authorization": f"Bearer {key}"})
            with safe_urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if not isinstance(data.get("data"), list):
                break
            buckets.extend(data["data"])
            data = {"data": buckets, "has_more": data.get("has_more"), "next_page": data.get("next_page")}
            if not data["has_more"] or not data["next_page"]:
                break
            page_url = f"{url}&page={urllib.parse.quote(str(data['next_page']), safe='')}"
        return parse_openai_costs_payload(data, monthly_budget_usd=budget)
    except Exception as exc:
        return ProviderResult(id="openai_costs", name="OpenAI Costs", available=False, status_note=status_note_for_exception(exc))
