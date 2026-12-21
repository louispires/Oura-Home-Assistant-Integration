"""Oura intraday history as hourly external statistics."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
    async_add_external_statistics,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTime
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.util import slugify

from .const import DOMAIN
from .statistics import _VALID_SLEEP_TYPES, _get_baseline_sum, _get_unit_class

_LOGGER = logging.getLogger(__name__)

HOUR = timedelta(hours=1)
SLOT = timedelta(minutes=5)
CHARGER_GAP = timedelta(minutes=2)
MIN_RING_OFF_SLOTS = 2

MEAN_SERIES: dict[str, tuple[str, str | None]] = {
    "heart_rate": ("Oura Heart Rate", "bpm"),
    "sleep_hrv": ("Oura Sleep HRV", "ms"),
    "met": ("Oura MET", "MET"),
    "ring_battery": ("Oura Ring Battery", PERCENTAGE),
}
SUM_SERIES: dict[str, str] = {
    "deep_sleep": "Oura Deep Sleep",
    "light_sleep": "Oura Light Sleep",
    "rem_sleep": "Oura REM Sleep",
    "awake": "Oura Awake",
    "charging": "Oura Charging",
    "non_wear": "Oura Non-Wear",
}
SLEEP_PHASES = {"1": "deep_sleep", "2": "light_sleep", "3": "rem_sleep", "4": "awake"}


@dataclass(frozen=True)
class HourlyMean:
    series: str
    hours: dict[datetime, tuple[float, float, float]]


@dataclass(frozen=True)
class HourlySum:
    series: str
    hours: dict[datetime, float]


@dataclass(frozen=True)
class OuraHistory:
    means: list[HourlyMean]
    sums: list[HourlySum]


def _statistic_id(entry: ConfigEntry, series: str) -> str:
    """Return the external statistic id of a series for the entry's Oura account.

    Keyed on the account, so a removed and re-added account continues its series.
    """
    return f"{DOMAIN}:{slugify(entry.unique_id or entry.entry_id)}_{series}"


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _hour(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def _covered_hours(coverage_start: datetime, now: datetime) -> list[datetime]:
    """Whole UTC hours starting at or after coverage start that ended by ``now``."""
    hour = _hour(coverage_start)
    if hour < coverage_start:
        hour += HOUR
    hours = []
    while hour + HOUR <= now:
        hours.append(hour)
        hour += HOUR
    return hours


def _records(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Records of a day-filtered payload, including the lead day fetched before its coverage."""
    return [*(payload.get("lead") or []), *(payload.get("data") or [])]


def _series_points(
    records: Iterable[dict[str, Any]], key: str
) -> Iterable[tuple[datetime, Any]]:
    """Yield (time, item) for Oura time series ``{timestamp, interval, items}``."""
    for record in records:
        series = record.get(key) or {}
        start = _parse(series.get("timestamp"))
        interval = series.get("interval")
        if start is None or not interval:
            continue
        for index, item in enumerate(series.get("items") or []):
            yield start + timedelta(seconds=interval * index), item


def _mean(
    series: str,
    coverage_start: datetime,
    now: datetime,
    points: Iterable[tuple[datetime, Any]],
) -> HourlyMean:
    covered = set(_covered_hours(coverage_start, now))
    buckets: dict[datetime, list[float]] = {}
    for moment, value in points:
        if value is None or moment < coverage_start:
            continue
        if (hour := _hour(moment)) in covered:
            buckets.setdefault(hour, []).append(float(value))
    return HourlyMean(
        series=series,
        hours={
            hour: (sum(values) / len(values), min(values), max(values))
            for hour, values in sorted(buckets.items())
        },
    )


def _overlap_minutes(
    coverage_start: datetime, now: datetime, periods: Iterable[tuple[datetime, datetime]]
) -> dict[datetime, float]:
    hours = {hour: 0.0 for hour in _covered_hours(coverage_start, now)}
    for start, end in periods:
        hour = _hour(start)
        while hour < end:
            if hour in hours:
                overlap = min(end, hour + HOUR) - max(start, hour)
                hours[hour] += overlap.total_seconds() / 60
            hour += HOUR
    return hours


