"""Setup ordering for the one-time historical import (issues #80 / #81)."""
from __future__ import annotations

import asyncio
import threading
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.oura import async_setup_entry
from custom_components.oura.const import CONF_HISTORICAL_DATA_IMPORTED
from custom_components.oura.coordinator import OuraDataUpdateCoordinator


def _make_entry(imported: bool) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "mock_entry_id"
    entry.data = {}
    entry.options = {"historical_months": 3, CONF_HISTORICAL_DATA_IMPORTED: imported}
    return entry


def _make_coordinator(lifetime_initialized: bool = True) -> MagicMock:
    coordinator = MagicMock()
    coordinator.async_config_entry_first_refresh = AsyncMock()
    coordinator.async_load_historical_data = AsyncMock()
    coordinator.async_initialize_lifetime = MagicMock(return_value="lifetime_init")
    coordinator.lifetime.async_load = AsyncMock()
    coordinator.lifetime.initialized = lifetime_initialized
    return coordinator


async def _run_setup(mock_hass, entry, coordinator) -> tuple[bool, MagicMock]:
    manager = MagicMock()
    manager.attach_mock(coordinator.mark_reconciled_today, "mark_reconciled_today")
    manager.attach_mock(coordinator.reset_reconcile_marker, "reset_reconcile_marker")
    manager.attach_mock(coordinator.async_config_entry_first_refresh, "first_refresh")
    manager.attach_mock(coordinator.async_load_historical_data, "load_historical")
    manager.attach_mock(mock_hass.config_entries.async_forward_entry_setups, "forward")
    manager.attach_mock(mock_hass.config_entries.async_update_entry, "update_entry")
    manager.attach_mock(entry.add_update_listener, "add_update_listener")

    with patch(
        "custom_components.oura.config_entry_oauth2_flow.async_get_config_entry_implementation",
        new=AsyncMock(),
    ), patch("custom_components.oura.config_entry_oauth2_flow.OAuth2Session"), \
         patch("custom_components.oura.OuraApiClient"), \
         patch("custom_components.oura.OuraDataUpdateCoordinator", return_value=coordinator), \
         patch("custom_components.oura._async_register_services"):
        result = await async_setup_entry(mock_hass, entry)

    return result, manager


def _call_names(manager: MagicMock) -> list[str]:
    return [call[0] for call in manager.mock_calls if "." not in call[0] and call[0]]


@pytest.mark.anyio
async def test_fresh_install_imports_history_after_platforms(mock_hass):
    """Entities must be registered before the import so statistic IDs match (#81)."""
    entry = _make_entry(imported=False)
    coordinator = _make_coordinator()

    result, manager = await _run_setup(mock_hass, entry, coordinator)

    assert result is True
    assert _call_names(manager) == [
        "mark_reconciled_today",
        "first_refresh",
        "forward",
        "load_historical",
        "update_entry",
        "add_update_listener",
    ]
    coordinator.async_load_historical_data.assert_awaited_once_with(90)
    new_options = mock_hass.config_entries.async_update_entry.call_args.kwargs["options"]
    assert new_options[CONF_HISTORICAL_DATA_IMPORTED] is True


@pytest.mark.anyio
async def test_fresh_install_import_failure_resets_reconcile(mock_hass):
    """A failed import leaves the flag unset and lets the next poll reconcile."""
    entry = _make_entry(imported=False)
    coordinator = _make_coordinator()
    coordinator.async_load_historical_data.side_effect = RuntimeError("boom")

    result, manager = await _run_setup(mock_hass, entry, coordinator)

    assert result is True
    names = _call_names(manager)
    assert "update_entry" not in names
    assert names.index("reset_reconcile_marker") < names.index("add_update_listener")


@pytest.mark.anyio
async def test_existing_install_skips_import(mock_hass):
    """Already-imported entries do no historical work and keep the daily reconcile."""
    entry = _make_entry(imported=True)
    coordinator = _make_coordinator()

    result, manager = await _run_setup(mock_hass, entry, coordinator)

    assert result is True
    assert _call_names(manager) == ["first_refresh", "forward", "add_update_listener"]
    entry.async_create_background_task.assert_not_called()


