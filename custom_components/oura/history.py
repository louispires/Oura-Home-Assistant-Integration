"""Oura intraday history: hourly external statistics and calendar events."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from itertools import groupby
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
from homeassistant.core import CALLBACK_TYPE, CoreState, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify

from .const import DOMAIN
from .statistics import _VALID_SLEEP_TYPES, _get_baseline_sum, _get_unit_class

_LOGGER = logging.getLogger(__name__)

HOUR = timedelta(hours=1)
SLOT = timedelta(minutes=5)
CHARGER_GAP = timedelta(minutes=2)
MIN_RING_OFF_SLOTS = 2
STORAGE_VERSION = 1
EVENT_RETENTION = timedelta(days=365)
# A rest mode still running after this long is dropped, which caps its daily refresh.
ONGOING_MAX_AGE = timedelta(days=30)
SAVE_DELAY_SECONDS = 60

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
SLEEP_SUMMARIES = {"long_sleep": "Sleep", "sleep": "Sleep", "late_nap": "Nap"}


@dataclass(frozen=True)
class HourlyMean:
    series: str
    hours: dict[datetime, tuple[float, float, float]]


@dataclass(frozen=True)
class HourlySum:
    series: str
    # None: the fetch does not know this hour; the writer keeps what is stored.
    hours: dict[datetime, float | None]
    # Hours whose minutes are a minimum; the writer keeps a higher stored value.
    at_least: frozenset[datetime] = frozenset()


@dataclass(frozen=True)
class OuraEvent:
    uid: str
    kind: str
    start: datetime
    end: datetime
    summary: str
    description: str
    # Still running when Oura last reported it: kept for the refresh, shown once it ends.
    ongoing: bool = False


@dataclass(frozen=True)
class OuraHistory:
    means: list[HourlyMean]
    sums: list[HourlySum]
    events: list[OuraEvent]
    event_coverage: dict[str, datetime]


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


def _touches(hour: datetime, periods: Iterable[tuple[datetime, datetime]]) -> bool:
    return any(start < hour + HOUR and hour < end for start, end in periods)


def _duration(seconds: Any) -> str:
    minutes = round((seconds or 0) / 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def _title(code: str) -> str:
    return code.replace("_", " ").strip().capitalize()


def _describe_sleep(record: dict[str, Any]) -> str:
    lines = [
        f"Total sleep {_duration(record.get('total_sleep_duration'))}",
        f"Deep {_duration(record.get('deep_sleep_duration'))}",
        f"REM {_duration(record.get('rem_sleep_duration'))}",
        f"Light {_duration(record.get('light_sleep_duration'))}",
        f"Awake {_duration(record.get('awake_time'))}",
    ]
    if (efficiency := record.get("efficiency")) is not None:
        lines.append(f"Efficiency {efficiency} %")
    if (heart_rate := record.get("average_heart_rate")) is not None:
        lines.append(f"Average heart rate {heart_rate:g} bpm")
    if (hrv := record.get("average_hrv")) is not None:
        lines.append(f"Average HRV {hrv:g} ms")
    if (readiness := (record.get("readiness") or {}).get("score")) is not None:
        lines.append(f"Readiness {readiness}")
    return "\n".join(lines)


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
        if (end := _parse(record.get("bedtime_end"))) is None:
            continue
        history.events.append(OuraEvent(
            uid=str(record.get("id") or f"sleep:{start.astimezone(UTC).isoformat()}"),
            kind="sleep",
            start=start,
            end=end,
            summary=SLEEP_SUMMARIES.get(record.get("type"), "Sleep"),
            description=_describe_sleep(record),
        ))
    history.event_coverage["sleep"] = coverage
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
    history.means.append(_mean(
        "ring_battery", coverage, now, ((moment, s.get("level")) for moment, s in pairs)
    ))
    failed = data.get("failed_windows") or []
    # Stored charges inside a failed window must survive the merge.
    charge_coverage = max([coverage, *(end for _, end in failed)])
    periods = []
    # Between a failed window and the charge at its edge, the ring may have been charging.
    maybe_charging: list[tuple[datetime, datetime]] = []
    # Samples on both sides of a failed window say nothing about the time between them.
    for ended, stretch in groupby(pairs, key=lambda pair: sum(end <= pair[0] for _, end in failed)):
        stretch = list(stretch)
        times = [moment for moment, _ in stretch]
        samples = [sample for _, sample in stretch]
        # A charge runs from its first charging sample to the sample after the ring
        # left the charger; a run never in the charger is a flicker of the flag.
        for start, last in _runs(samples, times, lambda s: bool(s.get("charging") or s.get("in_charger"))):
            in_charger = [index for index in range(start, last + 1) if samples[index].get("in_charger")]
            if not in_charger:
                continue
            end = min(in_charger[-1] + 1, len(samples) - 1)
            periods.append((times[start], times[end]))
            # A charge at the edge of a failed window may have started or ended inside it.
            runs_out_of_gap = ended > 0 and start == 0
            runs_into_gap = ended < len(failed) and last == len(samples) - 1
            if runs_into_gap:
                maybe_charging.append((times[end], failed[ended][0]))
            if runs_out_of_gap:
                maybe_charging.append((failed[ended - 1][1], times[start]))
                # It gives no event, so the merge must also keep a stored one that starts here.
                charge_coverage = max(charge_coverage, times[end])
            # The start of a charge already running at coverage start is not known either.
            if runs_out_of_gap or runs_into_gap or times[start] < coverage:
                continue
            history.events.append(OuraEvent(
                uid=f"charging:{times[start].astimezone(UTC).isoformat()}",
                kind="charging",
                start=times[start],
                end=times[end],
                summary="Charging",
                description=f"Battery {samples[start].get('level')} % to {samples[end].get('level')} %",
            ))
    history.event_coverage["charging"] = charge_coverage
    hours: dict[datetime, float | None] = dict(_overlap_minutes(coverage, now, periods))
    for hour in hours:
        if _touches(hour, failed):
            hours[hour] = None
    at_least = frozenset(hour for hour in hours if _touches(hour, maybe_charging))
    history.sums.append(HourlySum("charging", hours, at_least))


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
    first_slot = slots[0][0] if slots else None
    for moment, value in [*slots, (None, None)]:
        contiguous = previous is not None and moment == previous + SLOT
        if run_start is not None and (value != "0" or not contiguous):
            if run_length >= MIN_RING_OFF_SLOTS:
                end = previous + SLOT
                periods.append((run_start, end))
                if run_start != first_slot and run_start >= coverage:
                    history.events.append(OuraEvent(
                        uid=f"ring_off:{run_start.astimezone(UTC).isoformat()}",
                        kind="ring_off",
                        start=run_start,
                        end=end,
                        summary="Ring off",
                        description=f"Not worn for {_duration((end - run_start).total_seconds())}",
                    ))
            run_start, run_length = None, 0
        if value == "0":
            if run_start is None:
                run_start = moment
            run_length += 1
        previous = moment
    history.event_coverage["ring_off"] = coverage
    history.sums.append(HourlySum("non_wear", _overlap_minutes(coverage, now, periods)))


@dataclass(frozen=True)
class _RecordKind:
    kind: str
    payload: str
    start_key: str
    end_key: str
    describe: Callable[[dict[str, Any]], tuple[str, str]]
    # Length of a record without an end; without it such a record is ongoing.
    instant: timedelta | None = None

    def event(self, record: dict[str, Any]) -> OuraEvent | None:
        if (start := _parse(record.get(self.start_key))) is None:
            return None
        end = _parse(record.get(self.end_key))
        if end is None and self.instant:
            end = start + self.instant
        summary, description = self.describe(record)
        return OuraEvent(
            uid=str(record.get("id") or f"{self.kind}:{start.astimezone(UTC).isoformat()}"),
            kind=self.kind,
            start=start,
            end=start if end is None else max(end, start),
            summary=summary,
            description=description,
            ongoing=end is None,
        )


def _describe_workout(record: dict[str, Any]) -> tuple[str, str]:
    parts = []
    if record.get("label"):
        parts.append(str(record["label"]))
    if (intensity := record.get("intensity")) is not None:
        parts.append(f"Intensity {intensity}")
    if (calories := record.get("calories")) is not None:
        parts.append(f"{round(calories)} kcal")
    if (distance := record.get("distance")) is not None:
        parts.append(f"{round(distance)} m")
    return _title(record.get("activity") or "workout"), "\n".join(parts)


def _describe_session(record: dict[str, Any]) -> tuple[str, str]:
    mood = record.get("mood")
    return _title(record.get("type") or "session"), f"Mood {mood}" if mood else ""


def _describe_tag(record: dict[str, Any]) -> tuple[str, str]:
    code = (record.get("tag_type_code") or "tag").removeprefix("tag_generic_").removeprefix("tag_")
    return record.get("custom_name") or _title(code), record.get("comment") or ""


WORKOUT = _RecordKind("workout", "workout", "start_datetime", "end_datetime", _describe_workout)
SESSION = _RecordKind("session", "session", "start_datetime", "end_datetime", _describe_session)
REST_MODE = _RecordKind("rest_mode", "rest_mode", "start_time", "end_time", lambda _record: ("Rest mode", ""))
TAG = _RecordKind(
    "tag", "enhanced_tag", "start_time", "end_time", _describe_tag, instant=timedelta(minutes=1)
)


def _documents(data: dict[str, Any], history: OuraHistory, kind: _RecordKind) -> None:
    """Events of every document Oura returned, the lead day included: documents are complete."""
    payload = data.get(kind.payload) or {}
    if (coverage := payload.get("coverage_start")) is None:
        return
    history.event_coverage[kind.kind] = coverage
    history.events.extend(event for record in _records(payload) if (event := kind.event(record)))


def build_history(data: dict[str, Any], now: datetime) -> OuraHistory:
    """Derive hourly series and events from fetched Oura payloads.

    Each endpoint payload carries the ``coverage_start`` its query guarantees;
    only hours from there up to the last hour that ended are emitted.
    """
    history = OuraHistory(means=[], sums=[], events=[], event_coverage={})
    heart_rate = data.get("heartrate") or {}
    if (coverage := heart_rate.get("coverage_start")) is not None:
        history.means.append(_mean(
            "heart_rate", coverage, now,
            ((moment, s.get("bpm")) for s in heart_rate.get("data") or [] if (moment := _parse(s.get("timestamp")))),
        ))
    _sleep(data.get("sleep_detail") or {}, now, history)
    _activity(data.get("activity") or {}, now, history)
    _battery(data.get("ring_battery_level") or {}, now, history)
    for kind in (WORKOUT, SESSION, REST_MODE, TAG):
        _documents(data, history, kind)
    return replace(history, means=[mean for mean in history.means if mean.hours])


def _storage_key(entry_id: str) -> str:
    return f"{DOMAIN}.events.{entry_id}"


async def async_remove_store(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the event store of a removed entry."""
    await Store(hass, STORAGE_VERSION, _storage_key(entry_id)).async_remove()


