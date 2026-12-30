"""Provider registry."""

from __future__ import annotations

from typing import Any, Callable

from . import antigravity, claude, codex, copilot, deepseek, moonshot, openrouter, siliconflow
from .base import ProviderResult

PROVIDERS: dict[str, tuple[str, Callable[[dict[str, Any]], ProviderResult]]] = {
    "antigravity": ("Antigravity (agy CLI)", antigravity.fetch),
    "claude": ("Claude Code (local OAuth)", claude.fetch),
    "codex": ("OpenAI Codex CLI (local auth)", codex.fetch),
    "copilot": ("GitHub Copilot (quota snapshots)", copilot.fetch),
    "deepseek": ("DeepSeek API balance", deepseek.fetch),
    "openrouter": ("OpenRouter API credits", openrouter.fetch),
    "moonshot": ("Moonshot AI / Kimi balance", moonshot.fetch),
    "siliconflow": ("SiliconFlow API balance", siliconflow.fetch),
}


def list_providers() -> list[tuple[str, str]]:
    return [(pid, desc) for pid, (desc, _) in PROVIDERS.items()]


def fetch_provider(pid: str, cfg: dict[str, Any]) -> ProviderResult:
    entry = PROVIDERS.get(pid)
    if entry is None:
        return ProviderResult(id=pid, name=pid, available=False)
    _, fn = entry
    return fn(cfg)
