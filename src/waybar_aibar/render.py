"""Output formatters for Waybar, Polybar, plain text, and JSON export."""

from __future__ import annotations

import html
import json
from datetime import datetime, tzinfo
from typing import Any
from zoneinfo import ZoneInfo

from .providers.base import ProviderResult, QuotaWindow, balance_thresholds, currency_symbol

LABELS = {
    "en": {
        "weekly": "Weekly",
        "premium": "Premium",
        "monthly": "Monthly",
        "balance": "Balance",
        "detail": "Detail",
        "topped": "topped up",
        "bonus": "bonus",
        "unavailable": "unavailable",
        "token_expired": "token expired (run claude)",
        "missing_creds": "not logged in",
        "rate_limited": "rate limited",
        "auth_error": "auth failed",
        "network_error": "network error",
        "cli_missing": "CLI not found",
        "tls_error": "TLS error",
        "updated": "Updated",
        "hint": "L-click: refresh · R-click: dashboard",
    },
    "pt": {
        "weekly": "Semanal",
        "premium": "Premium",
        "monthly": "Mensal",
        "balance": "Saldo",
        "detail": "Detalhe",
        "topped": "carregado",
        "bonus": "bónus",
        "unavailable": "indisponível",
        "token_expired": "token expirado (executa claude)",
        "missing_creds": "sem sessão",
        "rate_limited": "limite de pedidos",
        "auth_error": "erro de autenticação",
        "network_error": "erro de rede",
        "cli_missing": "CLI não encontrado",
        "tls_error": "erro TLS",
        "updated": "Atualizado",
        "hint": "Clique: atualizar · Direito: painel",
    },
}

