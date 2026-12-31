"""Bundled icons and default config template initialization."""

from __future__ import annotations

import os
import shutil
from importlib import resources
from pathlib import Path

DEFAULT_CONFIG_TOML = """# waybar-aibar configuration
# Copy to ~/.config/waybar-aibar/config.toml

enabled = ["antigravity", "claude", "deepseek"]
display_mode = "remaining" # "remaining" | "used"
bar_metric = "lowest"      # "lowest" | "primary" | "5h" | "weekly"
timezone = ""              # IANA timezone (e.g. "Europe/Lisbon"), empty = system local
cache_ttl = 25             # Shared cache lifetime in seconds across Waybar modules
bar_width = 10             # Unicode progress bar width in tooltip
locale = "en"              # "en" | "pt"
signal = 9                 # RTMIN+<signal> sent to Waybar on --refresh
tooltip_scope = "all"      # "all" (unified dashboard on hover) | "provider" (per-icon only)
rich_tooltip = true        # Pango colored progress bars and headings inside tooltip

[thresholds]
warn_pct = 20              # Warning when remaining % falls below this (or used % >= 100 - warn_pct)
crit_pct = 10              # Critical when remaining % falls below this
warn_usd = 2.00            # Warning when a USD balance falls below this amount
crit_usd = 0.50            # Critical when API balance falls below this amount
# warn_cny = 15.00         # Optional: warning level for CNY balances
# crit_cny = 4.00          # Optional: critical level for CNY balances

[notifications]
enabled = false            # Send desktop notifications via notify-send on state transitions
on_warn = true
on_crit = true
on_reset = true

[providers.antigravity]
binary = "agy"
timeout = 12

[providers.claude]
credentials_path = "~/.claude/.credentials.json"
binary = "claude"
auto_refresh_cli = false   # Opt-in: delegate OAuth refresh to claude CLI on expiry
timeout = 10

[providers.deepseek]
env_var = "DEEPSEEK_API_KEY"
scan_shell_rc = true
currency = ""              # "" = automatic (funded balance, USD first) | "USD" | "CNY"
timeout = 10

[providers.openrouter]
env_var = "OPENROUTER_API_KEY"
scan_shell_rc = true
timeout = 10

[providers.codex]
auth_path = "~/.codex/auth.json"
timeout = 10

[providers.copilot]
env_var = "COPILOT_GITHUB_TOKEN"
scan_shell_rc = true
timeout = 10

[providers.moonshot]
env_var = "MOONSHOT_API_KEY"
scan_shell_rc = true
base_url = "https://api.moonshot.ai"
currency = ""              # "" = CNY if base_url contains ".cn", otherwise USD
timeout = 10

[providers.siliconflow]
env_var = "SILICONFLOW_API_KEY"
scan_shell_rc = true
base_url = "https://api.siliconflow.com"
currency = ""              # "" = CNY if base_url contains ".cn", otherwise USD
timeout = 10

[providers.openai_costs]
env_var = "OPENAI_ADMIN_KEY"
scan_shell_rc = true
monthly_budget_usd = 0.0
timeout = 10

[providers.ollama]
host = "http://127.0.0.1:11434"
timeout = 2
"""


def default_waybar_icons_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "waybar" / "icons"


def iter_icon_files() -> list[tuple[str, bytes]]:
    found: dict[str, bytes] = {}
    try:
        pkg_icons = resources.files("waybar_aibar").joinpath("assets", "icons")
        for entry in pkg_icons.iterdir():
            if entry.name.endswith(".svg"):
                found[entry.name] = entry.read_bytes()
    except Exception:
        pass

    if not found:
        for fallback in (
            Path("/usr/share/waybar-aibar/icons"),
            Path(__file__).resolve().parent / "assets" / "icons",
        ):
            if fallback.is_dir():
                for p in sorted(fallback.glob("*.svg")):
                    found[p.name] = p.read_bytes()
                if found:
                    break

    return sorted(found.items(), key=lambda kv: kv[0])


def init_user_setup(
    force: bool = False,
    config_path: Path | None = None,
    waybar_icons_dir: Path | None = None,
) -> dict[str, object]:
    from .config import default_config_path

    cfg_target = config_path or default_config_path()
    icons_target = waybar_icons_dir or default_waybar_icons_dir()

    cfg_target.parent.mkdir(parents=True, exist_ok=True)
    icons_target.mkdir(parents=True, exist_ok=True)

    config_created = False
    if force or not cfg_target.exists():
        example = Path(__file__).resolve().parents[2] / "config.example.toml"
        if example.is_file():
            shutil.copyfile(example, cfg_target)
        else:
            cfg_target.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")
        config_created = True

    copied: list[str] = []
    skipped: list[str] = []
    for name, raw in iter_icon_files():
        dest = icons_target / name
        if force or not dest.exists():
            dest.write_bytes(raw)
            copied.append(name)
        else:
            skipped.append(name)

    return {
        "config_path": str(cfg_target),
        "config_created": config_created,
        "icons_dir": str(icons_target),
        "icons_copied": copied,
        "icons_skipped": skipped,
    }