def _sleep(data: dict[str, Any], now: datetime, history: OuraHistory) -> None:
    coverage = data.get("coverage_start")
    if coverage is None:
        return
    records = [r for r in _records(data) if r.get("type") in _VALID_SLEEP_TYPES]
    history.means.append(_mean("sleep_hrv", coverage, now, _series_points(records, "hrv")))

    stages = {series: dict.fromkeys(_covered_hours(coverage, now), 0.0) for series in SLEEP_PHASES.values()}
    for record in records:
        start = _parse(record.get("bedtime_start"))
        if start is None:
            continue
        for index, phase in enumerate(record.get("sleep_phase_5_min") or ""):
            moment = start + SLOT * index
            series = SLEEP_PHASES.get(phase)
            if series and moment >= coverage and (hour := _hour(moment)) in stages[series]:
                stages[series][hour] += 5
    for series, hours in stages.items():
        history.sums.append(HourlySum(series, hours))


def _runs(
    samples: list[dict[str, Any]], times: list[datetime], on: Callable[[dict[str, Any]], bool]
) -> list[tuple[int, int]]:
    """Runs of ``on`` samples joined across off stretches shorter than CHARGER_GAP.

    Returns (first on index, last on index).
    """
    runs: list[tuple[int, int]] = []
    first = last = off = None
    for index, sample in enumerate(samples):
        if on(sample):
            if first is not None and off is not None and times[index] - times[off] >= CHARGER_GAP:
                runs.append((first, last))
                first = None
            if first is None:
                first = index
            last, off = index, None
        elif first is not None and off is None:
            off = index
    if first is not None:
        runs.append((first, last))
    return runs


def _battery(data: dict[str, Any], now: datetime, history: OuraHistory) -> None:
    coverage = data.get("coverage_start")
    if coverage is None:
        return
    pairs = sorted(
        ((moment, sample) for sample in data.get("data") or [] if (moment := _parse(sample.get("timestamp")))),
        key=lambda pair: pair[0],
    )
    times = [moment for moment, _ in pairs]
    samples = [sample for _, sample in pairs]
    history.means.append(_mean(
        "ring_battery", coverage, now, ((moment, s.get("level")) for moment, s in pairs)
    ))
    # Charging minutes are a zero-filled sum chain: written across a window that
    # failed to fetch, they would overwrite real minutes with zeros.
    charge_coverage = max(coverage, data.get("failed_until") or coverage)

    periods = []
    # A charge runs from its first charging sample to the sample after the ring
    # left the charger; a run never in the charger is a flicker of the flag.
    for start, last in _runs(samples, times, lambda s: bool(s.get("charging") or s.get("in_charger"))):
        in_charger = [index for index in range(start, last + 1) if samples[index].get("in_charger")]
        if not in_charger:
            continue
        end = min(in_charger[-1] + 1, len(samples) - 1)
        periods.append((times[start], times[end]))
    history.sums.append(HourlySum("charging", _overlap_minutes(charge_coverage, now, periods)))


def _activity(data: dict[str, Any], now: datetime, history: OuraHistory) -> None:
    coverage = data.get("coverage_start")
    if coverage is None:
        return
    slot_values: dict[datetime, str] = {}
    met_points: dict[datetime, Any] = {}
    # Day records overlap when the time zone changes between days; keyed by time,
    # the later day's record wins and no minute counts twice.
    for record in sorted(_records(data), key=lambda record: record.get("day") or ""):
        start = _parse(record.get("timestamp"))
        classes = record.get("class_5_min") or ""
        if start is None:
            continue
        synced_until = start + SLOT * len(classes)
        slot_values.update((start + SLOT * index, value) for index, value in enumerate(classes))
        met_points.update(
            (moment, value)
            for moment, value in _series_points([record], "met")
            if moment < synced_until
        )
    history.means.append(_mean("met", coverage, now, met_points.items()))

    slots = sorted(slot_values.items())
    periods = []
    run_start = previous = None
    run_length = 0
    for moment, value in [*slots, (None, None)]:
        contiguous = previous is not None and moment == previous + SLOT
        if run_start is not None and (value != "0" or not contiguous):
            if run_length >= MIN_RING_OFF_SLOTS:
                periods.append((run_start, previous + SLOT))
            run_start, run_length = None, 0
        if value == "0":
            if run_start is None:
                run_start = moment
            run_length += 1
        previous = moment
    history.sums.append(HourlySum("non_wear", _overlap_minutes(coverage, now, periods)))


