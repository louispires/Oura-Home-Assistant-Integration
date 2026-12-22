"""History calendar events: the event store, the calendar entity and open rest modes."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import ClientError
import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from custom_components.oura import async_remove_entry, async_unload_entry
from custom_components.oura.calendar import OuraHistoryCalendar
from custom_components.oura.const import DOMAIN
from custom_components.oura.coordinator import OuraDataUpdateCoordinator
from custom_components.oura.history import OuraEvent, OuraEventStore, build_history

ENTRY_ID = "01JZ8Q2K4V6X9C3B5N7M1P0R2T"


@pytest.fixture
async def hass(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    yield hass
    await hass.async_stop(force=True)


def _event(uid: str, start: datetime, hours: float = 1, kind: str = "workout", ongoing: bool = False) -> OuraEvent:
    return OuraEvent(
        uid=uid, kind=kind, start=start, end=start + timedelta(hours=hours),
        summary=uid, description="", ongoing=ongoing,
    )


def _file(hass) -> Path:
    return Path(hass.config.path(".storage", f"oura.events.{ENTRY_ID}"))


def _stored_uids(hass) -> set[str]:
    return set(json.loads(_file(hass).read_text())["data"]["events"])


async def _write_pending_saves(hass) -> None:
    """Home Assistant writes delayed saves at the latest when it stops."""
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()


def _ongoing_uids(store: OuraEventStore) -> set[str]:
    return {event.uid for event in store.ongoing("rest_mode")}


def _stored_rest_mode(uid: str, start: datetime) -> dict:
    return {"uid": uid, "kind": "rest_mode", "start": start.isoformat(), "end": start.isoformat(),
            "summary": "Rest mode", "description": "", "ongoing": True}


@pytest.mark.anyio
async def test_old_events_are_dropped_on_load_and_merge(hass):
    """Ended events go after a year; rest modes still running after 30 days go too."""
    now = dt_util.utcnow()
    old = now - timedelta(days=400)
    await Store(hass, 1, f"oura.events.{ENTRY_ID}").async_save({"events": {
        "old": {"uid": "old", "kind": "workout", "start": old.isoformat(),
                "end": (old + timedelta(hours=1)).isoformat(), "summary": "old", "description": ""},
        "recent": {"uid": "recent", "kind": "workout", "start": (now - timedelta(days=2)).isoformat(),
                   "end": (now - timedelta(days=2, hours=-1)).isoformat(), "summary": "recent", "description": ""},
        "open": _stored_rest_mode("open", now - timedelta(days=29)),
        "stale": _stored_rest_mode("stale", now - timedelta(days=31)),
    }})
    store = OuraEventStore(hass, ENTRY_ID)

    await store.async_load()
    store.async_merge([
        _event("old again", old),
        _event("stale again", now - timedelta(days=31), hours=0, kind="rest_mode", ongoing=True),
    ], {})

    [recent] = store.events(old - timedelta(days=1), now)
    assert (recent.uid, recent.ongoing) == ("recent", False)
    assert _ongoing_uids(store) == {"open"}


@pytest.mark.anyio
@pytest.mark.parametrize(("extra", "dropped"), [({"colour": "red"}, None), ({}, "end")],
                         ids=["unknown field", "missing field"])
async def test_a_store_that_cannot_be_read_starts_empty(hass, caplog, extra, dropped):
    start = dt_util.utcnow() - timedelta(days=2)
    event = {"uid": "w1", "kind": "workout", "start": start.isoformat(),
             "end": (start + timedelta(hours=1)).isoformat(), "summary": "w1", "description": "", **extra}
    event.pop(dropped, None)
    await Store(hass, 1, f"oura.events.{ENTRY_ID}").async_save({"events": {"w1": event}})
    store = OuraEventStore(hass, ENTRY_ID)

    await store.async_load()

    assert store.events(start - timedelta(days=1), dt_util.utcnow()) == []
    assert "Could not read the stored history events" in caplog.text


@pytest.mark.anyio
async def test_a_merge_saves_later_and_closing_writes_it_once(hass):
    store = OuraEventStore(hass, ENTRY_ID)
    writes = 0
    write = Store._async_handle_write_data

    async def counting_write(self, *args):
        nonlocal writes
        writes += 1
        await write(self, *args)

    with patch.object(Store, "_async_handle_write_data", counting_write):
        store.async_merge([_event("w1", dt_util.utcnow() - timedelta(hours=3))], {})
        await asyncio.sleep(0)
        assert not _file(hass).exists()

        await store.async_close()
        await store.async_close()

    assert writes == 1
    assert _stored_uids(hass) == {"w1"}


@pytest.mark.anyio
async def test_unload_does_not_wait_for_a_running_import_and_ignores_its_merge(hass):
    store = OuraEventStore(hass, ENTRY_ID)
    coordinator = _coordinator(hass, store, lambda uid: None)
    entry = MagicMock(entry_id=ENTRY_ID)
    manager = MagicMock(
        data={DOMAIN: {ENTRY_ID: coordinator}},
        config_entries=MagicMock(async_unload_platforms=AsyncMock(return_value=True)),
    )
    await coordinator._history_lock.acquire()

    assert await asyncio.wait_for(async_unload_entry(manager, entry), timeout=1)

    store.async_merge([_event("w1", dt_util.utcnow() - timedelta(hours=3))], {})
    await _write_pending_saves(hass)
    assert store.events(dt_util.utcnow() - timedelta(days=1), dt_util.utcnow()) == []
    assert not _file(hass).exists()


@pytest.mark.anyio
async def test_a_merge_after_the_entry_is_removed_does_not_recreate_its_file(hass):
    store = OuraEventStore(hass, ENTRY_ID)
    store.async_merge([_event("w1", dt_util.utcnow() - timedelta(hours=3))], {})
    await store.async_close()
    assert _file(hass).exists()

    await async_remove_entry(hass, MagicMock(entry_id=ENTRY_ID))
    store.async_merge([_event("w2", dt_util.utcnow() - timedelta(hours=2))], {})
    await _write_pending_saves(hass)

    assert not _file(hass).exists()


@pytest.mark.anyio
async def test_covered_events_missing_from_the_fetch_are_deleted(hass):
    coverage = dt_util.utcnow() - timedelta(days=1)
    store = OuraEventStore(hass, ENTRY_ID)
    store.async_merge([
        _event("before coverage", coverage - timedelta(hours=3)),
        _event("deleted in Oura", coverage + timedelta(hours=3)),
        _event("kept", coverage + timedelta(hours=5)),
    ], {})

    store.async_merge([_event("kept", coverage + timedelta(hours=5))], {"workout": coverage})

    assert [e.uid for e in store.events(coverage - timedelta(days=1), dt_util.utcnow())] == [
        "before coverage", "kept",
    ]


@pytest.mark.anyio
async def test_a_stored_charge_that_starts_right_after_a_failed_window_is_kept(hass):
    day = (dt_util.utcnow() - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)

    def fetch(*samples, **payload):
        return build_history({"ring_battery_level": {"coverage_start": day, **payload, "data": [
            {"timestamp": (day + timedelta(minutes=minute)).isoformat(), "charging": on, "in_charger": on, "level": 50}
            for minute, on in samples
        ]}}, day + timedelta(hours=12))

    store = OuraEventStore(hass, ENTRY_ID)
    complete = fetch((350, False), (380, True), (420, False))
    store.async_merge(complete.events, complete.event_coverage)

    partial = fetch((380, True), (420, False), failed_windows=[(day + timedelta(hours=3), day + timedelta(hours=6))])
    store.async_merge(partial.events, partial.event_coverage)

    assert [(e.start, e.end) for e in store.events(day, day + timedelta(days=1))] == [
        (day + timedelta(minutes=380), day + timedelta(minutes=420)),
    ]


@pytest.mark.anyio
async def test_calendar_shows_a_running_rest_mode_once_it_ends(hass):
    store = OuraEventStore(hass, ENTRY_ID)
    start = dt_util.utcnow() - timedelta(hours=2)
    store.async_merge([_event("r1", start, hours=0, kind="rest_mode", ongoing=True)], {})
    calendar = OuraHistoryCalendar(SimpleNamespace(entry=MagicMock(entry_id=ENTRY_ID), events=store))
    window = (start - timedelta(hours=1), dt_util.utcnow())

    assert calendar.event is None
    assert await calendar.async_get_events(hass, *window) == []

    store.async_merge([_event("r1", start, hours=1, kind="rest_mode")], {})

    [event] = await calendar.async_get_events(hass, *window)
    assert (event.uid, event.start, event.end) == ("r1", start, start + timedelta(hours=1))


def test_calendar_is_disabled_by_default():
    calendar = OuraHistoryCalendar(SimpleNamespace(entry=MagicMock(entry_id=ENTRY_ID), events=None))

    assert calendar.entity_registry_enabled_default is False


def _coordinator(hass, store: OuraEventStore, rest_mode_period) -> OuraDataUpdateCoordinator:
    coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
    coordinator.hass = hass
    coordinator.events = store
    coordinator.history = MagicMock(async_write=AsyncMock())
    coordinator._history_lock = asyncio.Lock()
    coordinator.api_client = MagicMock(async_get_rest_mode_period=AsyncMock(side_effect=rest_mode_period))
    return coordinator


async def _import_without_the_open_rest_mode(coordinator, reconcile: bool = True) -> None:
    """The fetch window starts after the rest mode began, so the list endpoint misses it."""
    await coordinator._async_import_history({
        "rest_mode": {"coverage_start": dt_util.utcnow() - timedelta(days=1), "data": [], "lead": []},
    }, reconcile=reconcile)


async def _store_with_open_rest_mode(hass) -> tuple[OuraEventStore, datetime]:
    store = OuraEventStore(hass, ENTRY_ID)
    start = (dt_util.utcnow() - timedelta(days=5)).replace(microsecond=0)
    store.async_merge([_event("r1", start, hours=0, kind="rest_mode", ongoing=True)], {})
    return store, start


@pytest.mark.anyio
async def test_an_open_rest_mode_outside_the_window_gets_its_end_from_oura(hass):
    store, start = await _store_with_open_rest_mode(hass)
    end = start + timedelta(days=4)
    coordinator = _coordinator(hass, store, lambda uid: {
        "id": uid, "start_day": start.date().isoformat(),
        "start_time": start.isoformat(), "end_time": end.isoformat(),
    })

    await _import_without_the_open_rest_mode(coordinator)

    [event] = store.events(start, dt_util.utcnow())
    assert (event.uid, event.end, event.ongoing) == ("r1", end, False)
    coordinator.api_client.async_get_rest_mode_period.assert_awaited_once_with("r1")


@pytest.mark.anyio
async def test_an_open_rest_mode_oura_no_longer_has_is_removed(hass):
    store, start = await _store_with_open_rest_mode(hass)
    coordinator = _coordinator(hass, store, lambda uid: None)

    await _import_without_the_open_rest_mode(coordinator)

    assert _ongoing_uids(store) == set()


@pytest.mark.anyio
async def test_an_open_rest_mode_stays_when_oura_cannot_be_reached(hass):
    store, start = await _store_with_open_rest_mode(hass)
    coordinator = _coordinator(hass, store, ClientError("offline"))

    await _import_without_the_open_rest_mode(coordinator)

    assert _ongoing_uids(store) == {"r1"}


@pytest.mark.anyio
async def test_only_a_reconcile_refreshes_open_rest_modes(hass):
    store, start = await _store_with_open_rest_mode(hass)
    coordinator = _coordinator(hass, store, lambda uid: None)

    await _import_without_the_open_rest_mode(coordinator, reconcile=False)

    coordinator.api_client.async_get_rest_mode_period.assert_not_awaited()
    assert _ongoing_uids(store) == {"r1"}


@pytest.mark.anyio
async def test_a_rest_mode_open_for_over_30_days_is_not_fetched(hass):
    await Store(hass, 1, f"oura.events.{ENTRY_ID}").async_save({"events": {
        "stale": _stored_rest_mode("stale", dt_util.utcnow() - timedelta(days=31)),
    }})
    store = OuraEventStore(hass, ENTRY_ID)
    await store.async_load()
    coordinator = _coordinator(hass, store, lambda uid: None)

    await _import_without_the_open_rest_mode(coordinator)

    coordinator.api_client.async_get_rest_mode_period.assert_not_awaited()


@pytest.mark.anyio
async def test_a_refreshed_rest_mode_without_a_start_keeps_the_stored_start(hass):
    store, start = await _store_with_open_rest_mode(hass)
    end = start + timedelta(days=2)
    coordinator = _coordinator(hass, store, lambda uid: {
        "id": uid, "start_day": None, "start_time": None, "end_time": end.isoformat(),
    })

    await _import_without_the_open_rest_mode(coordinator)

    [event] = store.events(start, dt_util.utcnow())
    assert (event.uid, event.start, event.end) == ("r1", start, end)


@pytest.mark.anyio
async def test_the_import_lock_is_free_while_a_rest_mode_is_fetched(hass):
    store, _ = await _store_with_open_rest_mode(hass)
    fetching = asyncio.Event()
    oura_answers = asyncio.Event()

    async def fetch(uid):
        fetching.set()
        await oura_answers.wait()

    coordinator = _coordinator(hass, store, fetch)
    import_task = asyncio.create_task(_import_without_the_open_rest_mode(coordinator))
    await fetching.wait()

    assert not coordinator._history_lock.locked()
    oura_answers.set()
    await import_task
