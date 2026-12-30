"""Desktop notifications on quota threshold transitions and window resets."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable

from .providers.base import ProviderResult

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


def default_state_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        return Path(runtime) / "waybar-aibar-state.json"
    return Path("/tmp") / f"waybar-aibar-{os.getuid()}-state.json"


def _provider_severity(result: ProviderResult, cfg: dict[str, Any]) -> str:
    if not result.available:
        return "offline"
    thresholds = cfg.get("thresholds", {})
    warn_pct = float(thresholds.get("warn_pct", 20))
    crit_pct = float(thresholds.get("crit_pct", 10))
    warn_usd = float(thresholds.get("warn_usd", 2.0))
    crit_usd = float(thresholds.get("crit_usd", 0.5))

    pcts = [w.remaining_pct for s in result.sections for w in s.windows]
    if any(p < crit_pct for p in pcts) or (result.balance is not None and result.balance.total < crit_usd):
        return "crit"
    if any(p < warn_pct for p in pcts) or (result.balance is not None and result.balance.total < warn_usd):
        return "warn"
    return "ok"


def _default_sender(urgency: str, title: str, body: str) -> None:
    subprocess.run(
        ["notify-send", "-u", urgency, "-a", "waybar-aibar", title, body],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def process_notifications(
    results: list[ProviderResult],
    cfg: dict[str, Any],
    state_path: Path | None = None,
    sender: Callable[[str, str, str], None] | None = None,
) -> list[tuple[str, str]]:
    notif_cfg = cfg.get("notifications", {})
    if not notif_cfg.get("enabled", False):
        return []

    target = state_path or default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    prev_state: dict[str, dict[str, Any]] = {}
    if target.is_file():
        try:
            prev_state = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            prev_state = {}

    loc = MESSAGES.get(str(cfg.get("locale", "en")), MESSAGES["en"])
    emit = sender or _default_sender
    sent: list[tuple[str, str]] = []
    next_state: dict[str, dict[str, Any]] = {}

    for res in results:
        sev = _provider_severity(res, cfg)
        pcts = [w.remaining_pct for s in res.sections for w in s.windows]
        min_pct = min(pcts) if pcts else None
        prev = prev_state.get(res.id, {})
        prev_sev = prev.get("severity")
        prev_min = prev.get("min_pct")

        if res.available:
            val_label = (
                f"${res.balance.total:.2f}"
                if res.balance is not None
                else (f"{min_pct}%" if min_pct is not None else "")
            )
            if sev == "crit" and prev_sev != "crit" and notif_cfg.get("on_crit", True) and val_label:
                msg = loc["crit"].format(name=res.name, val=val_label)
                emit("critical", "waybar-aibar", msg)
                sent.append(("critical", msg))
            elif (
                sev == "warn"
                and prev_sev not in ("warn", "crit")
                and notif_cfg.get("on_warn", True)
                and val_label
            ):
                msg = loc["warn"].format(name=res.name, val=val_label)
                emit("normal", "waybar-aibar", msg)
                sent.append(("normal", msg))

            if (
                notif_cfg.get("on_reset", True)
                and prev_min is not None
                and min_pct is not None
                and prev_min <= 70
                and min_pct >= 98
            ):
                msg = loc["reset"].format(name=res.name, pct=min_pct)
                emit("low", "waybar-aibar", msg)
                sent.append(("low", msg))

        next_state[res.id] = {"severity": sev, "min_pct": min_pct}

    try:
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(next_state, f, ensure_ascii=False)
        os.replace(tmp, target)
    except Exception:
        pass

    return sent
