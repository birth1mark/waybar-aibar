"""Command-line interface for waybar-aibar."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import subprocess
import sys
import time
from datetime import datetime
from typing import Any

from . import __version__
from .assets import default_waybar_icons_dir, init_user_setup
from .cache import clear_cache, default_cache_path, get_or_fetch
from .config import default_config_path, load_config
from .notify import process_notifications
from .providers import PROVIDERS, fetch_provider, get_dashboard_url, list_providers
from .providers.base import ProviderResult
from .render import (
    _short_value,
    dumps_waybar,
    render_json_export,
    render_plain,
    render_polybar,
    render_waybar_payload,
    resolve_tz,
)


def _fetch_enabled(cfg: dict[str, Any], target_ids: list[str]) -> dict[str, Any]:
    tz = resolve_tz(str(cfg.get("timezone", "")))
    provider_cfgs = cfg.get("providers", {})

    def _run(pid: str) -> ProviderResult:
        return fetch_provider(pid, provider_cfgs.get(pid, {}))

    ordered_results: list[ProviderResult] = []
    results: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(target_ids))) as pool:
        future_map = {pid: pool.submit(_run, pid) for pid in target_ids}
        for pid in target_ids:
            res = future_map[pid].result()
            ordered_results.append(res)
            results[pid] = res.to_dict()

    process_notifications(ordered_results, cfg)

    return {
        "ts": time.time(),
        "updated": datetime.now(tz).strftime("%H:%M"),
        "providers": results,
    }


def _load_results(
    cfg: dict[str, Any], pid: str | None = None
) -> tuple[list[ProviderResult], list[ProviderResult], str]:
    enabled = [str(x) for x in cfg.get("enabled", [])]
    target_ids = list(dict.fromkeys(enabled + ([pid] if pid and pid not in enabled else [])))
    ttl = int(cfg.get("cache_ttl", 25))

    cached = get_or_fetch(ttl, lambda: _fetch_enabled(cfg, target_ids))
    raw_map = cached.get("providers", {})

    if pid and pid not in raw_map:
        cached = get_or_fetch(0, lambda: _fetch_enabled(cfg, target_ids))
        raw_map = cached.get("providers", {})

    def _to_res(item_id: str) -> ProviderResult:
        if item_id in raw_map:
            return ProviderResult.from_dict(raw_map[item_id])
        return ProviderResult(id=item_id, name=item_id, available=False)

    primary = [_to_res(pid)] if pid else [_to_res(p) for p in enabled]
    all_enabled = [_to_res(p) for p in enabled] if enabled else primary
    return primary, all_enabled, str(cached.get("updated", "--:--"))


def build_waybar_snippet(cfg: dict[str, Any]) -> str:
    enabled = [str(x) for x in cfg.get("enabled", []) if str(x) in PROVIDERS]
    sig = int(cfg.get("signal", 9))
    modules = [f"custom/ai-{pid}" for pid in enabled]

    json_obj: dict[str, Any] = {
        "group/ai-quota": {
            "orientation": "horizontal",
            "modules": modules,
        }
    }
    for pid in enabled:
        json_obj[f"custom/ai-{pid}"] = {
            "exec": f"waybar-aibar --provider {pid}",
            "return-type": "json",
            "interval": 300,
            "signal": sig,
            "on-click": "waybar-aibar --refresh",
            "on-click-right": f"waybar-aibar --open {pid}",
        }

    selectors = ",\n".join(f"#custom-ai-{pid}" for pid in enabled)
    hover_selectors = ",\n".join(f"#custom-ai-{pid}:hover" for pid in enabled)
    css_lines = [
        "#ai-quota {",
        "  background: transparent;",
        "  border: none;",
        "}",
        "",
        selectors + " {",
        "  padding: 0 7px 0 25px;",
        "  background-color: transparent;",
        "  background-repeat: no-repeat;",
        "  background-position: 6px center;",
        "  background-size: 15px 15px;",
        "  color: #a1a1aa;",
        "}",
        "",
        hover_selectors + " {",
        "  background-color: #222226;",
        "  color: #ececef;",
        "}",
        "",
    ]
    for pid in enabled:
        css_lines.append(f'#custom-ai-{pid} {{\n  background-image: url("icons/{pid}.svg");\n}}\n')

    return (
        "// ~/.config/waybar/config.jsonc\n"
        + json.dumps(json_obj, indent=2)
        + "\n\n/* ~/.config/waybar/style.css */\n"
        + "\n".join(css_lines)
    )


def _refresh(cfg: dict[str, Any], sig_override: int | None) -> int:
    clear_cache()
    sig_num = sig_override if sig_override is not None else int(cfg.get("signal", 9))
    subprocess.run(["pkill", f"-RTMIN+{sig_num}", "waybar"], check=False, stderr=subprocess.DEVNULL)
    return 0


def _open_dashboard(cfg: dict[str, Any], pid: str) -> int:
    provider_cfg = cfg.get("providers", {}).get(pid, {})
    url = get_dashboard_url(pid, provider_cfg)
    if not url:
        print(f"Unknown provider or missing dashboard URL: {pid}", file=sys.stderr)
        return 1
    subprocess.Popen(
        ["xdg-open", url],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return 0


def _run_init(args: argparse.Namespace) -> int:
    from pathlib import Path

    cfg_override = Path(args.config).expanduser() if args.config else None
    summary = init_user_setup(force=bool(args.force), config_path=cfg_override)
    cfg_status = "created" if summary["config_created"] else "kept existing"
    print(f"Config ({cfg_status}): {summary['config_path']}")
    copied = len(summary["icons_copied"])
    skipped = len(summary["icons_skipped"])
    print(f"Icons ({summary['icons_dir']}): {copied} copied, {skipped} kept")
    return 0


def _run_check(cfg: dict[str, Any], config_arg: str | None) -> int:
    from pathlib import Path

    cfg_path = Path(config_arg).expanduser() if config_arg else default_config_path()
    cfg_state = "found" if cfg_path.is_file() else "using built-in defaults"
    print(f"Config:        {cfg_path} ({cfg_state})")
    print(f"Cache:         {default_cache_path()} (ttl={cfg.get('cache_ttl', 25)}s)")
    notif_on = bool(cfg.get("notifications", {}).get("enabled", False))
    print(f"Notifications: {'enabled' if notif_on else 'disabled'}")

    icons_dir = default_waybar_icons_dir()
    enabled = [str(x) for x in cfg.get("enabled", [])]
    fetched = _fetch_enabled(cfg, enabled)
    raw_map = fetched.get("providers", {})
    print("Providers:")
    for pid in enabled:
        icon_ok = (icons_dir / f"{pid}.svg").is_file()
        res = (
            ProviderResult.from_dict(raw_map[pid])
            if pid in raw_map
            else ProviderResult(id=pid, name=pid, available=False)
        )
        val = _short_value(res, cfg)
        if res.available:
            status = f"ok ({val})"
        elif res.status_note:
            status = f"offline ({res.status_note})"
        else:
            status = "offline (--)"
        icon_lbl = "icon ok" if icon_ok else "icon missing (run --init)"
        print(f"  - {pid:<13} {status:<18} [{icon_lbl}]")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="waybar-aibar",
        description="Configurable AI quota and API balance monitor for Waybar.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", help="Path to config.toml")
    parser.add_argument("--init", action="store_true", help="Initialize user config.toml and Waybar SVG icons")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files during --init")
    parser.add_argument("--check", action="store_true", help="Verify config, icons, and live provider status")
    parser.add_argument("--provider", help="Render output for a single provider")
    parser.add_argument("--all", action="store_true", help="Render combined output for all enabled providers")
    parser.add_argument(
        "--format",
        choices=("waybar", "json", "plain", "polybar"),
        default="waybar",
        help="Output format (default: waybar)",
    )
    parser.add_argument("--open", metavar="PROVIDER", help="Open provider usage dashboard in default browser")
    parser.add_argument("--refresh", action="store_true", help="Clear cache and signal Waybar to refresh")
    parser.add_argument("--signal", type=int, help="RTMIN offset for --refresh (default from config)")
    parser.add_argument("--list-providers", action="store_true", help="List available providers")
    parser.add_argument("--print-waybar-snippet", action="store_true", help="Print Waybar JSONC and CSS snippets")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.init:
        return _run_init(args)

    cfg = load_config(args.config)

    if args.check:
        return _run_check(cfg, args.config)

    if args.list_providers:
        for pid, desc in list_providers():
            print(f"{pid:<14} {desc}")
        return 0

    if args.print_waybar_snippet:
        print(build_waybar_snippet(cfg))
        return 0

    if args.refresh:
        return _refresh(cfg, args.signal)

    if args.open:
        return _open_dashboard(cfg, args.open)

    primary, all_enabled, updated = _load_results(cfg, pid=args.provider)
    include_names = args.provider is None

    if args.format == "plain":
        print(render_plain(primary, cfg, include_names=include_names))
        return 0
    if args.format == "polybar":
        print(render_polybar(primary, cfg, include_names=include_names))
        return 0
    if args.format == "json":
        print(render_json_export(primary, cfg, updated))
        return 0

    if args.provider:
        scope = str(cfg.get("tooltip_scope", "all"))
        tip_items = all_enabled if scope == "all" else primary
        payload = render_waybar_payload(
            primary,
            cfg,
            updated,
            include_names=False,
            tooltip_results=tip_items,
            highlight_id=args.provider,
        )
    else:
        payload = render_waybar_payload(primary, cfg, updated, include_names=True)

    print(dumps_waybar(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
