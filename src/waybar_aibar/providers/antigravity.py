"""Antigravity quota provider via `agy usage --json`."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
from typing import Any

from .base import ProviderResult, ProviderSection, QuotaWindow


def parse_antigravity_payload(data: dict[str, Any]) -> ProviderResult:
    groups = data.get("command", {}).get("data", {}).get("groups", [])
    sections: list[ProviderSection] = []
    for grp in groups:
        gname = str(grp.get("name", "")).strip()
        if not gname:
            continue
        windows: list[QuotaWindow] = []
        for bucket in grp.get("buckets", []):
            window_id = bucket.get("window")
            frac = bucket.get("remaining_fraction")
            if window_id is None or frac is None:
                continue
            label = "5h" if window_id == "5h" else "weekly"
            pct = max(0, min(100, round(float(frac) * 100)))
            windows.append(
                QuotaWindow(
                    label=label,
                    remaining_pct=pct,
                    reset_at=bucket.get("reset_time"),
                )
            )
        if windows:
            windows.sort(key=lambda w: (0 if w.label == "5h" else 1, w.label))
            title = f"Antigravity · {gname.replace(' Models', '').replace(' models', '')}"
            sections.append(ProviderSection(title=title, windows=windows))
    return ProviderResult(
        id="antigravity",
        name="Antigravity",
        available=bool(sections),
        sections=sections,
    )


def fetch(cfg: dict[str, Any]) -> ProviderResult:
    binary = str(cfg.get("binary", "agy"))
    timeout = int(cfg.get("timeout", 12))
    try:
        with subprocess.Popen(
            [binary, "usage", "--json"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        ) as proc:
            try:
                raw, _ = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Kill the whole session so that child processes do not outlive the CLI.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                proc.wait()
                raise
        if proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, binary)
        return parse_antigravity_payload(json.loads(raw))
    except (FileNotFoundError, PermissionError):
        note = "cli_missing"
    except subprocess.TimeoutExpired:
        note = "network_error"
    except Exception:
        note = None
    return ProviderResult(id="antigravity", name="Antigravity", available=False, status_note=note)