@pytest.mark.anyio
async def test_existing_install_initialises_lifetime_counters_in_background(mock_hass):
    """Installs from before the lifetime counters load their history without holding up startup."""
    entry = _make_entry(imported=True)
    coordinator = _make_coordinator(lifetime_initialized=False)

    result, manager = await _run_setup(mock_hass, entry, coordinator)

    assert result is True
    coordinator.lifetime.async_load.assert_awaited_once()
    coordinator.async_initialize_lifetime.assert_called_once_with(90)
    entry.async_create_background_task.assert_called_once()
    assert entry.async_create_background_task.call_args.args[1] == "lifetime_init"
    assert "load_historical" not in _call_names(manager)


def _bare_coordinator(mock_hass, mock_config_entry, api_data) -> OuraDataUpdateCoordinator:
    coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
    coordinator.hass = mock_hass
    coordinator.entry = mock_config_entry
    coordinator.api_client = MagicMock()
    coordinator.api_client.async_get_data = AsyncMock(return_value=api_data)
    coordinator.data = None
    coordinator._last_reconcile_day = None
    coordinator.lifetime = MagicMock(initialized=False)
    coordinator._lifetime_retry_days = None
    coordinator.history = MagicMock(async_write=AsyncMock())
    coordinator._history_lock = asyncio.Lock()
    mock_hass.async_create_background_task = MagicMock(
        side_effect=lambda target, name, eager_start=True: asyncio.get_running_loop().create_task(target)
    )
    mock_hass.async_add_executor_job = MagicMock(
        side_effect=lambda target, *args: asyncio.get_running_loop().run_in_executor(None, target, *args)
    )
    return coordinator


async def _background_done(coordinator) -> None:
    await asyncio.gather(*coordinator.entry._background_tasks)


