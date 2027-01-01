"""GitHub Copilot quota provider."""

from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from .base import ProviderResult, ProviderSection, QuotaWindow, resolve_api_key, safe_urlopen, status_note_for_exception

COPILOT_USER_URL = "https://api.github.com/copilot_internal/user"


def _token_from_editor_config() -> str:
    for rel in (".config/github-copilot/apps.json", ".config/github-copilot/hosts.json"):
        path = Path.home() / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for key, entry in data.items():
            if key != "github.com" and not key.startswith("github.com:"):
                continue
            if isinstance(entry, dict) and entry.get("oauth_token"):
                return str(entry["oauth_token"]).strip()
    return ""


def _token_from_gh() -> str:
    # gh echoes GITHUB_TOKEN when set, which would defeat the lookup order.
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    try:
        return subprocess.check_output(
            ["gh", "auth", "token", "--hostname", "github.com"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
            env=env,
        ).strip()
    except Exception:
        return ""


def _resolve_copilot_token(cfg: dict[str, Any]) -> str:
    env_var = str(cfg.get("env_var", "COPILOT_GITHUB_TOKEN"))
    scan_rc = bool(cfg.get("scan_shell_rc", True))
    if env_var != "GITHUB_TOKEN":
        token = resolve_api_key(env_var, scan_shell_rc=scan_rc)
        if token:
            return token
    return (
        _token_from_editor_config()
        or _token_from_gh()
        or resolve_api_key("GITHUB_TOKEN", scan_shell_rc=scan_rc)
    )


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
                    reset_at=prem.get("reset_date") or data.get("quota_reset_date"),
                )
            )

    for key in ("chat", "completions"):
        snap = snapshots.get(key)
        if isinstance(snap, dict) and not snap.get("unlimited") and snap.get("percent_remaining") is not None:
            pct = max(0, min(100, round(float(snap["percent_remaining"]))))
            windows.append(QuotaWindow(label=key, remaining_pct=pct, reset_at=snap.get("reset_date") or data.get("quota_reset_date")))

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
        return ProviderResult(id="copilot", name="Copilot", available=False, status_note="missing_creds")
    try:
        req = urllib.request.Request(
            COPILOT_USER_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "waybar-aibar",
            },
        )
        with safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_copilot_payload(data)
    except Exception as exc:
        return ProviderResult(id="copilot", name="Copilot", available=False, status_note=status_note_for_exception(exc))
