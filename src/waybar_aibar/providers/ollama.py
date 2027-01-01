"""Local Ollama runtime VRAM monitor via /api/ps."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from .base import ProviderResult, safe_urlopen, status_note_for_exception

DEFAULT_HOST = "http://127.0.0.1:11434"
GIB = 1024.0 ** 3


def parse_ollama_payload(data: dict[str, Any]) -> ProviderResult:
    models = data.get("models")
    if not isinstance(models, list):
        return ProviderResult(id="ollama", name="Ollama", available=False)
    if not models:
        return ProviderResult(
            id="ollama",
            name="Ollama",
            available=True,
            short_override="idle",
            detail_rows=[("State", "no models loaded")],
        )

    total_vram = 0
    rows: list[tuple[str, str]] = []
    for item in models:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "model")
        size = int(item.get("size") or 0)
        vram = int(item.get("size_vram") or 0)
        used_bytes = vram if vram > 0 else size
        total_vram += vram
        gb = used_bytes / GIB
        if size > 0 and vram > 0:
            gpu_pct = round(vram * 100 / size)
            rows.append((name, f"{gb:.1f}G ({gpu_pct}% GPU)"))
        elif size > 0:
            rows.append((name, f"{gb:.1f}G (CPU)"))
        else:
            rows.append((name, f"{gb:.1f}G"))

    return ProviderResult(
        id="ollama",
        name="Ollama",
        available=True,
        short_override=f"{total_vram / GIB:.1f}G" if total_vram else "CPU",
        detail_rows=rows,
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    host = str(cfg.get("host", DEFAULT_HOST)).rstrip("/")
    timeout = float(cfg.get("timeout", 2))
    try:
        req = urllib.request.Request(f"{host}/api/ps", headers={"Accept": "application/json"})
        with safe_urlopen(req, timeout=timeout, allow_http_loopback=True) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_ollama_payload(data)
    except Exception as exc:
        return ProviderResult(id="ollama", name="Ollama", available=False, status_note=status_note_for_exception(exc))
