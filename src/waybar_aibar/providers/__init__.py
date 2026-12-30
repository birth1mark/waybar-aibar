"""Provider registry and dashboard URLs."""

from __future__ import annotations

from typing import Any, Callable

from . import (
    antigravity,
    claude,
    codex,
    copilot,
    deepseek,
    moonshot,
    ollama,
    openai_costs,
    openrouter,
    siliconflow,
)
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
    "openai_costs": ("OpenAI Org monthly spend", openai_costs.fetch),
    "ollama": ("Local Ollama VRAM usage", ollama.fetch),
}

DASHBOARD_URLS: dict[str, str] = {
    "antigravity": "https://antigravity.google/",
    "claude": "https://claude.ai/settings/usage",
    "codex": "https://chatgpt.com/codex/settings/usage",
    "copilot": "https://github.com/settings/copilot",
    "deepseek": "https://platform.deepseek.com/usage",
    "openrouter": "https://openrouter.ai/credits",
    "moonshot": "https://platform.moonshot.ai/console/account",
    "siliconflow": "https://cloud.siliconflow.com/expensebill",
    "openai_costs": "https://platform.openai.com/usage",
    "ollama": "http://127.0.0.1:11434/",
}


def list_providers() -> list[tuple[str, str]]:
    return [(pid, desc) for pid, (desc, _) in PROVIDERS.items()]


def get_dashboard_url(pid: str, provider_cfg: dict[str, Any] | None = None) -> str | None:
    if provider_cfg:
        custom = str(provider_cfg.get("dashboard_url") or "").strip()
        if custom:
            return custom
    return DASHBOARD_URLS.get(pid)


def fetch_provider(pid: str, cfg: dict[str, Any]) -> ProviderResult:
    entry = PROVIDERS.get(pid)
    if entry is None:
        return ProviderResult(id=pid, name=pid, available=False)
    _, fn = entry
    return fn(cfg)
