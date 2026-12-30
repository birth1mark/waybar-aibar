"""GitHub Copilot quota provider."""

from __future__ import annotations

import json
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from .base import ProviderResult, ProviderSection, QuotaWindow, resolve_api_key

COPILOT_USER_URL = "https://api.github.com/copilot_internal/user"


def _resolve_copilot_token(cfg: dict[str, Any]) -> str:
    env_var = str(cfg.get("env_var", "COPILOT_GITHUB_TOKEN"))
    scan_rc = bool(cfg.get("scan_shell_rc", True))
    for var in (env_var, "GITHUB_TOKEN"):
        tok = resolve_api_key(var, scan_shell_rc=scan_rc)
        if tok:
            return tok

    for rel in (".config/github-copilot/apps.json", ".config/github-copilot/hosts.json"):
        path = Path.home() / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for entry in data.values():
                    if isinstance(entry, dict) and entry.get("oauth_token"):
                        return str(entry["oauth_token"]).strip()
        except Exception:
            continue

    try:
        out = subprocess.check_output(
            ["gh", "auth", "token"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return ""


def parse_copilot_payload(data: dict[str, Any]) -> ProviderResult:
    snapshots = data.get("quota_snapshots")
    if not isinstance(snapshots, dict):
        return ProviderResult(id="copilot", name="Copilot", available=False)

    windows: list[QuotaWindow] = []
    prem = snapshots.get("premium_interactions")
    if isinstance(prem, dict):
        if prem.get("unlimited"):
            pct = 100
        elif prem.get("percent_remaining") is not None:
            pct = max(0, min(100, round(float(prem["percent_remaining"]))))
        else:
            pct = None
        if pct is not None:
            windows.append(
                QuotaWindow(
                    label="premium",
                    remaining_pct=pct,
                    reset_at=prem.get("reset_date"),
                )
            )

    for key in ("chat", "completions"):
        snap = snapshots.get(key)
        if isinstance(snap, dict) and not snap.get("unlimited") and snap.get("percent_remaining") is not None:
            pct = max(0, min(100, round(float(snap["percent_remaining"]))))
            windows.append(QuotaWindow(label=key, remaining_pct=pct, reset_at=snap.get("reset_date")))

    sections = [ProviderSection(title="GitHub Copilot", windows=windows)] if windows else []
    return ProviderResult(
        id="copilot",
        name="Copilot",
        available=bool(sections),
        sections=sections,
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    timeout = int(cfg.get("timeout", 10))
    token = _resolve_copilot_token(cfg)
    if not token:
        return ProviderResult(id="copilot", name="Copilot", available=False)
    try:
        req = urllib.request.Request(
            COPILOT_USER_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "waybar-aibar",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_copilot_payload(data)
    except Exception:
        return ProviderResult(id="copilot", name="Copilot", available=False)