PALETTE = {
    "ok": "#86a789",
    "warn": "#d4a373",
    "crit": "#e06c75",
    "track": "#3f3f46",
    "title": "#fafafa",
    "muted": "#a1a1aa",
    "dim": "#71717a",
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


def _pick_window(result: ProviderResult, bar_metric: str) -> QuotaWindow | None:
    windows = [w for s in result.sections for w in s.windows]
    if not windows:
        return None
    if bar_metric == "lowest":
        return min(windows, key=lambda w: w.remaining_pct)
    if bar_metric in ("5h", "weekly"):
        matched = [w for w in windows if w.label == bar_metric]
        if matched:
            return min(matched, key=lambda w: w.remaining_pct)
    return windows[0]


def _short_value(result: ProviderResult, cfg: dict[str, Any]) -> str:
    if not result.available:
        return "--"
    if result.short_override is not None:
        return result.short_override
    if result.balance is not None:
        return f"{currency_symbol(result.balance.currency)}{result.balance.total:.2f}"
    bar_metric = str(cfg.get("bar_metric", "lowest"))
    display_mode = str(cfg.get("display_mode", "remaining"))
    picked = _pick_window(result, bar_metric)
    if picked is not None:
        return f"{_display_pct(picked, display_mode)}%"
    return "--"


def _pct_color(remaining_pct: int, cfg: dict[str, Any]) -> str:
    thresholds = cfg.get("thresholds", {})
    warn_pct = float(thresholds.get("warn_pct", 20))
    crit_pct = float(thresholds.get("crit_pct", 10))
    if remaining_pct < crit_pct:
        return PALETTE["crit"]
    if remaining_pct < warn_pct:
        return PALETTE["warn"]
    return PALETTE["ok"]


def _balance_level(total: float, currency: str, cfg: dict[str, Any]) -> str:
    warn, crit = balance_thresholds(currency, cfg.get("thresholds", {}))
    if total <= 0:
        return "crit"
    if crit is not None and total < crit:
        return "crit"
    if warn is not None and total < warn:
        return "warn"
    return "ok"


def _severity(results: list[ProviderResult], cfg: dict[str, Any]) -> str:
    if not any(r.available for r in results):
        return "offline"
    thresholds = cfg.get("thresholds", {})
    warn_pct = float(thresholds.get("warn_pct", 20))
    crit_pct = float(thresholds.get("crit_pct", 10))

    rem_pcts = [
        w.remaining_pct
        for r in results
        if r.available
        for s in r.sections
        for w in s.windows
    ]
    balance_levels = [
        _balance_level(r.balance.total, r.balance.currency, cfg)
        for r in results
        if r.available and r.balance is not None
    ]

    if any(p < crit_pct for p in rem_pcts) or "crit" in balance_levels:
        return "crit"
    if any(p < warn_pct for p in rem_pcts) or "warn" in balance_levels:
        return "warn"
    return "ok"


def _rich_bar(display_pct: int, remaining_pct: int, width: int, cfg: dict[str, Any]) -> str:
    filled = max(0, min(width, round(display_pct * width / 100)))
    empty = width - filled
    color = _pct_color(remaining_pct, cfg)
    parts: list[str] = []
    if filled > 0:
        parts.append(f'<span foreground="{color}">{"█" * filled}</span>')
    if empty > 0:
        parts.append(f'<span foreground="{PALETTE["track"]}">{"░" * empty}</span>')
    return "".join(parts)


def _format_provider_lines(
    result: ProviderResult,
    cfg: dict[str, Any],
    tz: tzinfo | None,
    now: datetime | None = None,
    rich: bool = True,
    highlighted: bool = False,
) -> list[str]:
    loc = LABELS.get(str(cfg.get("locale", "en")), LABELS["en"])
    display_mode = str(cfg.get("display_mode", "remaining"))
    bar_width = int(cfg.get("bar_width", 10))
    lines: list[str] = []
    prefix = "▸ " if highlighted else ""

    def _title(text: str) -> str:
        safe = html.escape(prefix + text)
        if not rich:
            return safe
        return f'<b><span foreground="{PALETTE["title"]}">{safe}</span></b>'

    if result.balance is not None or (not result.sections and not result.available) or (
        not result.sections and result.detail_rows
    ):
        lines.append(_title(result.name))
        if not result.available:
            note_txt = loc.get(result.status_note, result.status_note) if result.status_note else loc["unavailable"]
            msg = html.escape(f"  {note_txt}")
            col = PALETTE["warn"] if result.status_note in ("token_expired", "auth_error") else PALETTE["dim"]
            if result.status_note == "tls_error":
                col = PALETTE["crit"]
            lines.append(f'<span foreground="{col}">{msg}</span>' if rich else msg)
            return lines
        if result.balance is not None:
            bal = result.balance
            val_txt = html.escape(f"{bal.total:.2f} {bal.currency}")
            lbl_txt = html.escape(f"  {loc['balance']:<8} ")
            if rich:
                col = PALETTE[_balance_level(bal.total, bal.currency, cfg)]
                lines.append(
                    f'<span foreground="{PALETTE["muted"]}">{lbl_txt}</span>'
                    f'<b><span foreground="{col}">{val_txt}</span></b>'
                )
            else:
                lines.append(f"{lbl_txt}{val_txt}")
            if bal.granted > 0:
                det = html.escape(
                    f"  {loc['detail']:<8} {bal.topped_up:.2f} {loc['topped']} · {bal.granted:.2f} {loc['bonus']}"
                )
                lines.append(f'<span foreground="{PALETTE["muted"]}">{det}</span>' if rich else det)
        for row_k, row_v in result.detail_rows:
            k_s = html.escape(f"  {row_k:<10} ")
            v_s = html.escape(row_v)
            if rich:
                lines.append(
                    f'<span foreground="{PALETTE["muted"]}">{k_s}</span>'
                    f'<span foreground="{PALETTE["title"]}">{v_s}</span>'
                )
            else:
                lines.append(f"{k_s}{v_s}")
        return lines

    for idx, section in enumerate(result.sections):
        if idx > 0:
            lines.append("")
        lines.append(_title(section.title))
        for win in section.windows:
            label = loc.get(win.label, win.label)
            val = _display_pct(win, display_mode)
            rst = format_reset(win.reset_at, tz, now=now)
            if rich:
                lbl_s = html.escape(f"  {label:<8} ")
                bar_s = _rich_bar(val, win.remaining_pct, bar_width, cfg)
                pct_s = html.escape(f" {val:>3}%")
                rst_s = html.escape(rst)
                col = _pct_color(win.remaining_pct, cfg)
                line = (
                    f'<span foreground="{PALETTE["muted"]}">{lbl_s}</span>'
                    f"{bar_s}"
                    f'<b><span foreground="{col}">{pct_s}</span></b>'
                )
                if rst_s:
                    line += f'<span foreground="{PALETTE["muted"]}">{rst_s}</span>'
                lines.append(line)
            else:
                lines.append(html.escape(f"  {label:<8} {make_bar(val, bar_width)} {val:>3}%{rst}"))

    for row_k, row_v in result.detail_rows:
        k_s = html.escape(f"  {row_k:<8} ")
        v_s = html.escape(row_v)
        if rich:
            lines.append(
                f'<span foreground="{PALETTE["muted"]}">{k_s}</span>'
                f'<span foreground="{PALETTE["title"]}">{v_s}</span>'
            )
        else:
            lines.append(f"{k_s}{v_s}")
    return lines


def render_waybar_payload(
    results: list[ProviderResult],
    cfg: dict[str, Any],
    updated_hhmm: str,
    now: datetime | None = None,
    include_names: bool = False,
    tooltip_results: list[ProviderResult] | None = None,
    highlight_id: str | None = None,
) -> dict[str, str]:
    loc = LABELS.get(str(cfg.get("locale", "en")), LABELS["en"])
    rich = bool(cfg.get("rich_tooltip", True))
    tz = resolve_tz(str(cfg.get("timezone", "")))

    if len(results) == 1 and not include_names:
        text = _short_value(results[0], cfg)
    else:
        parts = [
            f"{(r.name.strip().split() or [r.id or '?'])[0]} {_short_value(r, cfg)}" for r in results
        ]
        text = " · ".join(parts)

    tip_items = tooltip_results if tooltip_results is not None else results
    multi = len(tip_items) > 1
    lines: list[str] = []
    for idx, res in enumerate(tip_items):
        if idx > 0:
            lines.append("")
        is_hi = bool(multi and highlight_id and res.id == highlight_id)
        lines.extend(_format_provider_lines(res, cfg, tz, now=now, rich=rich, highlighted=is_hi))

    footer = html.escape(f"{loc['updated']}: {updated_hhmm}  ({loc['hint']})")
    lines.append("")
    lines.append(f'<span foreground="{PALETTE["dim"]}">{footer}</span>' if rich else footer)

    tooltip = "<tt>" + "\n".join(lines) + "</tt>"
    return {
        "text": html.escape(text),
        "tooltip": tooltip,
        "class": _severity(results, cfg),
    }


def render_plain(results: list[ProviderResult], cfg: dict[str, Any], include_names: bool = True) -> str:
    if len(results) == 1 and not include_names:
        return _short_value(results[0], cfg)
    return " · ".join(f"{r.name.split()[0]} {_short_value(r, cfg)}" for r in results)


def render_polybar(results: list[ProviderResult], cfg: dict[str, Any], include_names: bool = True) -> str:
    parts: list[str] = []
    for res in results:
        sev = _severity([res], cfg)
        val = _short_value(res, cfg)
        label = f"{res.name.split()[0]} {val}" if include_names or len(results) > 1 else val
        if sev in ("warn", "crit"):
            parts.append(f"%{{F{PALETTE[sev]}}}{label}%{{F-}}")
        elif sev == "offline":
            parts.append(f"%{{F{PALETTE['dim']}}}{label}%{{F-}}")
        else:
            parts.append(label)
    return " · ".join(parts)


def render_json_export(results: list[ProviderResult], cfg: dict[str, Any], updated_hhmm: str) -> str:
    return json.dumps(
        {
            "updated": updated_hhmm,
            "severity": _severity(results, cfg),
            "providers": [
                {**r.to_dict(), "short": _short_value(r, cfg)}
                for r in results
            ],
        },
        ensure_ascii=False,
    )


def dumps_waybar(payload: dict[str, str]) -> str:
    return json.dumps(payload, ensure_ascii=False)