def _expired(event: OuraEvent, now: datetime) -> bool:
    if event.ongoing:
        return event.start < now - ONGOING_MAX_AGE
    return event.end < now - EVENT_RETENTION


class OuraEventStore:
    """Calendar events derived from Oura data, kept across restarts for a year."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, _storage_key(entry_id))
        self._events: dict[str, OuraEvent] = {}
        self._listeners: list[CALLBACK_TYPE] = []
        self._save_pending = False
        self._closed = False

    async def async_load(self) -> None:
        """Load the stored events; the store is derived data, so one that can't be read starts empty."""
        try:
            stored = await self._store.async_load() or {}
            events = [
                OuraEvent(**{
                    **event,
                    "start": datetime.fromisoformat(event["start"]),
                    "end": datetime.fromisoformat(event["end"]),
                })
                for event in stored.get("events", {}).values()
            ]
        except Exception as err:
            _LOGGER.warning("Could not read the stored history events, starting empty: %s", err)
            return
        now = dt_util.utcnow()
        self._events = {event.uid: event for event in events if not _expired(event, now)}

    def events(self, start: datetime, end: datetime) -> list[OuraEvent]:
        """Ended events overlapping [start, end), by start time."""
        return sorted(
            (e for e in self._events.values() if not e.ongoing and e.start < end and e.end > start),
            key=lambda e: e.start,
        )

    def current_or_next(self, now: datetime) -> OuraEvent | None:
        upcoming = [e for e in self._events.values() if not e.ongoing and e.end > now]
        return min(upcoming, key=lambda e: e.start, default=None)

    def ongoing(self, kind: str) -> list[OuraEvent]:
        """Running events of ``kind``; load and merge drop those older than ONGOING_MAX_AGE."""
        return [e for e in self._events.values() if e.kind == kind and e.ongoing]

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_merge(
        self,
        events: list[OuraEvent],
        coverage: dict[str, datetime],
        removed: Iterable[str] = (),
    ) -> None:
        """Upsert ``events``, drop ``removed`` and stored events of a covered kind the fresh data no longer has."""
        if self._closed:
            return
        now = dt_util.utcnow()
        fresh = {event.uid: event for event in events if not _expired(event, now)}
        removed = set(removed)
        merged = {
            uid: event
            for uid, event in self._events.items()
            if uid not in removed
            and not _expired(event, now)
            and (uid in fresh or event.kind not in coverage or event.start < coverage[event.kind])
        }
        merged.update(fresh)
        if merged == self._events:
            return
        self._events = merged
        self._save_pending = True
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY_SECONDS)
        for listener in list(self._listeners):
            listener()

    async def async_close(self) -> None:
        """Ignore later merges and write a pending save now, before a reloaded entry reads the file.

        An import still running after unload would otherwise overwrite the
        reloaded entry's file, or re-create the file of a removed entry.
        """
        self._closed = True
        if self._save_pending:
            await self._store.async_save(self._data_to_save())

    def _data_to_save(self) -> dict[str, Any]:
        self._save_pending = False
        return {
            "events": {
                uid: {
                    "uid": event.uid,
                    "kind": event.kind,
                    "start": event.start.isoformat(),
                    "end": event.end.isoformat(),
                    "summary": event.summary,
                    "description": event.description,
                    "ongoing": event.ongoing,
                }
                for uid, event in self._events.items()
            }
        }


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
        hours = await self._async_known_hours(series)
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
        """Cumulative sum stored right before ``before``: within a day, unless a failed window left a gap there."""
        rows = await self._async_stored_rows(sid, before - timedelta(days=1), before, "sum")
        if rows and rows[-1].get("sum") is not None:
            return float(rows[-1]["sum"])
        return await _get_baseline_sum(self._hass, sid, before)

    async def _async_known_hours(self, series: HourlySum) -> list[tuple[datetime, float]]:
        """Hours by time, completed with stored minutes; an unknown hour never stored is left out."""
        unknown = {hour for hour, minutes in series.hours.items() if minutes is None} | series.at_least
        known = {hour: minutes for hour, minutes in series.hours.items() if minutes is not None}
        if unknown:
            rows = await self._async_stored_rows(
                _statistic_id(self._entry, series.series), min(unknown), max(unknown) + HOUR, "state"
            )
            for row in rows:
                hour = dt_util.utc_from_timestamp(row["start"])
                if hour in unknown:
                    known[hour] = max(known.get(hour, 0.0), row["state"])
        return sorted(known.items())

    async def _async_stored_rows(self, sid: str, start: datetime, end: datetime, field: str) -> list[dict[str, Any]]:
        # The recorder does not process its queue before startup has finished, so
        # waiting for earlier writes then would block startup.
        if self._hass.state is CoreState.running:
            await get_instance(self._hass).async_block_till_done()
        return (await get_instance(self._hass).async_add_executor_job(
            statistics_during_period, self._hass, start, end, {sid}, "hour", None, {field},
        )).get(sid) or []
