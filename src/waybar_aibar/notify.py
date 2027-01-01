"""Desktop notifications on quota threshold transitions and window resets."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable

from .cache import atomic_write_json, locked_file, read_private_json, state_path_for_config
from .providers.base import ProviderResult, balance_thresholds, currency_symbol

MESSAGES = {
    "en": {
        "crit": "{name} quota critical ({val})",
        "warn": "{name} quota low ({val})",
        "reset": "{name} quota refreshed to {pct}%",
    },
    "pt": {
        "crit": "{name}: quota crítica ({val})",
        "warn": "{name}: quota baixa ({val})",
        "reset": "{name}: quota renovada para {pct}%",
    },
}


def _provider_severity(result: ProviderResult, cfg: dict[str, Any]) -> str:
    if not result.available:
        return "offline"
    if result.balance is not None and result.balance.total <= 0:
        return "crit"
    thresholds = cfg.get("thresholds", {})
    warn_pct = float(thresholds.get("warn_pct", 20))
    crit_pct = float(thresholds.get("crit_pct", 10))
    total = warn_bal = crit_bal = None
    if result.balance is not None:
        total = result.balance.total
        warn_bal, crit_bal = balance_thresholds(result.balance.currency, thresholds)

    pcts = [w.remaining_pct for s in result.sections for w in s.windows]
    if any(p < crit_pct for p in pcts) or (crit_bal is not None and total < crit_bal):
        return "crit"
    if any(p < warn_pct for p in pcts) or (warn_bal is not None and total < warn_bal):
        return "warn"
    return "ok"


def _default_sender(urgency: str, title: str, body: str) -> None:
    try:
        subprocess.run(
            ["notify-send", "-u", urgency, "-a", "waybar-aibar", "--", title, body],
            check=False,
            timeout=3,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def process_notifications(
    results: list[ProviderResult],
    cfg: dict[str, Any],
    state_path: Path | None = None,
    sender: Callable[[str, str, str], None] | None = None,
    config_path: str | Path | None = None,
) -> list[tuple[str, str]]:
    notif_cfg = cfg.get("notifications", {})
    if not notif_cfg.get("enabled", False):
        return []

    target = state_path or state_path_for_config(config_path)
    pending: list[tuple[str, str]] = []
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with locked_file(target.with_suffix(".lock")):
            prev_state = read_private_json(target)
            if not isinstance(prev_state, dict):
                prev_state = {}
            next_state = dict(prev_state)
            staged: list[tuple[str, str]] = []
            for res in results:
                # Keep the last known state through transient failures.
                if not res.available:
                    continue
                staged.extend(_evaluate(res, cfg, prev_state, next_state))
            atomic_write_json(target, next_state)
            # Only notify once the new state is persisted, to avoid repeats.
            pending = staged
    except OSError:
        pass

    emit = sender or _default_sender
    for urgency, msg in pending:
        emit(urgency, "waybar-aibar", msg)
    return pending


def _evaluate(
    res: ProviderResult,
    cfg: dict[str, Any],
    prev_state: dict[str, Any],
    next_state: dict[str, Any],
) -> list[tuple[str, str]]:
    notif_cfg = cfg.get("notifications", {})
    loc = MESSAGES.get(str(cfg.get("locale", "en")), MESSAGES["en"])
    sev = _provider_severity(res, cfg)
    windows = {
        f"{section.title}::{win.label}": win.remaining_pct
        for section in res.sections
        for win in section.windows
    }
    min_pct = min(windows.values()) if windows else None
    prev = prev_state.get(res.id) or {}
    prev_sev = prev.get("severity")
    prev_windows = prev.get("windows") or {}
    out: list[tuple[str, str]] = []

    val_label = (
        f"{currency_symbol(res.balance.currency)}{res.balance.total:.2f}"
        if res.balance is not None
        else (f"{min_pct}%" if min_pct is not None else "")
    )
    if sev == "crit" and prev_sev != "crit" and notif_cfg.get("on_crit", True) and val_label:
        out.append(("critical", loc["crit"].format(name=res.name, val=val_label)))
    elif (
        sev == "warn"
        and prev_sev not in ("warn", "crit")
        and notif_cfg.get("on_warn", True)
        and val_label
    ):
        out.append(("normal", loc["warn"].format(name=res.name, val=val_label)))

    refreshed = [
        pct
        for key, pct in windows.items()
        if pct >= 98 and prev_windows.get(key) is not None and prev_windows[key] <= 70
    ]
    if refreshed and notif_cfg.get("on_reset", True):
        out.append(("low", loc["reset"].format(name=res.name, pct=min(refreshed))))

    next_state[res.id] = {"severity": sev, "min_pct": min_pct, "windows": windows}
    return out
