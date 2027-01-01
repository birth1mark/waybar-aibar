"""Shared provider data structures and credential lookup helpers."""

from __future__ import annotations

import http.client
import os
import re
import shlex
import ssl
import stat
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class _BlockRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect so that credentials never follow to another URL."""

    def http_error_302(self, req, fp, code, msg, headers):
        raise urllib.error.HTTPError(req.full_url, code, "Redirect blocked", headers, fp)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def safe_urlopen(
    req: urllib.request.Request, timeout: float, *, allow_http_loopback: bool = False
) -> Any:
    parsed = urllib.parse.urlparse(req.full_url)
    loopback = parsed.hostname in LOOPBACK_HOSTS
    allowed = bool(parsed.hostname) and (
        parsed.scheme == "https"
        or (parsed.scheme == "http" and allow_http_loopback and loopback)
    )
    if not allowed:
        raise ValueError("unsupported URL scheme or host")
    auth = req.headers.pop("Authorization", None)
    if auth is not None:
        req.add_unredirected_header("Authorization", auth)
    handlers: list[urllib.request.BaseHandler] = [_BlockRedirects()]
    if loopback:
        # Loopback traffic must never reach a configured proxy.
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers).open(req, timeout=timeout)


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


def _clean_rc_value(raw: str) -> str:
    try:
        tokens = shlex.split(raw, comments=True)
    except ValueError:
        return ""
    if len(tokens) != 1:
        return ""
    value = tokens[0]
    if any(c in "$`;" or c.isspace() for c in value):
        return ""
    return value


def resolve_api_key(env_var: str, scan_shell_rc: bool = True) -> str:
    value = os.environ.get(env_var, "").strip()
    if value:
        return value
    if not scan_shell_rc:
        return ""
    pattern = re.compile(
        rf"^[ \t]*(?:export[ \t]+)?{re.escape(env_var)}[ \t]*=[ \t]*([^\r\n]*)",
        re.MULTILINE,
    )
    for rc_name in (".bashrc", ".zshrc", ".profile"):
        rc_path = Path.home() / rc_name
        if not rc_path.is_file():
            continue
        try:
            st = os.stat(rc_path)
            mode = stat.S_IMODE(st.st_mode)
            if st.st_uid != os.getuid() or (mode & 0o002) or ((mode & 0o020) and st.st_gid != os.getgid()):
                continue
            content = rc_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        valid = [v for v in (_clean_rc_value(m) for m in pattern.findall(content)) if v]
        if valid:
            return valid[-1]
    return ""


def status_note_for_http(code: int) -> str | None:
    if code in (401, 403):
        return "auth_error"
    if code == 429:
        return "rate_limited"
    return None


def status_note_for_exception(exc: BaseException) -> str | None:
    # HTTPError is a subclass of URLError/OSError, so it must be tested first.
    if isinstance(exc, urllib.error.HTTPError):
        return status_note_for_http(exc.code)
    if isinstance(exc, ssl.SSLError) or (
        isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, ssl.SSLError)
    ):
        return "tls_error"
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return "network_error"
    return None


def currency_symbol(currency: str) -> str:
    code = currency.upper()
    symbols = {"USD": "$", "CNY": "¥", "RMB": "¥", "JPY": "¥", "EUR": "€", "GBP": "£"}
    return symbols.get(code, f"{code} ")


def balance_thresholds(currency: str, thresholds: dict) -> tuple[float | None, float | None]:
    """Return (warn, crit) for a balance currency; None disables that level."""
    code = currency.upper()
    if code == "USD":
        return float(thresholds.get("warn_usd", 2.0)), float(thresholds.get("crit_usd", 0.5))
    if code in ("CNY", "RMB"):
        warn, crit = thresholds.get("warn_cny"), thresholds.get("crit_cny")
        return (
            float(warn) if warn is not None else None,
            float(crit) if crit is not None else None,
        )
    return None, None
