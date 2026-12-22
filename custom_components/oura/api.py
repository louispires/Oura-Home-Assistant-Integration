"""API client for Oura Ring."""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
import logging
from typing import Any
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientResponseError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import (
    OAuth2Session,
    OAuth2TokenRequestReauthError,
)
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry

from .const import API_BASE_URL, USER_AGENT

_LOGGER = logging.getLogger(__name__)

_PARTIAL_FETCH_MARKER = "_partial_fetch"
_MAX_RATE_LIMIT_WAIT_SECONDS = 30
_BATTERY_LEAD = timedelta(hours=6)
_BATTERY_MAX_RANGE = timedelta(days=30)

API_ENDPOINTS: dict[str, str] = {
    "sleep": "_async_get_sleep",
    "readiness": "_async_get_readiness",
    "activity": "_async_get_activity",
    "heartrate": "_async_get_heartrate",
    "sleep_detail": "_async_get_sleep_detail",
    "stress": "_async_get_stress",
    "resilience": "_async_get_resilience",
    "spo2": "_async_get_spo2",
    "vo2_max": "_async_get_vo2_max",
    "cardiovascular_age": "_async_get_cardiovascular_age",
    "sleep_time": "_async_get_sleep_time",
    "workout": "_async_get_workout",
    "session": "_async_get_session",
    "tag": "_async_get_tag",
    "enhanced_tag": "_async_get_enhanced_tag",
    "rest_mode": "_async_get_rest_mode",
    "ring_battery_level": "_async_get_ring_battery_level",
    "ring_configuration": "_async_get_ring_configuration",
}


