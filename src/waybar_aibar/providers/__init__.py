"""Provider registry."""

from __future__ import annotations

from typing import Any, Callable

from . import antigravity, claude, deepseek, openrouter
from .base import ProviderResult

PROVIDERS: dict[str, tuple[str, Callable[[dict[str, Any]], ProviderResult]]] = {
    "antigravity": ("Antigravity (agy CLI)", antigravity.fetch),
    "claude": ("Claude Code (local OAuth)", claude.fetch),
    "deepseek": ("DeepSeek API balance", deepseek.fetch),
    "openrouter": ("OpenRouter API credits", openrouter.fetch),
}


def list_providers() -> list[tuple[str, str]]:
    return [(pid, desc) for pid, (desc, _) in PROVIDERS.items()]


def fetch_provider(pid: str, cfg: dict[str, Any]) -> ProviderResult:
    entry = PROVIDERS.get(pid)
    if entry is None:
        return ProviderResult(id=pid, name=pid, available=False)
    _, fn = entry
    return fn(cfg)
