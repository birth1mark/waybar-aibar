"""Command-line interface for waybar-aibar."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import signal
import subprocess
import time
from datetime import datetime
from typing import Any

from . import __version__
from .cache import clear_cache, get_or_fetch
from .config import load_config
from .providers import PROVIDERS, fetch_provider, list_providers
from .providers.base import ProviderResult
from .render import dumps_waybar, render_waybar_payload, resolve_tz


def _fetch_enabled(cfg: dict[str, Any], target_ids: list[str]) -> dict[str, Any]:
    tz = resolve_tz(str(cfg.get("timezone", "")))
    provider_cfgs = cfg.get("providers", {})

    def _run(pid: str) -> ProviderResult:
        return fetch_provider(pid, provider_cfgs.get(pid, {}))

    results: dict[str, dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(target_ids))) as pool:
        future_map = {pool.submit(_run, pid): pid for pid in target_ids}
        for future, pid in future_map.items():
            results[pid] = future.result().to_dict()

    return {
        "ts": time.time(),
        "updated": datetime.now(tz).strftime("%H:%M"),
        "providers": results,
    }


def _load_results(cfg: dict[str, Any], pid: str | None = None) -> tuple[list[ProviderResult], str]:
    enabled = [str(x) for x in cfg.get("enabled", [])]
    target_ids = list(dict.fromkeys(enabled + ([pid] if pid and pid not in enabled else [])))
    ttl = int(cfg.get("cache_ttl", 25))

    cached = get_or_fetch(ttl, lambda: _fetch_enabled(cfg, target_ids))
    raw_map = cached.get("providers", {})

    if pid and pid not in raw_map:
        ttl = 0
        cached = get_or_fetch(ttl, lambda: _fetch_enabled(cfg, target_ids))
        raw_map = cached.get("providers", {})

    selected_ids = [pid] if pid else enabled
    results = [
        ProviderResult.from_dict(raw_map[p])
        if p in raw_map
        else ProviderResult(id=p, name=p, available=False)
        for p in selected_ids
    ]
    return results, str(cached.get("updated", "--:--"))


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
        }

    selectors = ",\n".join(f"#custom-ai-{pid}" for pid in enabled)
    css_lines = [
        selectors + " {",
        "  padding: 0 7px 0 25px;",
        "  background-color: transparent;",
        "  background-repeat: no-repeat;",
        "  background-position: 6px center;",
        "  background-size: 15px 15px;",
        "  color: #a1a1aa;",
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="waybar-aibar",
        description="Configurable AI quota and API balance monitor for Waybar.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", help="Path to config.toml")
    parser.add_argument("--provider", help="Render JSON for a single provider")
    parser.add_argument("--all", action="store_true", help="Render combined JSON for all enabled providers")
    parser.add_argument("--refresh", action="store_true", help="Clear cache and signal Waybar to refresh")
    parser.add_argument("--signal", type=int, help="RTMIN offset for --refresh (default from config)")
    parser.add_argument("--list-providers", action="store_true", help="List available providers")
    parser.add_argument("--print-waybar-snippet", action="store_true", help="Print Waybar JSONC and CSS snippets")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)

    if args.list_providers:
        for pid, desc in list_providers():
            print(f"{pid:<14} {desc}")
        return 0

    if args.print_waybar_snippet:
        print(build_waybar_snippet(cfg))
        return 0

    if args.refresh:
        return _refresh(cfg, args.signal)

    if args.provider:
        results, updated = _load_results(cfg, pid=args.provider)
        payload = render_waybar_payload(results, cfg, updated, include_names=False)
        print(dumps_waybar(payload))
        return 0

    results, updated = _load_results(cfg, pid=None)
    payload = render_waybar_payload(results, cfg, updated, include_names=True)
    print(dumps_waybar(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