@pytest.mark.anyio
async def test_marked_day_skips_reconcile_on_poll(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    """First refresh after a fresh install must not reconcile ahead of the import (#80)."""
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    coordinator.mark_reconciled_today()

    with patch(
        "custom_components.oura.coordinator.async_import_statistics", new=AsyncMock()
    ) as mock_import:
        await coordinator._async_update_data()

    assert not mock_import.called
    coordinator.api_client.async_get_data.assert_awaited_once_with(days_back=1)


@pytest.mark.anyio
async def test_reset_marker_reconciles_on_next_poll(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    """After a reset, the next poll runs the daily reconcile again."""
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    coordinator.mark_reconciled_today()
    coordinator.reset_reconcile_marker()

    with patch(
        "custom_components.oura.coordinator.async_import_statistics", new=AsyncMock()
    ) as mock_import:
        await coordinator._async_update_data()

    assert mock_import.called


@pytest.mark.anyio
async def test_reconcile_poll_takes_state_from_regular_window(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    """The wide reconcile fetch feeds statistics only, never entity state.

    Otherwise a score older than the 1-day window reappears for one poll a day
    and goes unavailable again on the next poll.
    """
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    wide_data = {"readiness": {"data": [{"day": "2024-01-10", "score": 88}]}}
    state_data = {"ring_battery_level": {"data": [{"timestamp": "2024-01-15T06:00:00Z", "level": 50}]}}
    coordinator.api_client.async_get_data = AsyncMock(side_effect=[wide_data, state_data])

    with patch(
        "custom_components.oura.coordinator.async_import_statistics", new=AsyncMock()
    ) as mock_import:
        result = await coordinator._async_update_data()

    reconcile_days = coordinator.api_client.async_get_data.await_args_list[0].kwargs["days_back"]
    assert reconcile_days > 1
    assert coordinator.api_client.async_get_data.await_args_list[1].kwargs == {"days_back": 1}
    assert mock_import.await_args.args[1] is wide_data
    assert "readiness_score" not in result
    assert result["ring_battery_level"] == 50


@pytest.mark.anyio
async def test_poll_imports_intraday_history_from_the_widest_fetch(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    """The daily reconcile window feeds the hourly history; other polls feed their 1-day fetch."""
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    wide_data = {"readiness": {"data": []}}
    coordinator.api_client.async_get_data = AsyncMock(side_effect=[wide_data, mock_oura_api_data])

    with patch("custom_components.oura.coordinator.async_import_statistics", new=AsyncMock()), \
         patch("custom_components.oura.coordinator.build_history", side_effect=lambda data, now: data):
        await coordinator._async_update_data()
        coordinator.api_client.async_get_data = AsyncMock(return_value=mock_oura_api_data)
        await coordinator._async_update_data()
        await _background_done(coordinator)

    assert [c.args[0] for c in coordinator.history.async_write.await_args_list] == [
        wide_data, mock_oura_api_data,
    ]


@pytest.mark.anyio
async def test_history_is_built_off_the_event_loop(mock_hass, mock_config_entry, mock_oura_api_data):
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    threads: list[int] = []

    def build(data, now):
        threads.append(threading.get_ident())
        return MagicMock(events=[], event_coverage={})

    with patch("custom_components.oura.coordinator.build_history", side_effect=build):
        await coordinator._async_import_history(mock_oura_api_data, reconcile=False)

    assert threads and threads[0] != threading.get_ident()
    coordinator.history.async_write.assert_awaited_once()


@pytest.mark.anyio
async def test_only_a_reconcile_import_rewrites_every_hour(mock_hass, mock_config_entry, mock_oura_api_data):
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    coordinator.mark_reconciled_today()
    calls = MagicMock()
    calls.attach_mock(coordinator.history.clear, "clear")
    calls.attach_mock(coordinator.history.async_write, "write")

    await coordinator._async_update_data()
    await _background_done(coordinator)
    assert [c[0] for c in calls.mock_calls] == ["write"]

    with patch("custom_components.oura.coordinator.async_import_statistics", new=AsyncMock()):
        await coordinator.async_reconcile_statistics(7)
    assert [c[0] for c in calls.mock_calls] == ["write", "clear", "write"]


@pytest.mark.anyio
async def test_failed_history_import_keeps_the_poll(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    coordinator.mark_reconciled_today()
    coordinator.history.async_write = AsyncMock(side_effect=RuntimeError("recorder gone"))

    result = await coordinator._async_update_data()
    await _background_done(coordinator)

    assert result["ring_battery_level"] == 75
    coordinator.history.async_write.assert_awaited_once()


@pytest.mark.anyio
async def test_poll_returns_while_the_history_import_waits_for_the_recorder(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    coordinator.mark_reconciled_today()
    recorder_free = asyncio.Event()
    log: list[str] = []

    async def write(history):
        log.append("start")
        await recorder_free.wait()
        log.append("end")

    coordinator.history.async_write = AsyncMock(side_effect=write)

    result = await coordinator._async_update_data()
    await asyncio.sleep(0)

    assert result["ring_battery_level"] == 75
    assert log == ["start"]
    recorder_free.set()
    await _background_done(coordinator)
    assert log == ["start", "end"]


@pytest.mark.anyio
async def test_reconcile_action_import_waits_for_the_running_poll_import(
    mock_hass, mock_config_entry, mock_oura_api_data
):
    coordinator = _bare_coordinator(mock_hass, mock_config_entry, mock_oura_api_data)
    coordinator.mark_reconciled_today()
    recorder_free = asyncio.Event()
    log: list[str] = []

    async def write(history):
        log.append("start")
        if len(log) == 1:
            await recorder_free.wait()
        log.append("end")

    coordinator.history.async_write = AsyncMock(side_effect=write)

    with patch("custom_components.oura.coordinator.async_import_statistics", new=AsyncMock()):
        await coordinator._async_update_data()
        await asyncio.sleep(0)
        reconcile = asyncio.create_task(coordinator.async_reconcile_statistics(7))
        for _ in range(5):
            await asyncio.sleep(0)
        assert log == ["start"]
        recorder_free.set()
        await reconcile

    assert log == ["start", "end", "start", "end"]
