"""Configuration loader with XDG defaults."""

from __future__ import annotations

import copy
import math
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


class ConfigError(ValueError):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return _is_int(value) or (isinstance(value, float) and math.isfinite(value))


def validate_config(cfg: dict[str, Any]) -> dict[str, Any]:
    enabled = cfg.get("enabled")
    _require(
        isinstance(enabled, list) and all(isinstance(x, str) and x.strip() for x in enabled),
        "enabled must be a list of non-empty strings",
    )
    for key in ("display_mode", "bar_metric", "tooltip_scope", "locale"):
        _require(isinstance(cfg.get(key), str), f"{key} must be a string")
    for key, minimum in (("cache_ttl", 0), ("bar_width", 1)):
        _require(_is_int(cfg.get(key)) and cfg[key] >= minimum, f"{key} must be an integer >= {minimum}")
    _require(_is_int(cfg.get("signal")) and 1 <= cfg["signal"] <= 31, "signal must be an integer from 1 to 31")
    _require(isinstance(cfg.get("rich_tooltip"), bool), "rich_tooltip must be a boolean")

    for name in ("thresholds", "notifications", "providers"):
        _require(isinstance(cfg.get(name), dict), f"{name} must be a table")

    thresholds = cfg["thresholds"]
    for unit, upper in (("pct", 100), ("usd", math.inf), ("cny", math.inf)):
        crit_key, warn_key = f"crit_{unit}", f"warn_{unit}"
        for key in (crit_key, warn_key):
            if key in thresholds:
                value = thresholds[key]
                _require(
                    _is_number(value) and 0 <= value <= upper,
                    f"thresholds.{key} is not a valid number",
                )
        if crit_key in thresholds and warn_key in thresholds:
            _require(
                thresholds[crit_key] <= thresholds[warn_key],
                f"thresholds.{crit_key} must not exceed thresholds.{warn_key}",
            )

    for key, value in cfg["notifications"].items():
        if key in ("enabled", "on_warn", "on_crit", "on_reset"):
            _require(isinstance(value, bool), f"notifications.{key} must be a boolean")

    for pid, provider in cfg["providers"].items():
        _require(isinstance(provider, dict), f"providers.{pid} must be a table")
        if "timeout" in provider:
            _require(
                _is_number(provider["timeout"]) and provider["timeout"] > 0,
                f"providers.{pid}.timeout must be a number > 0",
            )
    return cfg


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
        return validate_config(copy.deepcopy(DEFAULT_CONFIG))
    with cfg_path.open("rb") as f:
        user_cfg = tomllib.load(f)
    return validate_config(_deep_merge(DEFAULT_CONFIG, user_cfg))