def build_history(data: dict[str, Any], now: datetime) -> OuraHistory:
    """Derive hourly series from fetched Oura payloads.

    Each endpoint payload carries the ``coverage_start`` its query guarantees;
    only hours from there up to the last hour that ended are emitted.
    """
    history = OuraHistory(means=[], sums=[])
    heart_rate = data.get("heartrate") or {}
    if (coverage := heart_rate.get("coverage_start")) is not None:
        history.means.append(_mean(
            "heart_rate", coverage, now,
            ((moment, s.get("bpm")) for s in heart_rate.get("data") or [] if (moment := _parse(s.get("timestamp")))),
        ))
    _sleep(data.get("sleep_detail") or {}, now, history)
    _activity(data.get("activity") or {}, now, history)
    _battery(data.get("ring_battery_level") or {}, now, history)
    return replace(history, means=[mean for mean in history.means if mean.hours])


class OuraHourlyHistory:
    """Hourly external statistics of one entry; sends only hours that changed since the last write."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        # Rows as last sent per series, limited to the hours the last write covered.
        self._written: dict[str, dict[datetime, tuple[float, ...]]] = {}

    def clear(self) -> None:
        """Forget the rows sent: the next write sends every hour, with sums based on the database."""
        self._written.clear()

    async def async_write(self, history: OuraHistory) -> None:
        """Send the hours of ``history`` that differ from the last write to the recorder."""
        for mean in history.means:
            self._write_mean(mean)
        for series in history.sums:
            await self._async_write_sum(series)

    def _write_mean(self, mean: HourlyMean) -> None:
        name, unit = MEAN_SERIES[mean.series]
        written = self._written.get(mean.series, {})
        changed = {hour: row for hour, row in mean.hours.items() if written.get(hour) != row}
        _LOGGER.debug("Hourly statistic %s: sending %d hours", mean.series, len(changed))
        if changed:
            async_add_external_statistics(
                self._hass,
                StatisticMetaData(
                    has_mean=True,
                    has_sum=False,
                    mean_type=StatisticMeanType.ARITHMETIC,
                    name=f"{name} ({self._entry.title})",
                    source=DOMAIN,
                    statistic_id=_statistic_id(self._entry, mean.series),
                    unit_class=_get_unit_class(unit),
                    unit_of_measurement=unit,
                ),
                [
                    StatisticData(start=hour, mean=avg, min=low, max=high)
                    for hour, (avg, low, high) in changed.items()
                ],
            )
        self._written[mean.series] = dict(mean.hours)

    async def _async_write_sum(self, series: HourlySum) -> None:
        written = self._written.get(series.series, {})
        hours = sorted(series.hours.items())
        first_changed = next(
            (index for index, (hour, minutes) in enumerate(hours)
             if (row := written.get(hour)) is None or row[0] != minutes),
            len(hours),
        )
        changed = hours[first_changed:]
        _LOGGER.debug("Hourly statistic %s: sending %d hours", series.series, len(changed))
        rows: dict[datetime, tuple[float, float]] = {
            hour: written[hour] for hour, _ in hours[:first_changed]
        }
        if changed:
            sid = _statistic_id(self._entry, series.series)
            start = changed[0][0]
            if (before := written.get(start - HOUR)) is not None:
                running = before[1]
            else:
                running = await self._async_stored_sum(sid, start)
            statistics = []
            for hour, minutes in changed:
                running += minutes
                rows[hour] = (minutes, running)
                statistics.append(StatisticData(start=hour, state=minutes, sum=running))
            async_add_external_statistics(
                self._hass,
                StatisticMetaData(
                    has_mean=False,
                    has_sum=True,
                    mean_type=StatisticMeanType.NONE,
                    name=f"{SUM_SERIES[series.series]} ({self._entry.title})",
                    source=DOMAIN,
                    statistic_id=sid,
                    unit_class=_get_unit_class(UnitOfTime.MINUTES),
                    unit_of_measurement=UnitOfTime.MINUTES,
                ),
                statistics,
            )
        self._written[series.series] = rows

    async def _async_stored_sum(self, sid: str, before: datetime) -> float:
        """Cumulative sum stored right before ``before``; zero-filled hours keep it within a day."""
        # The recorder does not process its queue before startup has finished, so
        # waiting for earlier writes then would block startup.
        if self._hass.state is CoreState.running:
            await get_instance(self._hass).async_block_till_done()
        rows = (await get_instance(self._hass).async_add_executor_job(
            statistics_during_period,
            self._hass, before - timedelta(days=1), before, {sid}, "hour", None, {"sum"},
        )).get(sid)
        if rows and rows[-1].get("sum") is not None:
            return float(rows[-1]["sum"])
        return await _get_baseline_sum(self._hass, sid, before)
