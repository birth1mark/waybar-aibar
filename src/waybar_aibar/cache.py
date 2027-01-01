"""Shared file cache with advisory locking and restricted permissions."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterator

FAILURE_TTL = 5


def runtime_path(name: str) -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        return Path(runtime) / f"waybar-aibar-{name}"
    return Path("/tmp") / f"waybar-aibar-{os.getuid()}-{name}"


def default_cache_path() -> Path:
    return runtime_path("cache.json")


def cache_path_for_config(config_path: str | Path | None = None) -> Path:
    if config_path is None or str(config_path) == "":
        return default_cache_path()
    resolved = str(Path(config_path).expanduser().resolve())
    digest = hashlib.sha256(os.fsencode(resolved)).hexdigest()[:8]
    return runtime_path(f"cache-{digest}.json")


def state_path_for_config(config_path: str | Path | None = None) -> Path:
    if config_path is None or str(config_path) == "":
        return runtime_path("state.json")
    resolved = str(Path(config_path).expanduser().resolve())
    digest = hashlib.sha256(os.fsencode(resolved)).hexdigest()[:8]
    return runtime_path(f"state-{digest}.json")


def provider_cache_path(base: Path, pid: str) -> Path:
    return base.with_name(f"{base.stem}.{pid}.json")


def clear_cache(cache_path: Path | None = None) -> None:
    """Remove one cache and its per-provider files; with no path, every config variant."""
    base = cache_path or default_cache_path()
    if cache_path:
        targets = {base, base.with_suffix(".lock")}
        patterns = (f"{base.stem}.*.json", f"{base.stem}.*.lock")
    else:
        targets = {base}
        patterns = (f"{base.stem}*.json", f"{base.stem}*.lock")
    for pattern in patterns:
        targets.update(base.parent.glob(pattern))
    for target in targets:
        with contextlib.suppress(OSError):
            target.unlink()


def _check_private(fd: int, path: Path) -> None:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
        raise PermissionError(f"refusing unsafe file: {path}")


@contextlib.contextmanager
def locked_file(lock_path: Path) -> Iterator[int]:
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        _check_private(fd, lock_path)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def read_private_json(path: Path) -> Any:
    """Read JSON from a regular file owned by the current user; None otherwise."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            _check_private(f.fileno(), path)
            return json.load(f)
    except (OSError, ValueError):
        return None


def atomic_write_json(target: Path, data: Any) -> None:
    tmp_name = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_name = f.name
            os.fchmod(f.fileno(), 0o600)
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        if tmp_name:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
        raise


def _effective_ttl(ttl: int, cached: dict[str, Any]) -> int:
    providers = cached.get("providers")
    entries = list(providers.values()) if isinstance(providers, dict) else []
    all_failed = bool(entries) and all(
        isinstance(p, dict) and (p.get("available") is False or p.get("status_note"))
        for p in entries
    )
    if cached.get("ttl_override") is not None or all_failed:
        return min(ttl, FAILURE_TTL)
    return ttl


def get_or_fetch(
    ttl: int,
    fetcher: Callable[[], dict[str, Any]],
    cache_path: Path | None = None,
) -> dict[str, Any]:
    target = cache_path or default_cache_path()
    lock = locked_file(target.with_suffix(".lock"))
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        lock.__enter__()
    except OSError:
        # Unusable or unsafe lock file: serve fresh data without caching.
        return fetcher()

    try:
        if ttl > 0:
            cached = read_private_json(target)
            if isinstance(cached, dict):
                try:
                    age = time.time() - float(cached.get("ts", 0))
                except (TypeError, ValueError):
                    age = None
                if age is not None and 0 <= age < _effective_ttl(ttl, cached):
                    return cached

        payload = fetcher()
        with contextlib.suppress(OSError):
            atomic_write_json(target, payload)
        return payload
    finally:
        lock.__exit__(None, None, None)
