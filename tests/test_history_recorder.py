"""Hourly history written to a real recorder and read back."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    statistics_during_period,
)
from homeassistant.components.recorder.tasks import SynchronizeTask
from homeassistant.core import HomeAssistant
from homeassistant.helpers import recorder as recorder_helper
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.oura.history import OuraHourlyHistory, build_history

UTC = timezone.utc
ENTRY = MagicMock(entry_id="01JZ8Q2K4V6X9C3B5N7M1P0R2T")
PREFIX = "oura:01jz8q2k4v6x9c3b5n7m1p0r2t_"


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


@pytest.fixture
async def hass(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    await hass.config.async_set_time_zone("UTC")
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    loader.async_setup(hass)
    assert await bootstrap.async_load_base_functionality(hass)
    recorder_helper.async_initialize_recorder(hass)
    assert await async_setup_component(
        hass, "recorder", {"recorder": {"db_url": f"sqlite:///{tmp_path}/test.db", "commit_interval": 0}}
    )
    await hass.async_start()
    await hass.async_block_till_done()
    yield hass
    await hass.async_stop(force=True)


@pytest.fixture
def sent():
    """Rows passed to the recorder per statistic id, one list per call."""
    calls: dict[str, list[list]] = {}

    def spy(hass, metadata, rows):
        calls.setdefault(metadata["statistic_id"].removeprefix(PREFIX), []).append(list(rows))
        async_add_external_statistics(hass, metadata, rows)

    with patch("custom_components.oura.history.async_add_external_statistics", side_effect=spy):
        yield calls


async def _write(hass, writer: OuraHourlyHistory, data: dict, now: str) -> None:
    """Write and wait for the commit; async_block_till_done returns while the last task still commits."""
    await writer.async_write(build_history(data, _at(now)))
    written = hass.loop.create_future()
    get_instance(hass).queue_task(SynchronizeTask(written))
    await written


async def _rows(hass, series: str, types: set[str]) -> dict[datetime, dict]:
    sid = PREFIX + series
    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, _at("2026-12-01T00:00:00+00:00"), None, {sid}, "hour", None, types
    )
    return {dt_util.utc_from_timestamp(row["start"]): row for row in stats.get(sid, [])}


@pytest.mark.anyio
async def test_heart_rate_hours_become_mean_min_max_statistics(hass):
    data = {"heartrate": {"coverage_start": _at("2026-12-16T00:00:00+00:00"), "data": [
        {"timestamp": "2026-12-16T06:01:00.000Z", "bpm": 60},
        {"timestamp": "2026-12-16T06:31:00.000Z", "bpm": 71},
        {"timestamp": "2026-12-16T07:10:00.000Z", "bpm": 80},
    ]}}

    await _write(hass, OuraHourlyHistory(hass, ENTRY), data, "2026-12-16T09:00:00+00:00")

    rows = await _rows(hass, "heart_rate", {"mean", "min", "max"})
    assert {start: (r["mean"], r["min"], r["max"]) for start, r in rows.items()} == {
        _at("2026-12-16T06:00:00+00:00"): (pytest.approx(65.5), 60, 71),
        _at("2026-12-16T07:00:00+00:00"): (80, 80, 80),
    }


def _sleep(phases: str, coverage: str) -> dict:
    return {"sleep_detail": {"coverage_start": _at(coverage), "data": [
        {"id": "s1", "type": "long_sleep", "day": "2026-12-17",
         "bedtime_start": "2026-12-16T23:00:00+00:00",
         "bedtime_end": "2026-12-17T03:00:00+00:00",
         "sleep_phase_5_min": phases},
    ]}}


# Deep sleep per hour from 23:00: 60, 30, 30, 0. The correction drops the 01:00 hour to 0.
NIGHT = "1" * 12 + "1" * 6 + "2" * 6 + "1" * 6 + "2" * 6 + "2" * 12
CORRECTED = "1" * 12 + "1" * 6 + "2" * 6 + "2" * 12 + "2" * 12
CORRECTED_TAIL = {
    _at("2026-12-16T22:00:00+00:00"): (0, 0),
    _at("2026-12-16T23:00:00+00:00"): (60, 60),
    _at("2026-12-17T00:00:00+00:00"): (30, 90),
    _at("2026-12-17T01:00:00+00:00"): (0, 90),
    _at("2026-12-17T02:00:00+00:00"): (0, 90),
    _at("2026-12-17T03:00:00+00:00"): (0, 90),
    _at("2026-12-17T04:00:00+00:00"): (0, 90),
}


async def _deep_sleep_tail(hass) -> dict:
    rows = await _rows(hass, "deep_sleep", {"state", "sum"})
    return {start: (r["state"], r["sum"]) for start, r in rows.items() if start >= _at("2026-12-16T22:00:00+00:00")}


@pytest.mark.anyio
async def test_a_corrected_hour_resends_it_and_the_later_hours_with_one_sum_chain(hass, sent):
    writer = OuraHourlyHistory(hass, ENTRY)
    await _write(hass, writer, _sleep(NIGHT, "2026-12-16T00:00:00+00:00"), "2026-12-17T04:00:00+00:00")
    assert len(sent["deep_sleep"][0]) == 28

    await _write(hass, writer, _sleep(CORRECTED, "2026-12-17T00:00:00+00:00"), "2026-12-17T05:00:00+00:00")

    assert [row["start"] for row in sent["deep_sleep"][1]] == [
        _at(f"2026-12-17T0{hour}:00:00+00:00") for hour in range(1, 5)
    ]
    assert await _deep_sleep_tail(hass) == CORRECTED_TAIL
    assert len(await _rows(hass, "deep_sleep", {"sum"})) == 29


@pytest.mark.anyio
async def test_unchanged_hours_are_not_sent_again(hass, sent):
    writer = OuraHourlyHistory(hass, ENTRY)
    data = {
        **_sleep(NIGHT, "2026-12-16T00:00:00+00:00"),
        "heartrate": {"coverage_start": _at("2026-12-16T00:00:00+00:00"),
                      "data": [{"timestamp": "2026-12-16T06:01:00.000Z", "bpm": 60}]},
    }
    await _write(hass, writer, data, "2026-12-17T04:00:00+00:00")
    first = {series: len(calls) for series, calls in sent.items()}

    await _write(hass, writer, data, "2026-12-17T04:00:00+00:00")

    assert {series: len(calls) for series, calls in sent.items()} == first


@pytest.mark.anyio
async def test_a_restarted_writer_continues_the_sum_chain_from_the_database(hass):
    await _write(
        hass, OuraHourlyHistory(hass, ENTRY), _sleep(NIGHT, "2026-12-16T00:00:00+00:00"),
        "2026-12-17T04:00:00+00:00",
    )

    await _write(
        hass, OuraHourlyHistory(hass, ENTRY), _sleep(CORRECTED, "2026-12-17T00:00:00+00:00"),
        "2026-12-17T05:00:00+00:00",
    )

    assert await _deep_sleep_tail(hass) == CORRECTED_TAIL
