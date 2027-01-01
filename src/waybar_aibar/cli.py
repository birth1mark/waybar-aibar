"""Command-line interface for waybar-aibar."""

from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import shlex
import subprocess
import sys
import time
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__
from .assets import default_waybar_icons_dir, init_user_setup
from .cache import cache_path_for_config, clear_cache, get_or_fetch, provider_cache_path
from .config import ConfigError, default_config_path, load_config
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


def _fetch_enabled(
    cfg: dict[str, Any],
    target_ids: list[str],
    notify: bool = True,
    config_path: str | None = None,
) -> dict[str, Any]:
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

    if notify:
        process_notifications(ordered_results, cfg, config_path=config_path)

    return {
        "ts": time.time(),
        "updated": datetime.now(tz).strftime("%H:%M"),
        "providers": results,
    }


def _load_results(
    cfg: dict[str, Any], pid: str | None = None, config_path: str | None = None
) -> tuple[list[ProviderResult], list[ProviderResult], str]:
    enabled = [str(x) for x in cfg.get("enabled", [])]
    if pid and str(cfg.get("tooltip_scope", "all")) != "all":
        target_ids = [pid]
    else:
        target_ids = list(dict.fromkeys(enabled + ([pid] if pid else [])))
    ttl = int(cfg.get("cache_ttl", 25))
    base = cache_path_for_config(config_path)

    def _cached(item_id: str) -> dict[str, Any]:
        # One cache and lock per provider: a slow one only blocks its own consumers.
        return get_or_fetch(
            ttl,
            lambda: _fetch_enabled(cfg, [item_id], config_path=config_path),
            cache_path=provider_cache_path(base, item_id),
        )

    known = [t for t in target_ids if t in PROVIDERS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(known))) as pool:
        entries = list(pool.map(_cached, known))

    raw_map: dict[str, Any] = {}
    for entry in entries:
        raw_map.update(entry.get("providers", {}))
    healthy = [
        e for e in entries if any(p.get("available") is True for p in e.get("providers", {}).values())
    ]
    newest = max(healthy or entries, key=lambda e: float(e.get("ts", 0)), default={})

    def _to_res(item_id: str) -> ProviderResult:
        if item_id in raw_map:
            return ProviderResult.from_dict(raw_map[item_id])
        return ProviderResult(id=item_id, name=item_id, available=False)

    primary = [_to_res(pid)] if pid else [_to_res(p) for p in enabled]
    all_enabled = [_to_res(p) for p in enabled if p in target_ids]
    if pid and pid not in enabled and str(cfg.get("tooltip_scope", "all")) == "all":
        all_enabled.append(_to_res(pid))
    all_enabled = all_enabled or primary
    return primary, all_enabled, str(newest.get("updated", "--:--"))


def build_waybar_snippet(cfg: dict[str, Any], config_path: str | None = None) -> str:
    command = "waybar-aibar"
    if config_path:
        resolved = str(Path(config_path).expanduser().resolve())
        command += f" --config {shlex.quote(resolved)}"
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
            "exec": f"{command} --provider {pid}",
            "return-type": "json",
            "interval": 300,
            "signal": sig,
            "on-click": f"{command} --refresh",
            "on-click-right": f"{command} --open {pid}",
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

    for state, color in (("warn", "#d4a373"), ("crit", "#e06c75"), ("offline", "#71717a")):
        state_selectors = ",\n".join(f"#custom-ai-{pid}.{state}" for pid in enabled)
        css_lines.append(f"{state_selectors} {{\n  color: {color};\n}}\n")

    return (
        "// ~/.config/waybar/config.jsonc\n"
        + json.dumps(json_obj, indent=2)
        + "\n\n/* ~/.config/waybar/style.css */\n"
        + "\n".join(css_lines)
    )


def _refresh(cfg: dict[str, Any], sig_override: int | None, config_path: str | None = None) -> int:
    clear_cache(cache_path_for_config(config_path) if config_path else None)
    sig_num = sig_override if sig_override is not None else int(cfg.get("signal", 9))
    try:
        subprocess.run(
            ["pkill", "-x", f"-RTMIN+{sig_num}", r"^(waybar|\.waybar-wrapped)$"],
            check=False,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return 1
    return 0


def _open_dashboard(cfg: dict[str, Any], pid: str) -> int:
    provider_cfg = cfg.get("providers", {}).get(pid, {})
    url = get_dashboard_url(pid, provider_cfg)
    if not url:
        print(f"Unknown provider or missing dashboard URL: {pid}", file=sys.stderr)
        return 1
    try:
        subprocess.Popen(
            ["xdg-open", url],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        print(f"Could not open the dashboard: {exc}", file=sys.stderr)
        return 1
    return 0


def _run_init(args: argparse.Namespace) -> int:
    cfg_override = Path(args.config).expanduser() if args.config else None
    summary = init_user_setup(force=bool(args.force), config_path=cfg_override)
    cfg_status = "created" if summary["config_created"] else "kept existing"
    print(f"Config ({cfg_status}): {summary['config_path']}")
    copied = len(summary["icons_copied"])
    skipped = len(summary["icons_skipped"])
    print(f"Icons ({summary['icons_dir']}): {copied} copied, {skipped} kept")
    return 0


def _run_check(cfg: dict[str, Any], config_arg: str | None) -> int:
    cfg_path = Path(config_arg).expanduser() if config_arg else default_config_path()
    cfg_state = "found" if cfg_path.is_file() else "using built-in defaults"
    print(f"Config:        {cfg_path} ({cfg_state})")
    print(f"Cache:         {cache_path_for_config(config_arg)} (ttl={cfg.get('cache_ttl', 25)}s)")
    notif_on = bool(cfg.get("notifications", {}).get("enabled", False))
    print(f"Notifications: {'enabled' if notif_on else 'disabled'}")

    icons_dir = default_waybar_icons_dir()
    enabled = [str(x) for x in cfg.get("enabled", [])]
    fetched = _fetch_enabled(cfg, enabled, notify=False)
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


def _report_config_error(args: argparse.Namespace, exc: Exception) -> int:
    message = f"Config error: {exc}"
    other_mode = (
        args.check or args.refresh or args.open or args.list_providers or args.print_waybar_snippet
    )
    if args.format == "waybar" and not other_mode:
        tooltip = f"<tt>{html.escape(message)}</tt>"
        print(dumps_waybar({"text": "!", "tooltip": tooltip, "class": "crit"}))
        return 0
    print(message, file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.init:
        return _run_init(args)

    try:
        cfg = load_config(args.config)
    except (ConfigError, tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
        return _report_config_error(args, exc)

    if args.check:
        return _run_check(cfg, args.config)

    if args.list_providers:
        for pid, desc in list_providers():
            print(f"{pid:<14} {desc}")
        return 0

    if args.print_waybar_snippet:
        print(build_waybar_snippet(cfg, args.config))
        return 0

    if args.refresh:
        return _refresh(cfg, args.signal, args.config)

    if args.open:
        return _open_dashboard(cfg, args.open)

    primary, all_enabled, updated = _load_results(cfg, pid=args.provider, config_path=args.config)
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
