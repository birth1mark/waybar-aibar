"""Waybar JSON formatting, progress bars, reset deltas, and severity classes."""

from __future__ import annotations

import html
import json
from datetime import datetime, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

from .providers.base import ProviderResult, QuotaWindow

LABELS = {
    "en": {
        "weekly": "Weekly",
        "premium": "Premium",
        "balance": "Balance",
        "detail": "Detail",
        "topped": "topped up",
        "bonus": "bonus",
        "unavailable": "unavailable",
        "updated": "Updated",
        "click": "click to refresh",
    },
    "pt": {
        "weekly": "Semanal",
        "premium": "Premium",
        "balance": "Saldo",
        "detail": "Detalhe",
        "topped": "carregado",
        "bonus": "bónus",
        "unavailable": "indisponível",
        "updated": "Atualizado",
        "click": "clique para atualizar",
    },
}


def resolve_tz(tz_name: str) -> tzinfo | None:
    if not tz_name:
        return datetime.now().astimezone().tzinfo
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return datetime.now().astimezone().tzinfo


def make_bar(pct: int, width: int = 10) -> str:
    filled = max(0, min(width, round(pct * width / 100)))
    return "█" * filled + "░" * (width - filled)


def format_reset(iso_str: str | None, tz: tzinfo | None, now: datetime | None = None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(tz)
        ref = now.astimezone(tz) if now else datetime.now(tz)
        secs = int((dt - ref).total_seconds())
        if secs <= 0:
            delta = "<1m"
        elif secs < 3600:
            delta = f"{secs // 60}m"
        elif secs < 86400:
            h, rem = divmod(secs // 60, 60)
            delta = f"{h}h {rem:02d}m"
        else:
            d, rem = divmod(secs // 3600, 24)
            delta = f"{d}d {rem}h"
        when = dt.strftime("%H:%M") if secs < 86400 else dt.strftime("%d/%m %H:%M")
        return f" ({delta} · {when})"
    except Exception:
        return ""


def _display_pct(window: QuotaWindow, display_mode: str) -> int:
    if display_mode == "used":
        return max(0, min(100, 100 - window.remaining_pct))
    return window.remaining_pct


def _short_value(result: ProviderResult, display_mode: str) -> str:
    if not result.available:
        return "--"
    if result.balance is not None:
        return f"${result.balance.total:.2f}"
    if result.sections and result.sections[0].windows:
        return f"{_display_pct(result.sections[0].windows[0], display_mode)}%"
    return "--"


def _severity(results: list[ProviderResult], cfg: dict[str, Any]) -> str:
    if not any(r.available for r in results):
        return "offline"
    thresholds = cfg.get("thresholds", {})
    warn_pct = float(thresholds.get("warn_pct", 20))
    crit_pct = float(thresholds.get("crit_pct", 10))
    warn_usd = float(thresholds.get("warn_usd", 2.0))
    crit_usd = float(thresholds.get("crit_usd", 0.5))

    rem_pcts = [
        w.remaining_pct
        for r in results
        if r.available
        for s in r.sections
        for w in s.windows
    ]
    balances = [
        r.balance.total
        for r in results
        if r.available and r.balance is not None
    ]

    if any(p < crit_pct for p in rem_pcts) or any(b < crit_usd for b in balances):
        return "crit"
    if any(p < warn_pct for p in rem_pcts) or any(b < warn_usd for b in balances):
        return "warn"
    return "ok"


def _format_provider_lines(
    result: ProviderResult,
    cfg: dict[str, Any],
    tz: tzinfo | None,
    now: datetime | None = None,
) -> list[str]:
    loc = LABELS.get(str(cfg.get("locale", "en")), LABELS["en"])
    display_mode = str(cfg.get("display_mode", "remaining"))
    bar_width = int(cfg.get("bar_width", 10))
    lines: list[str] = []

    if result.balance is not None or (not result.sections and not result.available):
        lines.append(result.name)
        if not result.available or result.balance is None:
            lines.append(f"  {loc['unavailable']}")
            return lines
        bal = result.balance
        lines.append(f"  {loc['balance']:<8} {bal.total:.2f} {bal.currency}")
        if bal.granted > 0:
            lines.append(
                f"  {loc['detail']:<8} {bal.topped_up:.2f} {loc['topped']} · {bal.granted:.2f} {loc['bonus']}"
            )
        return lines

    for idx, section in enumerate(result.sections):
        if idx > 0:
            lines.append("")
        lines.append(section.title)
        for win in section.windows:
            label = loc.get(win.label, win.label)
            val = _display_pct(win, display_mode)
            rst = format_reset(win.reset_at, tz, now=now)
            lines.append(f"  {label:<8} {make_bar(val, bar_width)} {val:>3}%{rst}")
    return lines


def render_waybar_payload(
    results: list[ProviderResult],
    cfg: dict[str, Any],
    updated_hhmm: str,
    now: datetime | None = None,
    include_names: bool = False,
) -> dict[str, str]:
    loc = LABELS.get(str(cfg.get("locale", "en")), LABELS["en"])
    display_mode = str(cfg.get("display_mode", "remaining"))
    tz = resolve_tz(str(cfg.get("timezone", "")))

    if len(results) == 1 and not include_names:
        text = _short_value(results[0], display_mode)
    else:
        parts = [f"{r.name.split()[0]} {_short_value(r, display_mode)}" for r in results]
        text = " · ".join(parts)

    lines: list[str] = []
    for idx, res in enumerate(results):
        if idx > 0:
            lines.append("")
        lines.extend(_format_provider_lines(res, cfg, tz, now=now))

    lines.append("")
    lines.append(f"{loc['updated']}: {updated_hhmm}  ({loc['click']})")

    tooltip = "<tt>" + html.escape("\n".join(lines)) + "</tt>"
    return {
        "text": text,
        "tooltip": tooltip,
        "class": _severity(results, cfg),
    }


def dumps_waybar(payload: dict[str, str]) -> str:
    return json.dumps(payload, ensure_ascii=False)
