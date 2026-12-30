"""Claude Code quota provider using local OAuth credentials."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any

from .base import ProviderResult, ProviderSection, QuotaWindow

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"


def parse_claude_payload(data: dict[str, Any]) -> ProviderResult:
    windows: list[QuotaWindow] = []
    for api_key, label in (("five_hour", "5h"), ("seven_day", "weekly")):
        obj = data.get(api_key)
        if isinstance(obj, dict) and obj.get("utilization") is not None:
            remaining = max(0, min(100, round(100.0 - float(obj["utilization"]))))
            windows.append(
                QuotaWindow(
                    label=label,
                    remaining_pct=remaining,
                    reset_at=obj.get("resets_at"),
                )
            )
    sections = [ProviderSection(title="Claude Code", windows=windows)] if windows else []
    return ProviderResult(
        id="claude",
        name="Claude Code",
        available=bool(sections),
        sections=sections,
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    creds_path = Path(str(cfg.get("credentials_path", "~/.claude/.credentials.json"))).expanduser()
    timeout = int(cfg.get("timeout", 10))
    try:
        creds = json.loads(creds_path.read_text(encoding="utf-8"))
        token = creds["claudeAiOauth"]["accessToken"]
        req = urllib.request.Request(
            USAGE_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "anthropic-beta": "oauth-2025-04-20",
                "User-Agent": "claude-code/2.0",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_claude_payload(data)
    except Exception:
        return ProviderResult(id="claude", name="Claude Code", available=False)
