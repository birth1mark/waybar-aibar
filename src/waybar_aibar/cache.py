"""Shared file cache with advisory locking and restricted permissions."""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path
from typing import Any, Callable


def default_cache_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        return Path(runtime) / "waybar-aibar-cache.json"
    return Path("/tmp") / f"waybar-aibar-{os.getuid()}-cache.json"


def clear_cache(cache_path: Path | None = None) -> None:
    target = cache_path or default_cache_path()
    try:
        target.unlink()
    except FileNotFoundError:
        pass


def get_or_fetch(
    ttl: int,
    fetcher: Callable[[], dict[str, Any]],
    cache_path: Path | None = None,
) -> dict[str, Any]:
    target = cache_path or default_cache_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_suffix(".lock")

    with lock_path.open("w", encoding="utf-8") as lock_file:
        os.chmod(lock_path, 0o600)
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        if ttl > 0 and target.is_file():
            try:
                cached = json.loads(target.read_text(encoding="utf-8"))
                if time.time() - float(cached.get("ts", 0)) < ttl:
                    return cached
            except Exception:
                pass

        payload = fetcher()
        tmp_path = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            json.dump(payload, tmp_file, ensure_ascii=False)
        os.replace(tmp_path, target)
        return payload
