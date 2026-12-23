"""Local JSON cache for OpenF1 responses.

Historical sessions never change, so responses are cached for a week by
default.  The simulator reads only local files; this cache is used by the
optional calibration pipeline and by a manual data-refresh action.
"""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

from config import settings

logger = logging.getLogger(__name__)


def _safe_key(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", key)[:180]


class CacheManager:
    def __init__(self, cache_dir: Path | None = None, ttl_seconds: int | None = None):
        self.cache_dir = Path(cache_dir or settings.CACHE_DIR)
        self.ttl_seconds = ttl_seconds if ttl_seconds is not None else settings.CACHE_TTL_SECONDS
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{_safe_key(key)}.json"

    def get(self, key: str, allow_expired: bool = False) -> Any | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
        except (OSError, json.JSONDecodeError):
            logger.warning("Ignoring unreadable cache entry %s", path.name)
            return None

        fetched_at = stored.get("fetched_at", 0)
        if not allow_expired and time.time() - fetched_at > self.ttl_seconds:
            return None
        return stored.get("payload")

    def set(self, key: str, payload: Any) -> None:
        path = self._path(key)
        tmp = path.with_suffix(".tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(
                    {"fetched_at": time.time(), "key": key, "payload": payload},
                    handle,
                    separators=(",", ":"),
                )
            tmp.replace(path)
        except OSError as exc:
            logger.warning("Could not write cache entry %s: %s", path.name, exc)
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    def get_or_fetch(
        self,
        key: str,
        fetch_fn: Callable[[], Any],
        force_refresh: bool = False,
    ) -> Any:
        """Return cached data, otherwise call ``fetch_fn`` and cache the result."""
        if not force_refresh:
            cached = self.get(key)
            if cached is not None:
                return cached
        payload = fetch_fn()
        self.set(key, payload)
        return payload

    def cached_keys(self) -> list[str]:
        return sorted(path.stem for path in self.cache_dir.glob("*.json"))