def _utc_param(moment: datetime) -> str:
    """Format an aware datetime as an Oura UTC datetime parameter."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class OuraApiClient:
    """Oura API client."""

    def __init__(self, hass: HomeAssistant, session: OAuth2Session, entry: ConfigEntry) -> None:
        """Initialize the API client."""
        self.hass = hass
        self.session = session
        self.entry = entry
        self._client_session: ClientSession | None = None

    @property
    def client_session(self) -> ClientSession:
        """Get aiohttp client session."""
        if self._client_session is None:
            self._client_session = async_get_clientsession(self.hass)
        return self._client_session

    def _local_start(self, day: date) -> datetime:
        """Return midnight of ``day`` in Home Assistant's time zone."""
        return datetime.combine(day, time(), tzinfo=ZoneInfo(self.hass.config.time_zone))

    async def async_get_data(self, days_back: int = 1) -> dict[str, Any]:
        """Get data from Oura API.
        
        Args:
            days_back: Number of days of historical data to fetch (default: 1)
        """
        local_tz = ZoneInfo(self.hass.config.time_zone)
        today = datetime.now(tz=local_tz).date()
        end_date = today + timedelta(days=1)  # Oura API end_date is exclusive
        start_date = today - timedelta(days=days_back)

        results = await asyncio.gather(
            *(getattr(self, method_name)(start_date, end_date) for method_name in API_ENDPOINTS.values()),
            return_exceptions=True,
        )

        # A rejected refresh_token fails every endpoint identically, and each one
        # would otherwise be swallowed below as an ordinary per-endpoint outage
        # (data[key] = {}), which hides the fact that reauthentication is needed.
        # Propagate it so the coordinator can convert it into ConfigEntryAuthFailed.
        for result in results:
            if isinstance(result, OAuth2TokenRequestReauthError):
                raise result

        data: dict[str, Any] = {}
        failed_endpoints = 0
        total_endpoints = len(API_ENDPOINTS)

        for (key, _), result in zip(API_ENDPOINTS.items(), results):
            if isinstance(result, Exception):
                failed_endpoints += 1
                _LOGGER.debug("Error fetching %s data: %s", key, result)
                data[key] = {}
            else:
                # Heart rate and battery fetches absorb non-auth errors of single
                # requests to keep the data of the others. Count those absorbed
                # failures here for connectivity diagnostics.
                if isinstance(result, dict) and result.pop(_PARTIAL_FETCH_MARKER, False):
                    failed_endpoints += 1
                    _LOGGER.debug("Error fetching %s data: one or more requests failed", key)
                data[key] = result

        if failed_endpoints >= total_endpoints * 0.5:
            _LOGGER.warning(
                "Network connectivity issue: %d/%d API endpoints failed. "
                "Will retry on next update cycle.",
                failed_endpoints, total_endpoints
            )

        return data

    async def _async_get_sleep(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get sleep data."""
        url = f"{API_BASE_URL}/daily_sleep"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        return await self._async_get_range(url, params)

    async def _async_get_readiness(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get readiness data."""
        url = f"{API_BASE_URL}/daily_readiness"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        return await self._async_get_range(url, params)

    async def _async_get_activity(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get activity data; the lead day's record covers the first hours of start_date."""
        return await self._async_get_day_range("daily_activity", start_date, end_date)

    async def _async_get_heartrate(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get heart rate data, following pagination and batching >30-day ranges."""
        url = f"{API_BASE_URL}/heartrate"
        # Oura reads the naive datetimes below as UTC.
        heartrate_coverage = datetime.combine(start_date, time(), tzinfo=UTC)
        days_range = (end_date - start_date).days

        if days_range > 30:
            all_data: list[Any] = []
            had_outage = False
            current_start = start_date
            while current_start < end_date:
                current_end = min(current_start + timedelta(days=30), end_date)
                params = {
                    "start_datetime": f"{current_start.isoformat()}T00:00:00",
                    "end_datetime": f"{current_end.isoformat()}T23:59:59",
                    "fields": "timestamp,bpm",
                }
                try:
                    batch = await self._async_get_all_pages(url, params)
                    all_data.extend(batch)
                except OAuth2TokenRequestReauthError:
                    # A rejected refresh token is not a per-batch outage: it
                    # must reach async_get_data so the coordinator can raise
                    # ConfigEntryAuthFailed, as the comment there states.
                    raise
                except Exception as err:
                    had_outage = True
                    _LOGGER.warning(
                        "Failed to fetch heart rate data for %s to %s: %s",
                        current_start, current_end, err,
                    )
                current_start = current_end + timedelta(days=1)
            result: dict[str, Any] = {"data": all_data, "coverage_start": heartrate_coverage}
            if had_outage:
                result[_PARTIAL_FETCH_MARKER] = True
            return result

        params = {
            "start_datetime": f"{start_date.isoformat()}T00:00:00",
            "end_datetime": f"{end_date.isoformat()}T23:59:59",
            "fields": "timestamp,bpm",
        }
        try:
            return {
                "data": await self._async_get_all_pages(url, params),
                "coverage_start": heartrate_coverage,
            }
        except OAuth2TokenRequestReauthError:
            raise
        except Exception as err:
            _LOGGER.debug("Heart rate endpoint failed: %s", err)
            return {"data": [], _PARTIAL_FETCH_MARKER: True}

    async def _async_get_sleep_detail(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get detailed sleep data including HRV.

        Oura filters /sleep by bedtime_start, so a session that belongs to
        start_date but began the evening before is missed. The lead day fetched
        before start_date catches it; that day's own records are incomplete and
        stay out of ``data`` (#86).
        """
        return await self._async_get_day_range("sleep", start_date, end_date)

    async def _async_get_stress(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get daily stress data."""
        url = f"{API_BASE_URL}/daily_stress"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        return await self._async_get_range(url, params)

    async def _async_get_resilience(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get daily resilience data.
        
        Note: This endpoint may return 401 if the user hasn't authorized the required scope
        or if their ring/subscription doesn't support this feature.
        """
        url = f"{API_BASE_URL}/daily_resilience"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        try:
            return await self._async_get_range(url, params)
        except ClientResponseError as err:
            if err.status in (401, 403):  # Feature not available or subscription expired
                return {"data": []}
            raise

    async def _async_get_spo2(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get daily SpO2 (blood oxygen) data. Available for Gen3, Oura Ring 4, and Ring 5.

        Note: This endpoint may return 401 if the user hasn't authorized the spo2Daily scope
        or if their ring doesn't support SpO2.
        """
        url = f"{API_BASE_URL}/daily_spo2"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        try:
            return await self._async_get_range(url, params)
        except ClientResponseError as err:
            if err.status in (401, 403):  # Feature not available (Gen3/Ring4 only) or subscription expired
                return {"data": []}
            raise

    async def _async_get_vo2_max(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get VO2 Max fitness data.
        
        Note: This endpoint may return 401 if the user hasn't authorized the required scope
        or if their ring/subscription doesn't support this feature.
        """
        url = f"{API_BASE_URL}/vO2_max"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        try:
            return await self._async_get_range(url, params)
        except ClientResponseError as err:
            if err.status in (401, 403):  # Feature not available or subscription expired
                return {"data": []}
            raise

    async def _async_get_cardiovascular_age(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get daily cardiovascular age data.
        
        Note: This endpoint may return 401 if the user hasn't authorized the required scope
        or if their ring/subscription doesn't support this feature.
        """
        url = f"{API_BASE_URL}/daily_cardiovascular_age"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        try:
            return await self._async_get_range(url, params)
        except ClientResponseError as err:
            if err.status in (401, 403):  # Feature not available or subscription expired
                return {"data": []}
            raise

    async def _async_get_sleep_time(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get optimal sleep time recommendations."""
        url = f"{API_BASE_URL}/sleep_time"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        return await self._async_get_range(url, params)

    async def _async_get_workout(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get workout data."""
        return await self._async_get_optional_day_range("workout", start_date, end_date)

    async def _async_get_session(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get session data."""
        return await self._async_get_optional_day_range("session", start_date, end_date)

    async def _async_get_tag(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get tag data."""
        url = f"{API_BASE_URL}/tag"
        params = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        try:
            return await self._async_get_range(url, params)
        except ClientResponseError as err:
            if err.status in (401, 403):
                return {"data": []}
            raise

    async def _async_get_enhanced_tag(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get enhanced tag data."""
        return await self._async_get_optional_day_range("enhanced_tag", start_date, end_date, day_key="start_day")

    async def _async_get_rest_mode(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get rest mode period data."""
        return await self._async_get_optional_day_range("rest_mode_period", start_date, end_date, day_key="start_day")

    async def _async_get_ring_battery_level(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get every ring battery sample of the range, or the newest sample when the ring has not synced in it.

        The 6 hours before coverage start show whether a charge was already running then.
        A failed 30-day window loses only its samples; ``failed_windows`` lists the
        (start, end) of each.
        """
        url = f"{API_BASE_URL}/ring_battery_level"
        coverage = self._local_start(start_date)
        # Window arithmetic in UTC: Oura limits a range to 30 days, and adding
        # 30 days to a local time across a DST change gives 30 days and 1 hour.
        window_start = (coverage - _BATTERY_LEAD).astimezone(UTC)
        end = self._local_start(end_date).astimezone(UTC)
        result: dict[str, Any] = {"data": [], "coverage_start": coverage}
        try:
            while window_start < end:
                window_end = min(window_start + _BATTERY_MAX_RANGE, end)
                params = {
                    "start_datetime": _utc_param(window_start),
                    "end_datetime": _utc_param(window_end),
                }
                try:
                    result["data"].extend((await self._async_get_range(url, params, not_found_ok=True))["data"])
                except OAuth2TokenRequestReauthError:
                    raise
                except Exception as err:
                    if isinstance(err, ClientResponseError) and err.status in (401, 403, 404):
                        raise
                    _LOGGER.warning(
                        "Failed to fetch ring battery data for %s to %s: %s", window_start, window_end, err
                    )
                    result[_PARTIAL_FETCH_MARKER] = True
                    result.setdefault("failed_windows", []).append((window_start, window_end))
                window_start = window_end
            if not result["data"] and "failed_windows" not in result:
                result["data"] = (
                    await self._async_get(url, {"latest": "true"}, not_found_ok=True)
                ).get("data", [])
        except ClientResponseError as err:
            if err.status in (401, 403, 404):
                return {"data": []}
            raise
        return result

    async def _async_get_ring_configuration(self, start_date: datetime.date, end_date: datetime.date) -> dict[str, Any]:
        """Get ring configuration (hardware type, firmware version, color, design, size)."""
        url = f"{API_BASE_URL}/ring_configuration"
        try:
            return await self._async_get(url)
        except ClientResponseError as err:
            if err.status in (401, 403):
                return {"data": []}
            raise

    async def _async_get_all_pages(
        self, url: str, params: dict[str, Any], *, not_found_ok: bool = False
    ) -> list[Any]:
        """Fetch all pages for a paginated endpoint, following next_token links."""
        all_data: list[Any] = []
        current_params: dict[str, Any] = dict(params)
        while True:
            page = await self._async_get(url, current_params, not_found_ok=not_found_ok)
            all_data.extend(page.get("data", []))
            next_token = page.get("next_token")
            if not next_token:
                break
            current_params = {"next_token": next_token}
        return all_data

    async def _async_get_day_range(
        self, path: str, start_date: date, end_date: date, day_key: str = "day"
    ) -> dict[str, Any]:
        """Fetch a day-filtered endpoint with one lead day for the intraday history.

        ``data`` holds the records from start_date on, as a query from start_date
        returns them. Records of the day before go to ``lead``: Oura's days follow
        the user's time zone, so the day before can hold the first hours after
        ``coverage_start``, local midnight of start_date.
        """
        result = await self._async_get_range(
            f"{API_BASE_URL}/{path}",
            {"start_date": (start_date - timedelta(days=1)).isoformat(), "end_date": end_date.isoformat()},
        )
        start_iso = start_date.isoformat()
        data: list[dict[str, Any]] = []
        lead: list[dict[str, Any]] = []
        for record in result["data"]:
            (data if (record.get(day_key) or "") >= start_iso else lead).append(record)
        return {"data": data, "lead": lead, "coverage_start": self._local_start(start_date)}

    async def _async_get_optional_day_range(
        self, path: str, start_date: date, end_date: date, day_key: str = "day"
    ) -> dict[str, Any]:
        """Fetch a day-filtered endpoint the user's membership may not include."""
        try:
            return await self._async_get_day_range(path, start_date, end_date, day_key)
        except ClientResponseError as err:
            if err.status in (401, 403):
                return {"data": []}
            raise

    async def async_get_rest_mode_period(self, document_id: str) -> dict[str, Any] | None:
        """Get one rest mode period by id, or None when Oura no longer has it."""
        try:
            return await self._async_get(f"{API_BASE_URL}/rest_mode_period/{document_id}", not_found_ok=True)
        except ClientResponseError as err:
            if err.status == 404:
                return None
            raise

    async def _async_get_range(
        self, url: str, params: dict[str, Any], *, not_found_ok: bool = False
    ) -> dict[str, Any]:
        """Fetch a date-range endpoint across all pages.

        Oura caps each page at 1,000 documents, so long historical imports and
        reconciles would otherwise silently stop after the first page (issue #88).
        """
        return {"data": await self._async_get_all_pages(url, params, not_found_ok=not_found_ok)}

    async def _async_get(
        self, url: str, params: dict[str, Any] | None = None, *, not_found_ok: bool = False
    ) -> dict[str, Any]:
        """Make GET request to Oura API, retrying once on 429 per Retry-After."""
        try:
            return await self._async_get_request(url, params, not_found_ok=not_found_ok)
        except ClientResponseError as err:
            if err.status != 429:
                raise
            wait = self._rate_limit_wait_seconds(err)
            _LOGGER.warning(
                "Rate limited fetching %s (tier=%s); retrying once in %.1fs",
                url,
                err.headers.get("X-RateLimit-Tier", "unknown") if err.headers else "unknown",
                wait,
            )
            await asyncio.sleep(wait)
            return await self._async_get_request(url, params, not_found_ok=not_found_ok)

    @staticmethod
    def _rate_limit_wait_seconds(err: ClientResponseError) -> float:
        """Read Retry-After if present, else fall back to the capped default wait."""
        retry_after = err.headers.get("Retry-After") if err.headers else None
        if retry_after is not None:
            try:
                return min(float(retry_after), _MAX_RATE_LIMIT_WAIT_SECONDS)
            except ValueError:
                pass
        return _MAX_RATE_LIMIT_WAIT_SECONDS

    async def _async_get_request(
        self, url: str, params: dict[str, Any] | None = None, *, not_found_ok: bool = False
    ) -> dict[str, Any]:
        """Make a single GET request to Oura API (no retry)."""
        try:
            # Ensure token is valid and get the token data
            await self.session.async_ensure_token_valid()

            # Access the token directly from the session
            if not self.session.valid_token or not self.session.token:
                _LOGGER.error(
                    "OAuth session has no valid token. Valid: %s, Token exists: %s",
                    self.session.valid_token,
                    self.session.token is not None
                )
                raise ValueError("Failed to get valid OAuth token")

            token = self.session.token

            if 'access_token' not in token:
                _LOGGER.error("Token missing access_token. Token keys: %s", list(token.keys()))
                raise ValueError("OAuth token missing access_token")

            headers = {
                "Authorization": f"Bearer {token['access_token']}",
                "User-Agent": USER_AGENT,
            }

            async with self.client_session.get(url, headers=headers, params=params) as response:
                response.raise_for_status()
                return await response.json()
        except ClientResponseError as err:
            # 401/403 are handled gracefully by callers for optional features; 429 is
            # retried once by _async_get. Logging those here would be noise, not signal.
            if err.status == 404 and not_found_ok:
                _LOGGER.debug("Not found fetching %s: %s", url, err)
            elif err.status not in (401, 403, 429):
                _LOGGER.error("Error fetching data from %s: %s", url, err)
            raise
        except (TypeError, KeyError) as err:
            # Handle token validation failures
            _LOGGER.error("Token error fetching data from %s: %s", url, err)
            raise
        except Exception as err:
            # Use warning for connection errors, error for other issues
            log_msg = "Unexpected error fetching data from %s: %s"
            if "Cannot connect" in str(err) or "Domain name not found" in str(err) or "Timeout" in str(err):
                _LOGGER.warning(log_msg, url, err)
            else:
                _LOGGER.error(log_msg, url, err)
            raise

