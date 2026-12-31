"""Configuration loader with XDG defaults."""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": ["antigravity", "claude", "deepseek"],
    "display_mode": "remaining",
    "bar_metric": "lowest",
    "timezone": "",
    "cache_ttl": 25,
    "bar_width": 10,
    "locale": "en",
    "signal": 9,
    "tooltip_scope": "all",
    "rich_tooltip": True,
    "thresholds": {
        "warn_pct": 20,
        "crit_pct": 10,
        "warn_usd": 2.0,
        "crit_usd": 0.5,
    },
    "notifications": {
        "enabled": False,
        "on_warn": True,
        "on_crit": True,
        "on_reset": True,
    },
    "providers": {
        "antigravity": {
            "binary": "agy",
            "dashboard_url": "",
            "timeout": 12,
        },
        "claude": {
            "credentials_path": "~/.claude/.credentials.json",
            "binary": "claude",
            "auto_refresh_cli": False,
            "dashboard_url": "",
            "timeout": 10,
        },
        "deepseek": {
            "env_var": "DEEPSEEK_API_KEY",
            "scan_shell_rc": True,
            "currency": "",
            "dashboard_url": "",
            "timeout": 10,
        },
        "openrouter": {
            "env_var": "OPENROUTER_API_KEY",
            "scan_shell_rc": True,
            "dashboard_url": "",
            "timeout": 10,
        },
        "codex": {
            "auth_path": "~/.codex/auth.json",
            "dashboard_url": "",
            "timeout": 10,
        },
        "copilot": {
            "env_var": "COPILOT_GITHUB_TOKEN",
            "scan_shell_rc": True,
            "dashboard_url": "",
            "timeout": 10,
        },
        "moonshot": {
            "env_var": "MOONSHOT_API_KEY",
            "scan_shell_rc": True,
            "base_url": "https://api.moonshot.ai",
            "currency": "",
            "dashboard_url": "",
            "timeout": 10,
        },
        "siliconflow": {
            "env_var": "SILICONFLOW_API_KEY",
            "scan_shell_rc": True,
            "base_url": "https://api.siliconflow.com",
            "currency": "",
            "dashboard_url": "",
            "timeout": 10,
        },
        "openai_costs": {
            "env_var": "OPENAI_ADMIN_KEY",
            "scan_shell_rc": True,
            "monthly_budget_usd": 0.0,
            "dashboard_url": "",
            "timeout": 10,
        },
        "ollama": {
            "host": "http://127.0.0.1:11434",
            "dashboard_url": "",
            "timeout": 2,
        },
    },
}


def default_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "waybar-aibar" / "config.toml"


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path).expanduser() if path else default_config_path()
    if not cfg_path.is_file():
        return copy.deepcopy(DEFAULT_CONFIG)
    with cfg_path.open("rb") as f:
        user_cfg = tomllib.load(f)
    return _deep_merge(DEFAULT_CONFIG, user_cfg)
