"""OpenF1 API provider.

OpenF1 is a *supporting* data source: it is used only to calibrate model
assumptions from historical sessions.  The simulator itself runs entirely from
local circuit geometry and configurable parameters, so an offline OpenF1 never
blocks a custom race.

Docs: https://openf1.org/  (free API, no key; historical sessions are stable)
Coverage: 2023 onwards.  Not every endpoint has data for every session, so all
methods tolerate empty responses.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

from config import settings
from src.data.cache_manager import CacheManager

logger = logging.getLogger(__name__)


class OpenF1Error(RuntimeError):
    """Raised when OpenF1 cannot be reached or returns unusable data."""


class OpenF1Provider:
    def __init__(
        self,
        base_url: str | None = None,
        cache: CacheManager | None = None,
        timeout_s: int | None = None,
        session: requests.Session | None = None,
        min_interval_s: float = 1.2,
        max_retries: int = 4,
    ):
        self.base_url = (base_url or settings.OPENF1_BASE_URL).rstrip("/")
        self.cache = cache or CacheManager()
        self.timeout_s = timeout_s or settings.OPENF1_TIMEOUT_S
        self.session = session or requests.Session()
        # OpenF1's free tier throttles bursty clients, so requests are spaced
        # out and 429/5xx responses are retried with exponential backoff.
        self.min_interval_s = min_interval_s
        self.max_retries = max_retries
        self._last_request_at = 0.0

    # ------------------------------------------------------------- transport
    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.min_interval_s:
            time.sleep(self.min_interval_s - elapsed)
        self._last_request_at = time.monotonic()

    def _request(self, endpoint: str, params: dict | None = None) -> list[dict]:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        last_error = "unknown error"
        for attempt in range(self.max_retries):
            self._throttle()
            try:
                response = self.session.get(url, params=params, timeout=self.timeout_s)
            except requests.RequestException as exc:
                last_error = str(exc)
            else:
                if response.status_code == 200:
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise OpenF1Error("OpenF1 returned a non-JSON response") from exc
                    if not isinstance(payload, list):
                        raise OpenF1Error("OpenF1 returned an unexpected payload shape")
                    return payload
                last_error = f"HTTP {response.status_code}"
                if response.status_code not in (429, 500, 502, 503, 504):
                    raise OpenF1Error(f"OpenF1 returned {last_error} for {endpoint}")
            if attempt < self.max_retries - 1:
                backoff = 4.0 * (attempt + 1)
                logger.info("Retrying OpenF1 %s in %.0fs (%s)", endpoint, backoff, last_error)
                time.sleep(backoff)
        raise OpenF1Error(f"OpenF1 request failed for {endpoint}: {last_error}")

    def _cached_request(self, endpoint: str, params: dict, force_refresh: bool = False) -> list[dict]:
        key_parts = [endpoint] + [f"{k}-{v}" for k, v in sorted(params.items())]
        key = "_".join(key_parts)
        return self.cache.get_or_fetch(
            key,
            lambda: self._request(endpoint, params),
            force_refresh=force_refresh,
        )

    # --------------------------------------------------------------- queries
    def sessions(
        self,
        year: int,
        session_name: str = "Race",
        circuit_short_name: str | None = None,
        force_refresh: bool = False,
    ) -> list[dict]:
        params: dict[str, Any] = {"year": year, "session_name": session_name}
        if circuit_short_name:
            params["circuit_short_name"] = circuit_short_name
        return self._cached_request("sessions", params, force_refresh)

    def laps(self, session_key: int, driver_number: int | None = None) -> list[dict]:
        params: dict[str, Any] = {"session_key": session_key}
        if driver_number is not None:
            params["driver_number"] = driver_number
        return self._cached_request("laps", params)

    def stints(self, session_key: int) -> list[dict]:
        return self._cached_request("stints", {"session_key": session_key})

    def pit(self, session_key: int) -> list[dict]:
        return self._cached_request("pit", {"session_key": session_key})

    def weather(self, session_key: int) -> list[dict]:
        return self._cached_request("weather", {"session_key": session_key})

    def drivers(self, session_key: int) -> list[dict]:
        return self._cached_request("drivers", {"session_key": session_key})

    def latest_session(
        self, circuit_short_name: str, years: tuple[int, ...] = (2025, 2024, 2023)
    ) -> dict | None:
        """Most recent race session at a circuit, or None if unavailable."""
        for year in years:
            try:
                sessions = self.sessions(year=year, circuit_short_name=circuit_short_name)
            except OpenF1Error as exc:
                logger.warning("OpenF1 session lookup failed (%s): %s", year, exc)
                continue
            races = [s for s in sessions if s.get("session_name") == "Race"]
            if races:
                return max(races, key=lambda s: s.get("date_start", ""))
        return None
