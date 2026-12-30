"""Shared provider data structures and credential lookup helpers."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class QuotaWindow:
    label: str
    remaining_pct: int
    reset_at: str | None = None


@dataclass(slots=True)
class BalanceInfo:
    total: float
    currency: str = "USD"
    topped_up: float = 0.0
    granted: float = 0.0


@dataclass(slots=True)
class ProviderSection:
    title: str
    windows: list[QuotaWindow] = field(default_factory=list)


@dataclass(slots=True)
class ProviderResult:
    id: str
    name: str
    available: bool
    sections: list[ProviderSection] = field(default_factory=list)
    balance: BalanceInfo | None = None
    short_override: str | None = None
    detail_rows: list[tuple[str, str]] = field(default_factory=list)
    spend_usd: float | None = None
    budget_usd: float | None = None
    status_note: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "available": self.available,
            "sections": [
                {
                    "title": s.title,
                    "windows": [
                        {
                            "label": w.label,
                            "remaining_pct": w.remaining_pct,
                            "reset_at": w.reset_at,
                        }
                        for w in s.windows
                    ],
                }
                for s in self.sections
            ],
            "balance": (
                {
                    "total": self.balance.total,
                    "currency": self.balance.currency,
                    "topped_up": self.balance.topped_up,
                    "granted": self.balance.granted,
                }
                if self.balance is not None
                else None
            ),
            "short_override": self.short_override,
            "detail_rows": [[k, v] for k, v in self.detail_rows],
            "spend_usd": self.spend_usd,
            "budget_usd": self.budget_usd,
            "status_note": self.status_note,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ProviderResult":
        bal = data.get("balance")
        raw_rows = data.get("detail_rows") or []
        return cls(
            id=data["id"],
            name=data["name"],
            available=bool(data.get("available", False)),
            sections=[
                ProviderSection(
                    title=s["title"],
                    windows=[
                        QuotaWindow(
                            label=w["label"],
                            remaining_pct=int(w["remaining_pct"]),
                            reset_at=w.get("reset_at"),
                        )
                        for w in s.get("windows", [])
                    ],
                )
                for s in data.get("sections", [])
            ],
            balance=(
                BalanceInfo(
                    total=float(bal["total"]),
                    currency=bal.get("currency", "USD"),
                    topped_up=float(bal.get("topped_up", 0.0)),
                    granted=float(bal.get("granted", 0.0)),
                )
                if isinstance(bal, dict)
                else None
            ),
            short_override=data.get("short_override"),
            detail_rows=[(str(r[0]), str(r[1])) for r in raw_rows if isinstance(r, (list, tuple)) and len(r) == 2],
            spend_usd=float(data["spend_usd"]) if data.get("spend_usd") is not None else None,
            budget_usd=float(data["budget_usd"]) if data.get("budget_usd") is not None else None,
            status_note=data.get("status_note"),
        )


def resolve_api_key(env_var: str, scan_shell_rc: bool = True) -> str:
    value = os.environ.get(env_var, "").strip()
    if value:
        return value
    if not scan_shell_rc:
        return ""
    pattern = re.compile(rf"(?:export\s+)?{re.escape(env_var)}\s*=\s*[\"']?([^\"'\s#]+)")
    for rc_name in (".bashrc", ".zshrc", ".profile"):
        rc_path = Path.home() / rc_name
        if not rc_path.is_file():
            continue
        try:
            content = rc_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        match = pattern.search(content)
        if match:
            return match.group(1).strip()
    return ""
