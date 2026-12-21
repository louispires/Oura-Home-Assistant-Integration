"""DataUpdateCoordinator for Oura Ring."""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2TokenRequestReauthError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import OuraApiClient
from .const import (
    DOMAIN,
    DEFAULT_UPDATE_INTERVAL,
    CONF_STATISTICS_RECONCILE_DAYS,
    DEFAULT_STATISTICS_RECONCILE_DAYS,
)
from .history import (
    REST_MODE,
    OuraEvent,
    OuraEventStore,
    OuraHourlyHistory,
    build_history,
)
from .lifetime import OuraLifetimeCounters
from .statistics import async_import_statistics

_LOGGER = logging.getLogger(__name__)


class OuraDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Class to manage fetching Oura Ring data."""

    def __init__(
        self,
        hass: HomeAssistant,
        api_client: OuraApiClient,
        entry: ConfigEntry,
        update_interval_minutes: int = DEFAULT_UPDATE_INTERVAL,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=update_interval_minutes),
        )
        self.api_client = api_client
        self.entry = entry
        self.historical_data_loaded = False
        self._last_reconcile_day: date | None = None
        self.lifetime = OuraLifetimeCounters(hass, entry)
        self.history = OuraHourlyHistory(hass, entry)
        self.events = OuraEventStore(hass, entry.entry_id)
        # Imports run in poll order, each reading the sum baseline the previous one wrote.
        self._history_lock = asyncio.Lock()
        # Poll payload waiting for the import worker, and whether it is a reconcile.
        self._pending_history: tuple[dict[str, Any], bool] | None = None
        self._history_task: asyncio.Task[None] | None = None
        # History days to retry the lifetime counter initialisation with, if it failed.
        self._lifetime_retry_days: int | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        """Update data via API."""
        try:
            # Once per day, widen the fetch to reconcile late-arriving data into
            # long-term statistics; otherwise keep the poll lightweight (1 day).
            reconcile_days = self.entry.options.get(
                CONF_STATISTICS_RECONCILE_DAYS, DEFAULT_STATISTICS_RECONCILE_DAYS
            )
            today = dt_util.now().date()
            should_reconcile = (
                reconcile_days > 0 and self._last_reconcile_day != today
            )
            days_back = reconcile_days if should_reconcile else 1

            data = await self.api_client.async_get_data(days_back=days_back)
            # Entity state always comes from the regular 1-day window. Processing the
            # wide reconcile fetch would bring back values older than that window for
            # a single poll a day, so stale scores flap between a value and unavailable.
            state_data = (
                await self.api_client.async_get_data(days_back=1)
                if should_reconcile
                else data
            )
            processed_data = self._process_data(state_data)

            # Check if we got any actual data back
            # If all endpoints failed, processed_data will be empty
            if not processed_data:
                _LOGGER.warning(
                    "No data returned from API (all endpoints failed). "
                    "Keeping existing data if available. Will retry in %s minutes.",
                    self.update_interval.total_seconds() / 60,
                )
                # If we have existing data, keep it
                if self.data:
                    return self.data
                # If no existing data, this is a problem
                raise UpdateFailed("No data available from API")

            # Reconcile statistics with the wider window (idempotent upsert).
            if should_reconcile:
                try:
                    await async_import_statistics(self.hass, data, self.entry)
                    self._last_reconcile_day = today
                    _LOGGER.debug(
                        "Reconciled statistics over last %d days", reconcile_days
                    )
                except Exception as stats_err:
                    # Don't fail the poll if reconciliation hits an error; retry next day.
                    _LOGGER.warning(
                        "Statistics reconciliation failed (will retry): %s", stats_err
                    )
                if self._lifetime_retry_days and not self.lifetime.initialized:
                    await self._async_try_initialize_lifetime(self._lifetime_retry_days)

            self._queue_history_import(data, reconcile=should_reconcile)

            # Last step before returning: late-data moves are timed to the state write.
            await self._async_update_lifetime(data, processed_data)
            return processed_data

        except OAuth2TokenRequestReauthError as err:
            # Oura's token endpoint rejected our refresh_token (HTTP 4xx from
            # /oauth/token). The credentials are no longer valid — falling through to
            # the generic handler below would silently keep serving stale data forever,
            # since HA never gets the chance to raise the "Reauthenticate" UI prompt.
            _LOGGER.warning(
                "Oura token refresh rejected by the API (reauthentication required): %s",
                err,
            )
            raise ConfigEntryAuthFailed(
                f"Oura token refresh was rejected, reauthentication required: {err}"
            ) from err

        except Exception as err:
            # Log the error but keep existing data to maintain sensor states
            # This handles transient network issues gracefully
            _LOGGER.warning(
                "Error communicating with API (%s) (will retry in %s minutes): %s",
                type(err).__name__,
                self.update_interval.total_seconds() / 60,
                err
            )

            # If we have existing data, return it to keep sensors showing last known values
            if self.data:
                _LOGGER.debug("Keeping existing data due to transient error")
                return self.data

            # If no existing data (first run), raise the error
            raise UpdateFailed(f"Error communicating with API: {err}") from err

    async def async_load_historical_data(self, days: int) -> None:
        """Load historical data on first setup.

        Args:
            days: Number of days of historical data to fetch
        """
        try:
            _LOGGER.info("Loading %d days of historical data...", days)
            historical_data = await self.api_client.async_get_data(days_back=days)

            if self.lifetime.initialized:
                await self._async_update_lifetime(historical_data, {})
            else:
                await self._async_try_initialize_lifetime(days, historical_data)
            self._publish_lifetime()

            # Import historical data as long-term statistics
            try:
                await async_import_statistics(self.hass, historical_data, self.entry)
                _LOGGER.info("Historical data loaded successfully")
            except Exception as stats_err:
                _LOGGER.error("Failed to import statistics: %s", stats_err)
                raise
            await self._async_import_history(historical_data, reconcile=False)

            self.historical_data_loaded = True
        except Exception as err:
            _LOGGER.error("Failed to fetch historical data: %s", err)
            raise

    def mark_reconciled_today(self) -> None:
        """Skip today's automatic reconcile (e.g. a full import covers it)."""
        self._last_reconcile_day = dt_util.now().date()

    def reset_reconcile_marker(self) -> None:
        """Let the next poll run the automatic reconcile."""
        self._last_reconcile_day = None

    async def async_reconcile_statistics(self, days: int) -> None:
        """Re-import a recent window of data into long-term statistics on demand.

        Idempotent: overlapping runs upsert by (statistic_id, start) and sum
        continuity is preserved by seeding from the prior stored cumulative sum.
        """
        _LOGGER.info("Reconciling statistics over last %d days...", days)
        data = await self.api_client.async_get_data(days_back=days)
        await async_import_statistics(self.hass, data, self.entry)
        await self._async_import_history(data, reconcile=True)
        self._last_reconcile_day = dt_util.now().date()
        await self._async_update_lifetime(data, {})
        self._publish_lifetime()
        _LOGGER.info("Statistics reconciliation complete")

    def _queue_history_import(self, data: dict[str, Any], *, reconcile: bool) -> None:
        """Import a poll's history in the background, keeping only the newest waiting payload.

        The recorder may be slow; the poll must not wait for it. A waiting
        reconcile is kept over a plain poll: its window covers the poll's day too.
        """
        if self._pending_history is None or reconcile or not self._pending_history[1]:
            self._pending_history = (data, reconcile)
        if self._history_task is None or self._history_task.done():
            self._history_task = self.entry.async_create_background_task(
                self.hass, self._async_drain_history(), "oura_history_import", eager_start=False
            )

    async def _async_drain_history(self) -> None:
        while self._pending_history is not None:
            data, reconcile = self._pending_history
            self._pending_history = None
            await self._async_import_history(data, reconcile=reconcile)

    async def _async_import_history(self, data: dict[str, Any], *, reconcile: bool) -> None:
        """Write intraday history; a failure must not cost the poll its data.

        A reconcile rewrites every hour of its window, also hours the database
        holds differently from the last write.
        """
        try:
            history = await self.hass.async_add_executor_job(build_history, data, dt_util.utcnow())
            refreshed, removed = (
                await self._async_refresh_ongoing_rest_modes(history.events) if reconcile else ([], set())
            )
            async with self._history_lock:
                if reconcile:
                    self.history.clear()
                await self.history.async_write(history)
                self.events.async_merge([*history.events, *refreshed], history.event_coverage, removed)
        except Exception as err:
            _LOGGER.warning(
                "Intraday history import failed (the next poll retries the last day; "
                "oura.reconcile_statistics refills older days): %s",
                err,
            )

    async def _async_refresh_ongoing_rest_modes(
        self, events: list[OuraEvent]
    ) -> tuple[list[OuraEvent], set[str]]:
        """Fetch stored ongoing rest modes the fetch window no longer returns.

        The list endpoint filters by start day, so a rest mode longer than the
        window would otherwise stay ongoing forever. Only reconciles call this,
        once a day, and the store drops a rest mode after ONGOING_MAX_AGE, so
        each one is fetched about 30 times at most.
        """
        fetched = {event.uid for event in events}
        refreshed: list[OuraEvent] = []
        removed: set[str] = set()
        for stored in self.events.ongoing(REST_MODE.kind):
            if stored.uid in fetched:
                continue
            try:
                record = await self.api_client.async_get_rest_mode_period(stored.uid)
            except Exception as err:
                _LOGGER.debug("Could not refresh rest mode %s (will retry): %s", stored.uid, err)
                continue
            if record is None:
                removed.add(stored.uid)
                continue
            if not record.get(REST_MODE.start_key):
                record = {**record, REST_MODE.start_key: stored.start.isoformat()}
            if event := REST_MODE.event(record):
                refreshed.append(event)
        return refreshed, removed

    async def async_flush_events(self) -> None:
        """Write pending history events now.

        Under the import lock, so no import merges between this write and the
        entry unload cancelling the imports still queued.
        """
        async with self._history_lock:
            await self.events.async_flush()

    async def async_initialize_lifetime(self, days: int) -> None:
        """Load the lifetime counters' history once (installs from before the counters)."""
        if await self._async_try_initialize_lifetime(days):
            self._publish_lifetime()

    async def _async_try_initialize_lifetime(
        self, days: int, data: dict[str, Any] | None = None
    ) -> bool:
        """Initialise the lifetime counters; on failure retry with the daily reconcile."""
        try:
            if data is None:
                data = await self.api_client.async_get_data(days_back=days)
            await self.lifetime.async_initialize(data)
        except Exception as err:
            self._lifetime_retry_days = days
            _LOGGER.warning(
                "Could not initialise lifetime counters (will retry with the daily reconcile): %s",
                err,
            )
            return False
        self._lifetime_retry_days = None
        return True

    async def _async_update_lifetime(
        self, data: dict[str, Any], processed: dict[str, Any]
    ) -> None:
        """Feed fetched data to the lifetime counters and add their states to ``processed``."""
        if not self.lifetime.initialized:
            return
        try:
            await self.lifetime.async_update(data)
        except Exception as err:
            _LOGGER.warning("Lifetime counter update failed: %s", err)
        processed.update(self.lifetime.values())

    def _publish_lifetime(self) -> None:
        """Push the current counter states to the entities outside a poll."""
        if self.data is not None and self.lifetime.initialized:
            self.async_set_updated_data({**self.data, **self.lifetime.values()})

    def _process_data(self, data: dict[str, Any]) -> dict[str, Any]:
        """Process the raw API data into sensor values.

        Orchestrates processing of all data sources by delegating to specialized methods.
        """
        processed = {}

        # Process each data type using specialized methods
        self._process_sleep_scores(data, processed)
        self._process_sleep_details(data, processed)
        self._process_readiness(data, processed)
        self._process_activity(data, processed)
        self._process_heart_rate(data, processed)
        self._process_stress(data, processed)
        self._process_resilience(data, processed)
        self._process_spo2(data, processed)
        self._process_vo2_max(data, processed)
        self._process_cardiovascular_age(data, processed)
        self._process_sleep_time(data, processed)
        self._process_workout(data, processed)
        self._process_session(data, processed)
        self._process_tag(data, processed)
        self._process_enhanced_tag(data, processed)
        self._process_rest_mode(data, processed)
        self._process_ring_battery_level(data, processed)
        self._process_ring_configuration(data, processed)

        return processed

    @staticmethod
    def _parse_api_day(day_value: str | None) -> date | None:
        """Parse an API day value to a date."""
        if not day_value:
            return None

        try:
            return datetime.fromisoformat(day_value.split("T")[0]).date()
        except ValueError:
            try:
                return datetime.strptime(day_value.split("T")[0], "%Y-%m-%d").date()
            except ValueError:
                return None

    @staticmethod
    def _parse_iso_datetime(value: str | None) -> datetime | None:
        """Parse an ISO 8601 datetime string."""
        if not value:
            return None

        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)
        except (ValueError, AttributeError):
            return None

    def _process_sleep_scores(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process sleep scores (contribution scores, not durations)."""
        if sleep_data := data.get("sleep", {}).get("data"):
            if sleep_data and len(sleep_data) > 0:
                latest_sleep = sleep_data[-1]
                processed["sleep_score"] = latest_sleep.get("score")
                # Store the data date for verification
                if day := latest_sleep.get("day"):
                    processed["_data_date"] = day
                if contributors := latest_sleep.get("contributors"):
                    processed["restfulness"] = contributors.get("restfulness")
                    processed["sleep_timing"] = contributors.get("timing")
                    processed["deep_sleep_score"] = contributors.get("deep_sleep")
                    processed["rem_sleep_score"] = contributors.get("rem_sleep")
                    processed["total_sleep_score"] = contributors.get("total_sleep")
                    processed["sleep_latency_score"] = contributors.get("latency")

    @staticmethod
    def _parse_api_timestamp(value: Any) -> datetime | None:
        """Parse an Oura ISO 8601 timestamp into a timezone-aware datetime."""
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            return None

    def _process_latest_sleep_session(
        self, sleep_detail_data: list[dict[str, Any]], processed: dict[str, Any]
    ) -> None:
        """Expose the chronologically most recent sleep session (incl. naps).

        Unlike bedtime_start/end (which prefer the primary long_sleep), this tracks
        the latest session by bedtime_start and updates as soon as Oura exposes it,
        even while still in progress. latest_bedtime_end stays tied to the same record
        and is left unset (unavailable) until Oura provides the end timestamp.
        """
        candidates = [
            (ts, r)
            for r in sleep_detail_data
            if r.get("type") in ("long_sleep", "sleep", "late_nap")
            and (ts := self._parse_api_timestamp(r.get("bedtime_start"))) is not None
        ]
        if not candidates:
            return

        _, latest = max(candidates, key=lambda item: item[0])
        processed["latest_bedtime_start"] = self._parse_api_timestamp(
            latest.get("bedtime_start")
        )
        if (end := self._parse_api_timestamp(latest.get("bedtime_end"))) is not None:
            processed["latest_bedtime_end"] = end

    def _process_sleep_details(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process detailed sleep data (actual durations and HRV)."""
        sleep_detail_data = data.get("sleep_detail", {}).get("data") or []

        # Latest session (any type) is independent of the primary long_sleep selection.
        self._process_latest_sleep_session(sleep_detail_data, processed)

        # Only use completed records (both timestamps present). Oura returns in-progress
        # records during active sleep with bedtime_end=null, which causes bedtime sensors
        # to go Unknown or show the current night's start time rather than the last
        # completed sleep.
        completed = [
            r for r in sleep_detail_data
            if r.get("bedtime_start") and r.get("bedtime_end")
        ]

        # Discard records older than 2 days and sort ascending by day so [-1] always
        # picks the most recent calendar date, regardless of API response ordering.
        today = dt_util.now().date()
        max_age = today - timedelta(days=2)
        completed = [
            r for r in completed
            if (self._parse_api_day(r.get("day")) or date.min) >= max_age
        ]
        completed.sort(key=lambda r: (
            self._parse_api_day(r.get("day")) or date.min,
            r.get("total_sleep_duration") or 0,
        ))

        if completed:
            # Prefer long_sleep (main overnight sleep >3h) over naps when multiple
            # completed records exist for the same day.
            main_sleep = [r for r in completed if r.get("type") == "long_sleep"]
            latest_sleep_detail = (main_sleep or completed)[-1]
            processed["_day_sleep_detail"] = self._parse_api_day(latest_sleep_detail.get("day"))
        else:
            # No completed record yet (e.g. ring not synced after midnight).
            # Preserve last known bedtime values so sensors don't flip to Unknown.
            if self.data:
                for key in ("bedtime_start", "bedtime_end"):
                    if (existing := self.data.get(key)) is not None:
                        processed[key] = existing
            return

        if (efficiency := latest_sleep_detail.get("efficiency")) is not None:
            processed["sleep_efficiency"] = efficiency

        # Extract duration values
        total_sleep_seconds = latest_sleep_detail.get("total_sleep_duration")
        deep_sleep_seconds = latest_sleep_detail.get("deep_sleep_duration")
        rem_sleep_seconds = latest_sleep_detail.get("rem_sleep_duration")
        light_sleep_seconds = latest_sleep_detail.get("light_sleep_duration")

        # Convert durations from seconds to hours
        if total_sleep_seconds:
            processed["total_sleep_duration"] = total_sleep_seconds / 3600
        if deep_sleep_seconds:
            processed["deep_sleep_duration"] = deep_sleep_seconds / 3600
        if rem_sleep_seconds:
            processed["rem_sleep_duration"] = rem_sleep_seconds / 3600
        if light_sleep_seconds:
            processed["light_sleep_duration"] = light_sleep_seconds / 3600
        if awake := latest_sleep_detail.get("awake_time"):
            processed["awake_time"] = awake / 3600
        if latency := latest_sleep_detail.get("latency"):
            processed["sleep_latency"] = latency / 60  # Convert to minutes
        if time_in_bed := latest_sleep_detail.get("time_in_bed"):
            processed["time_in_bed"] = time_in_bed / 3600

        # Calculate sleep stage percentages
        if total_sleep_seconds and total_sleep_seconds > 0:
            if deep_sleep_seconds is not None:
                processed["deep_sleep_percentage"] = round(
                    (deep_sleep_seconds / total_sleep_seconds) * 100, 1
                )
            if rem_sleep_seconds is not None:
                processed["rem_sleep_percentage"] = round(
                    (rem_sleep_seconds / total_sleep_seconds) * 100, 1
                )

        # HRV during sleep
        if average_hrv := latest_sleep_detail.get("average_hrv"):
            processed["average_sleep_hrv"] = average_hrv

        # Bedtime timestamps (when you went to sleep and woke up)
        if bedtime_start := latest_sleep_detail.get("bedtime_start"):
            try:
                processed["bedtime_start"] = datetime.fromisoformat(bedtime_start.replace('Z', '+00:00'))
            except (ValueError, AttributeError) as e:
                _LOGGER.debug("Error parsing bedtime_start '%s': %s", bedtime_start, e)

        if bedtime_end := latest_sleep_detail.get("bedtime_end"):
            try:
                processed["bedtime_end"] = datetime.fromisoformat(bedtime_end.replace('Z', '+00:00'))
            except (ValueError, AttributeError) as e:
                _LOGGER.debug("Error parsing bedtime_end '%s': %s", bedtime_end, e)

        if lowest_heart_rate := latest_sleep_detail.get("lowest_heart_rate"):
            processed["lowest_sleep_heart_rate"] = lowest_heart_rate
        if average_heart_rate := latest_sleep_detail.get("average_heart_rate"):
            processed["average_sleep_heart_rate"] = average_heart_rate

        # Low battery alert flag (always set, defaults to False)
        processed["low_battery_alert"] = latest_sleep_detail.get("low_battery_alert", False)

        # Sleep analysis reason (how sleep was detected: foreground/background)
        if reason := latest_sleep_detail.get("sleep_analysis_reason"):
            processed["sleep_analysis_reason"] = reason

        if (average_breath := latest_sleep_detail.get("average_breath")) is not None:
            processed["average_breath"] = average_breath
        if (restless_periods := latest_sleep_detail.get("restless_periods")) is not None:
            processed["restless_periods"] = restless_periods
        if (sleep_score_delta := latest_sleep_detail.get("sleep_score_delta")) is not None:
            processed["sleep_score_delta"] = sleep_score_delta
        if (readiness_score_delta := latest_sleep_detail.get("readiness_score_delta")) is not None:
            processed["readiness_score_delta"] = readiness_score_delta

    def _process_readiness(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process readiness data (contributors are scores 1-100)."""
        if readiness_data := data.get("readiness", {}).get("data"):
            if readiness_data and len(readiness_data) > 0:
                latest_readiness = readiness_data[-1]
                processed["readiness_score"] = latest_readiness.get("score")
                processed["temperature_deviation"] = latest_readiness.get("temperature_deviation")
                processed["temperature_trend_deviation"] = latest_readiness.get("temperature_trend_deviation")

                if contributors := latest_readiness.get("contributors"):
                    processed["resting_heart_rate"] = contributors.get("resting_heart_rate")
                    processed["hrv_balance"] = contributors.get("hrv_balance")
                    processed["sleep_regularity"] = contributors.get("sleep_regularity")
                    processed["activity_balance"] = contributors.get("activity_balance")
                    processed["body_temperature"] = contributors.get("body_temperature")
                    processed["previous_day_activity"] = contributors.get("previous_day_activity")
                    processed["previous_night"] = contributors.get("previous_night")
                    processed["recovery_index"] = contributors.get("recovery_index")
                    processed["sleep_balance"] = contributors.get("sleep_balance")

    def _process_activity(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process activity data (steps, calories, MET minutes)."""
        if activity_data := data.get("activity", {}).get("data"):
            if activity_data and len(activity_data) > 0:
                latest_activity = activity_data[-1]
                processed["_day_activity"] = self._parse_api_day(latest_activity.get("day"))
                processed["activity_score"] = latest_activity.get("score")
                processed["steps"] = latest_activity.get("steps")
                processed["active_calories"] = latest_activity.get("active_calories")
                processed["total_calories"] = latest_activity.get("total_calories")
                processed["target_calories"] = latest_activity.get("target_calories")
                processed["met_min_high"] = latest_activity.get("high_activity_met_minutes")
                processed["met_min_medium"] = latest_activity.get("medium_activity_met_minutes")
                processed["met_min_low"] = latest_activity.get("low_activity_met_minutes")
                if (t := latest_activity.get("high_activity_time")) is not None:
                    processed["high_activity_time"] = t / 60
                if (t := latest_activity.get("medium_activity_time")) is not None:
                    processed["medium_activity_time"] = t / 60
                if (t := latest_activity.get("low_activity_time")) is not None:
                    processed["low_activity_time"] = t / 60

                if contributors := latest_activity.get("contributors"):
                    processed["meet_daily_targets"] = contributors.get("meet_daily_targets")
                    processed["move_every_hour"] = contributors.get("move_every_hour")
                    processed["recovery_time"] = contributors.get("recovery_time")
                    processed["stay_active"] = contributors.get("stay_active")
                    processed["training_frequency"] = contributors.get("training_frequency")
                    processed["training_volume"] = contributors.get("training_volume")

                if (inactivity_alerts := latest_activity.get("inactivity_alerts")) is not None:
                    processed["inactivity_alerts"] = inactivity_alerts
                if (t := latest_activity.get("non_wear_time")) is not None:
                    processed["non_wear_time"] = t / 60
                if (t := latest_activity.get("resting_time")) is not None:
                    processed["resting_time"] = t / 60
                if (t := latest_activity.get("sedentary_time")) is not None:
                    processed["sedentary_time"] = t / 60
                if (distance := latest_activity.get("equivalent_walking_distance")) is not None:
                    processed["equivalent_walking_distance"] = distance
                if (target_meters := latest_activity.get("target_meters")) is not None:
                    processed["target_meters"] = target_meters

    def _process_heart_rate(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process heart rate data with aggregation from recent readings."""
        if heartrate_data := data.get("heartrate", {}).get("data"):
            if not heartrate_data:
                return

            # Sort by timestamp to guarantee recency regardless of API return order
            sorted_hr = sorted(heartrate_data, key=lambda x: x.get("timestamp", ""))

            latest_hr = sorted_hr[-1]
            processed["current_heart_rate"] = latest_hr.get("bpm")
            if ts := latest_hr.get("timestamp"):
                try:
                    processed["heart_rate_timestamp"] = datetime.fromisoformat(
                        ts.replace("Z", "+00:00")
                    )
                except (ValueError, AttributeError):
                    pass

            # Aggregate readings from the last 24 hours; fall back to last 10 by position
            from datetime import timezone
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            recent_readings = [
                hr.get("bpm") for hr in sorted_hr
                if hr.get("bpm") and hr.get("timestamp") and
                (parsed := self._parse_iso_datetime(hr["timestamp"])) and parsed > cutoff
            ]
            if not recent_readings:
                recent_readings = [hr.get("bpm") for hr in sorted_hr[-10:] if hr.get("bpm")]
            if recent_readings:
                processed["average_heart_rate"] = sum(recent_readings) / len(recent_readings)
                processed["min_heart_rate"] = min(recent_readings)
                processed["max_heart_rate"] = max(recent_readings)

    def _process_stress(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process stress data (durations and day summary)."""
        if stress_data := data.get("stress", {}).get("data"):
            if stress_data and len(stress_data) > 0:
                latest_stress = stress_data[-1]
                processed["_day_stress"] = self._parse_api_day(latest_stress.get("day"))
                if (stress_high := latest_stress.get("stress_high")) is not None:
                    processed["stress_high_duration"] = stress_high / 60
                if (recovery_high := latest_stress.get("recovery_high")) is not None:
                    processed["recovery_high_duration"] = recovery_high / 60
                processed["stress_day_summary"] = latest_stress.get("day_summary")

    def _process_resilience(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process resilience data (level and recovery scores)."""
        if resilience_data := data.get("resilience", {}).get("data"):
            if resilience_data and len(resilience_data) > 0:
                latest_resilience = resilience_data[-1]
                processed["resilience_level"] = latest_resilience.get("level")

                if contributors := latest_resilience.get("contributors"):
                    processed["sleep_recovery_score"] = contributors.get("sleep_recovery")
                    processed["daytime_recovery_score"] = contributors.get("daytime_recovery")
                    processed["stress_resilience_score"] = contributors.get("stress")

    def _process_spo2(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process SpO2 data (blood oxygen - Gen3 and Oura Ring 4 only)."""
        if spo2_data := data.get("spo2", {}).get("data"):
            if spo2_data and len(spo2_data) > 0:
                latest_spo2 = spo2_data[-1]
                if spo2_percentage := latest_spo2.get("spo2_percentage"):
                    processed["spo2_average"] = spo2_percentage.get("average")
                processed["breathing_disturbance_index"] = latest_spo2.get("breathing_disturbance_index")

    def _process_vo2_max(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process VO2 Max fitness data."""
        if vo2_max_data := data.get("vo2_max", {}).get("data"):
            if vo2_max_data and len(vo2_max_data) > 0:
                latest_vo2 = vo2_max_data[-1]
                processed["vo2_max"] = latest_vo2.get("vo2_max")

    def _process_cardiovascular_age(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process cardiovascular age data."""
        if cardiovascular_age_data := data.get("cardiovascular_age", {}).get("data"):
            if cardiovascular_age_data and len(cardiovascular_age_data) > 0:
                latest_cv_age = cardiovascular_age_data[-1]
                processed["cardiovascular_age"] = latest_cv_age.get("vascular_age")
                if (pwv := latest_cv_age.get("pulse_wave_velocity")) is not None:
                    processed["pulse_wave_velocity"] = pwv

    def _process_sleep_time(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process sleep time recommendations (optimal bedtime windows)."""
        if sleep_time_data := data.get("sleep_time", {}).get("data"):
            if sleep_time_data and len(sleep_time_data) > 0:
                latest_sleep_time = sleep_time_data[-1]

                if optimal_bedtime := latest_sleep_time.get("optimal_bedtime"):
                    # Offsets are in seconds from midnight
                    # We need to convert them to a timestamp or time string
                    # For now, let's store the raw offsets or convert if needed
                    # The sensor definition expects a timestamp device class, but that requires a full datetime
                    # Given these are offsets from midnight of the 'day', we can construct a datetime

                    day_str = latest_sleep_time.get("day")
                    day_tz = optimal_bedtime.get("day_tz", 0)
                    start_offset = optimal_bedtime.get("start_offset")
                    end_offset = optimal_bedtime.get("end_offset")

                    if day_str and start_offset is not None:
                        # Construct approximate datetime for start
                        # Note: This is a simplification. Ideally we'd use the timezone info.
                        # But for Home Assistant timestamp sensor, we usually want a UTC ISO string.
                        # Since we don't have easy timezone handling here without external libs,
                        # and the offsets are from midnight, we might need to be careful.
                        # However, the previous implementation expected a value.
                        # Let's try to provide the offset in seconds if the sensor supports it,
                        # or maybe just the raw value if that's what was intended.
                        # Looking at const.py, device_class is "timestamp".

                        # Let's try to construct a proper ISO string if possible,
                        # or just pass the offset if we can't.
                        # Actually, let's look at how we can make this useful.
                        # If we just return the offset, it's not a timestamp.

                        # Let's parse the day
                        from datetime import datetime
                        try:
                            date_obj = datetime.strptime(day_str, "%Y-%m-%d")
                            # Add offsets (which are seconds from midnight)
                            # Note: day_tz is offset from GMT.
                            # If we want UTC time: Local = GMT + offset => GMT = Local - offset
                            # The offsets are from midnight local time?
                            # "Start offset from midnight in second"
                            # If I have 2025-11-10 00:00:00 Local
                            # And start_offset is -3600 (23:00 previous day)
                            # Then local start is 2025-11-09 23:00:00
                            # To get UTC, we subtract the timezone offset.

                            start_dt = date_obj + timedelta(seconds=start_offset) - timedelta(seconds=day_tz)
                            end_dt = date_obj + timedelta(seconds=end_offset) - timedelta(seconds=day_tz)

                            # Ensure we have timezone aware datetime for HA
                            # Since we calculated UTC, set it to UTC
                            from datetime import timezone
                            start_dt = start_dt.replace(tzinfo=timezone.utc)
                            end_dt = end_dt.replace(tzinfo=timezone.utc)

                            processed["optimal_bedtime_start"] = start_dt
                            processed["optimal_bedtime_end"] = end_dt
                        except Exception as e:
                            _LOGGER.warning("Error calculating sleep time: %s", e)

    _LAST_WORKOUT_KEYS = (
        "last_workout_type",
        "last_workout_distance",
        "last_workout_calories",
        "last_workout_intensity",
        "last_workout_duration",
        "last_workout_source",
        "_last_workout_raw",
    )

    def _process_workout(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process workout summaries for current-day entities."""
        processed["_day_workout"] = dt_util.now().date()
        if workout_data := data.get("workout", {}).get("data"):
            if workout_data and len(workout_data) > 0:
                today = dt_util.now().date()
                today_workouts = [
                    workout
                    for workout in workout_data
                    if self._parse_api_day(workout.get("day")) == today
                ]
                processed["workouts_today"] = len(today_workouts)
                processed["_workouts_today_list"] = today_workouts

                latest_workout = workout_data[-1]
                processed["last_workout_type"] = latest_workout.get("activity")
                if (distance := latest_workout.get("distance")) is not None:
                    processed["last_workout_distance"] = distance
                if (calories := latest_workout.get("calories")) is not None:
                    processed["last_workout_calories"] = calories
                processed["last_workout_intensity"] = latest_workout.get("intensity")
                processed["last_workout_source"] = latest_workout.get("source")

                start_dt = self._parse_iso_datetime(latest_workout.get("start_datetime"))
                end_dt = self._parse_iso_datetime(latest_workout.get("end_datetime"))
                if start_dt and end_dt:
                    processed["last_workout_duration"] = (end_dt - start_dt).total_seconds() / 60

                processed["_last_workout_raw"] = latest_workout
                return

        # No workout data in current API window — carry forward previous values
        processed["workouts_today"] = 0
        processed["_workouts_today_list"] = []
        if self.data:
            for key in self._LAST_WORKOUT_KEYS:
                if key in self.data:
                    processed[key] = self.data[key]

    def _process_session(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process current-day mindfulness session summaries."""
        if session_data := data.get("session", {}).get("data"):
            if session_data and len(session_data) > 0:
                today = dt_util.now().date()
                mindfulness_types = {"meditation", "breathing", "rest"}
                today_sessions = [
                    session
                    for session in session_data
                    if self._parse_api_day(session.get("day")) == today
                    and session.get("type") in mindfulness_types
                ]

                processed["_day_session"] = today
                processed["mindfulness_sessions_today"] = len(today_sessions)

                total_duration_seconds = 0.0
                for session in today_sessions:
                    start_dt = self._parse_iso_datetime(session.get("start_datetime"))
                    end_dt = self._parse_iso_datetime(session.get("end_datetime"))
                    if start_dt and end_dt:
                        total_duration_seconds += (end_dt - start_dt).total_seconds()

                processed["meditation_duration_today"] = total_duration_seconds / 60

    def _process_tag(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process current-day tags."""
        if tag_data := data.get("tag", {}).get("data"):
            if tag_data and len(tag_data) > 0:
                today = dt_util.now().date()
                today_tags: list[str] = []

                for tag_entry in tag_data:
                    if self._parse_api_day(tag_entry.get("day")) != today:
                        continue
                    tags = tag_entry.get("tags")
                    if isinstance(tags, list):
                        today_tags.extend(str(tag) for tag in tags if tag)

                unique_tags = list(dict.fromkeys(today_tags))
                processed["_day_tag"] = today
                processed["tags_today"] = ", ".join(unique_tags) if unique_tags else ""
                processed["tag_count_today"] = len(unique_tags)
                processed["_tags_today_list"] = unique_tags

    def _process_enhanced_tag(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process enhanced tag metadata for current-day attributes."""
        if enhanced_tag_data := data.get("enhanced_tag", {}).get("data"):
            if enhanced_tag_data and len(enhanced_tag_data) > 0:
                today = dt_util.now().date()
                today_enhanced_tags: list[dict[str, Any]] = []

                for tag_entry in enhanced_tag_data:
                    if self._parse_api_day(tag_entry.get("day")) != today:
                        continue

                    today_enhanced_tags.append(
                        {
                            "tag_type_code": tag_entry.get("tag_type_code"),
                            "start_time": tag_entry.get("start_time"),
                            "end_time": tag_entry.get("end_time"),
                            "comment": tag_entry.get("comment"),
                        }
                    )

                if today_enhanced_tags:
                    processed["_enhanced_tags_today"] = today_enhanced_tags

    def _process_rest_mode(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process current rest mode state."""
        processed["rest_mode_active"] = False

        if rest_mode_data := data.get("rest_mode", {}).get("data"):
            if rest_mode_data and len(rest_mode_data) > 0:
                now = dt_util.now()

                for period in rest_mode_data:
                    start_dt = self._parse_iso_datetime(period.get("start_time"))
                    end_dt = self._parse_iso_datetime(period.get("end_time"))
                    if not start_dt or not end_dt:
                        continue

                    if start_dt <= now <= end_dt:
                        processed["rest_mode_active"] = True
                        processed["rest_mode_start"] = start_dt
                        processed["rest_mode_end"] = end_dt
                        processed["_active_rest_mode_raw"] = period
                        break

    def _process_ring_battery_level(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process ring battery level and charging state."""
        if battery_data := data.get("ring_battery_level", {}).get("data"):
            if battery_data and len(battery_data) > 0:
                latest = max(
                    battery_data,
                    key=lambda sample: self._parse_iso_datetime(sample.get("timestamp"))
                    or datetime.min.replace(tzinfo=UTC),
                )
                processed["ring_battery_level"] = latest.get("level")
                # Battery samples are uploaded with every app sync, so the newest one
                # shows how current the data in Oura's cloud is.
                processed["ring_last_sync"] = self._parse_iso_datetime(latest.get("timestamp"))
                charging = latest.get("charging")
                processed["ring_battery_charging"] = bool(charging) if charging is not None else None

    def _process_ring_configuration(self, data: dict[str, Any], processed: dict[str, Any]) -> None:
        """Process ring configuration for device info enrichment."""
        if ring_config_data := data.get("ring_configuration", {}).get("data"):
            if ring_config_data and len(ring_config_data) > 0:
                # Oura retains configurations for previously set up rings, so choose
                # the newest setup instead of relying on response order.
                config = max(
                    ring_config_data,
                    key=lambda item: self._parse_iso_datetime(item.get("set_up_at"))
                    or datetime.min.replace(tzinfo=UTC),
                )
                processed["ring_hardware_type"] = config.get("hardware_type")
                processed["ring_firmware_version"] = config.get("firmware_version")
                processed["ring_color"] = config.get("color")
                processed["ring_design"] = config.get("design")
                processed["ring_size"] = config.get("size")
