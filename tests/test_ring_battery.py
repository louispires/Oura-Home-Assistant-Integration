"""Tests for ring battery level and ring configuration functionality."""
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.oura.coordinator import OuraDataUpdateCoordinator


# ---------------------------------------------------------------------------
# Coordinator: ring battery level processing
# ---------------------------------------------------------------------------

class TestProcessRingBatteryLevel:
    """Tests for _process_ring_battery_level."""

    def _make_coordinator(self):
        coordinator = MagicMock(spec=OuraDataUpdateCoordinator)
        coordinator.data = None
        return coordinator

    def test_battery_level_and_not_charging(self):
        """Battery level and charging=False are extracted correctly."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_battery_level": {
                "data": [
                    {
                        "timestamp": "2024-01-15T08:00:00+00:00",
                        "timestamp_unix": 1705312800000,
                        "level": 72,
                        "charging": False,
                        "in_charger": False,
                    }
                ]
            }
        }
        processed = {}
        coordinator._process_ring_battery_level(data, processed)

        assert processed["ring_battery_level"] == 72
        assert processed["ring_battery_charging"] is False

    def test_last_sync_is_latest_sample_timestamp(self):
        """ring_last_sync is the UTC timestamp of the newest battery sample."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_battery_level": {
                "data": [
                    {"timestamp": "2024-01-15T06:00:00Z", "level": 80, "charging": False},
                    {"timestamp": "2024-01-15T08:00:00+02:00", "level": 72, "charging": False},
                ]
            }
        }
        processed = {}
        coordinator._process_ring_battery_level(data, processed)

        assert processed["ring_last_sync"] == datetime(2024, 1, 15, 6, 0, tzinfo=UTC)

    def test_battery_level_while_charging(self):
        """Battery level and charging=True are extracted correctly."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_battery_level": {
                "data": [
                    {
                        "timestamp": "2024-01-15T10:00:00+00:00",
                        "timestamp_unix": 1705320000000,
                        "level": 85,
                        "charging": True,
                        "in_charger": True,
                    }
                ]
            }
        }
        processed = {}
        coordinator._process_ring_battery_level(data, processed)

        assert processed["ring_battery_level"] == 85
        assert processed["ring_battery_charging"] is True

    def test_charging_none_when_field_missing(self):
        """charging key becomes None when not present in API response."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_battery_level": {
                "data": [{"timestamp": "2024-01-15T08:00:00+00:00", "timestamp_unix": 1705312800000, "level": 60}]
            }
        }
        processed = {}
        coordinator._process_ring_battery_level(data, processed)

        assert processed["ring_battery_level"] == 60
        assert processed["ring_battery_charging"] is None

    def test_empty_data_sets_nothing(self):
        """Empty data list does not set any battery keys."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {"ring_battery_level": {"data": []}}
        processed = {}
        coordinator._process_ring_battery_level(data, processed)

        assert "ring_battery_level" not in processed
        assert "ring_battery_charging" not in processed

    def test_missing_key_sets_nothing(self):
        """Missing ring_battery_level key does not set any battery keys."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        processed = {}
        coordinator._process_ring_battery_level({}, processed)

        assert "ring_battery_level" not in processed

    def test_newest_reading_is_used_whatever_the_order(self):
        """The sample with the newest timestamp is the current value, wherever it sits in the list."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_battery_level": {
                "data": [
                    {"timestamp": "2024-01-15T06:00:00.000Z", "level": 20, "charging": False},
                    {"timestamp": "2024-01-15T10:00:00.000Z", "level": 95, "charging": True},
                    {"timestamp": "2024-01-15T08:00:00.000Z", "level": 50, "charging": False},
                ]
            }
        }
        processed = {}
        coordinator._process_ring_battery_level(data, processed)

        assert processed["ring_battery_level"] == 95
        assert processed["ring_battery_charging"] is True
        assert processed["ring_last_sync"] == datetime(2024, 1, 15, 10, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Coordinator: ring configuration processing
# ---------------------------------------------------------------------------

class TestProcessRingConfiguration:
    """Tests for _process_ring_configuration."""

    def test_all_fields_extracted(self):
        """All ring configuration fields are extracted into processed dict."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_configuration": {
                "data": [
                    {
                        "id": "ring-1",
                        "hardware_type": "gen4",
                        "firmware_version": "2.8.10",
                        "color": "stealth_black",
                        "design": "horizon",
                        "size": 9,
                    }
                ]
            }
        }
        processed = {}
        coordinator._process_ring_configuration(data, processed)

        assert processed["ring_hardware_type"] == "gen4"
        assert processed["ring_firmware_version"] == "2.8.10"
        assert processed["ring_color"] == "stealth_black"
        assert processed["ring_design"] == "horizon"
        assert processed["ring_size"] == 9

    def test_optional_fields_none_when_missing(self):
        """Optional fields default to None when absent from API response."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_configuration": {
                "data": [{"id": "ring-1"}]
            }
        }
        processed = {}
        coordinator._process_ring_configuration(data, processed)

        assert processed["ring_hardware_type"] is None
        assert processed["ring_firmware_version"] is None
        assert processed["ring_color"] is None

    def test_empty_data_sets_nothing(self):
        """Empty data list does not set any ring configuration keys."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        processed = {}
        coordinator._process_ring_configuration({"ring_configuration": {"data": []}}, processed)

        assert "ring_hardware_type" not in processed

    @pytest.mark.parametrize("reverse", [False, True])
    def test_most_recent_config_used_for_multiple_rings(self, reverse: bool):
        """Most recently set up ring is used regardless of response order."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        ring_configs = [
            {
                "id": "ring-1",
                "hardware_type": "gen4",
                "firmware_version": "2.8.10",
                "set_up_at": "2025-12-21T00:00:00.000Z",
            },
            {
                "id": "ring-2",
                "hardware_type": "or5",
                "firmware_version": "2.1.3",
                "set_up_at": "2026-07-08T00:00:00.000Z",
            },
        ]
        if reverse:
            ring_configs.reverse()
        data = {"ring_configuration": {"data": ring_configs}}
        processed = {}
        coordinator._process_ring_configuration(data, processed)

        assert processed["ring_hardware_type"] == "or5"
        assert processed["ring_firmware_version"] == "2.1.3"

    def test_first_config_used_when_setup_timestamps_missing(self):
        """First ring remains the fallback when setup timestamps are unavailable."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_configuration": {
                "data": [
                    {"id": "ring-1", "hardware_type": "gen4"},
                    {"id": "ring-2", "hardware_type": "gen3"},
                ]
            }
        }
        processed = {}
        coordinator._process_ring_configuration(data, processed)

        assert processed["ring_hardware_type"] == "gen4"

    def test_naive_timestamp_beats_missing_timestamp(self):
        """Naive setup timestamps are handled safely and preferred over missing values."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_configuration": {
                "data": [
                    {
                        "id": "ring-1",
                        "hardware_type": "gen4",
                        "firmware_version": "2.8.10",
                        "set_up_at": "2026-07-08T00:00:00",
                    },
                    {
                        "id": "ring-2",
                        "hardware_type": "gen3",
                        "firmware_version": "2.1.3",
                    },
                ]
            }
        }
        processed = {}

        coordinator._process_ring_configuration(data, processed)

        assert processed["ring_hardware_type"] == "gen4"
        assert processed["ring_firmware_version"] == "2.8.10"

    def test_invalid_timestamp_falls_back_without_crashing(self):
        """Malformed setup timestamps are ignored instead of breaking selection."""
        coordinator = OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)
        data = {
            "ring_configuration": {
                "data": [
                    {
                        "id": "ring-1",
                        "hardware_type": "gen3",
                        "firmware_version": "2.1.3",
                        "set_up_at": "not-a-datetime",
                    },
                    {
                        "id": "ring-2",
                        "hardware_type": "gen4",
                        "firmware_version": "2.8.10",
                        "set_up_at": "2026-07-08T00:00:00.000Z",
                    },
                ]
            }
        }
        processed = {}

        coordinator._process_ring_configuration(data, processed)

        assert processed["ring_hardware_type"] == "gen4"
        assert processed["ring_firmware_version"] == "2.8.10"


# ---------------------------------------------------------------------------
# API client: ring_battery_level endpoint
# ---------------------------------------------------------------------------

class TestRingBatteryApiMethod:
    """Tests for OuraApiClient._async_get_ring_battery_level."""

    @pytest.mark.anyio
    async def test_fetches_every_sample_from_six_hours_before_coverage(self):
        """All pages of the range are fetched, starting 6 hours before local midnight of the start date."""
        from zoneinfo import ZoneInfo

        from custom_components.oura.api import OuraApiClient

        hass = MagicMock()
        hass.config.time_zone = "Europe/Berlin"
        client = OuraApiClient(hass, MagicMock(), MagicMock())
        pages = [
            {"data": [{"level": 80, "timestamp": "2026-12-16T10:00:00Z"}], "next_token": "t1"},
            {"data": [{"level": 81, "timestamp": "2026-12-17T10:00:00Z"}], "next_token": None},
        ]
        client._async_get = AsyncMock(side_effect=pages)

        result = await client._async_get_ring_battery_level(date(2026, 12, 16), date(2026, 12, 18))

        assert [c.args[1] for c in client._async_get.call_args_list] == [
            {"start_datetime": "2026-12-15T17:00:00Z", "end_datetime": "2026-12-17T23:00:00Z"},
            {"next_token": "t1"},
        ]
        assert [s["level"] for s in result["data"]] == [80, 81]
        assert result["coverage_start"] == datetime(2026, 12, 16, tzinfo=ZoneInfo("Europe/Berlin"))

    @pytest.mark.anyio
    async def test_ring_without_samples_in_the_range_reports_its_last_sample(self):
        """A ring that has not synced for days keeps showing its last battery sample and sync time."""
        from custom_components.oura.api import OuraApiClient

        hass = MagicMock()
        hass.config.time_zone = "UTC"
        client = OuraApiClient(hass, MagicMock(), MagicMock())
        last = {"timestamp": "2026-12-10T08:00:00.000Z", "level": 40, "charging": False, "in_charger": False}
        client._async_get = AsyncMock(
            side_effect=lambda url, params, **_: {"data": [last]} if params.get("latest") == "true" else {"data": []}
        )

        data = {"ring_battery_level": await client._async_get_ring_battery_level(date(2026, 12, 16), date(2026, 12, 18))}
        processed = {}
        OuraDataUpdateCoordinator.__new__(OuraDataUpdateCoordinator)._process_ring_battery_level(data, processed)

        assert processed["ring_battery_level"] == 40
        assert processed["ring_last_sync"] == datetime(2026, 12, 10, 8, tzinfo=UTC)
        assert processed["ring_battery_charging"] is False

    @pytest.mark.anyio
    async def test_long_ranges_are_fetched_in_windows_of_at_most_30_days_across_dst(self):
        """Oura rejects battery ranges longer than 30 days; a DST change must not stretch a window."""
        from datetime import timedelta
        from zoneinfo import ZoneInfo

        from custom_components.oura.api import OuraApiClient

        hass = MagicMock()
        hass.config.time_zone = "Europe/Berlin"
        client = OuraApiClient(hass, MagicMock(), MagicMock())
        client._async_get = AsyncMock(side_effect=lambda url, params, **_: {"data": [{"level": 1}]})

        result = await client._async_get_ring_battery_level(date(2026, 9, 25), date(2026, 12, 25))

        windows = [
            (datetime.fromisoformat(c.args[1]["start_datetime"]), datetime.fromisoformat(c.args[1]["end_datetime"]))
            for c in client._async_get.call_args_list
        ]
        berlin = ZoneInfo("Europe/Berlin")
        assert windows[0][0] == datetime(2026, 9, 25, tzinfo=berlin) - timedelta(hours=6)
        assert windows[-1][1] == datetime(2026, 12, 25, tzinfo=berlin)
        assert all(end - start <= timedelta(days=30) for start, end in windows)
        assert all(a[1] == b[0] for a, b in zip(windows, windows[1:]))
        assert len(result["data"]) == len(windows) == 4

    @staticmethod
    def _client_with_windows(second_window):
        """A 90-day range in UTC with its 6-hour lead: four windows, the second answered by ``second_window``."""
        from custom_components.oura.api import OuraApiClient

        hass = MagicMock()
        hass.config.time_zone = "UTC"
        client = OuraApiClient(hass, MagicMock(), MagicMock())
        calls = 0

        async def get(url, params, **_):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise second_window
            return {"data": [{"level": calls}]}

        client._async_get = AsyncMock(side_effect=get)
        return client

    @pytest.mark.anyio
    async def test_a_failed_window_loses_only_its_samples(self):
        from aiohttp import ClientResponseError

        client = self._client_with_windows(ClientResponseError(MagicMock(), (), status=500))

        result = await client._async_get_ring_battery_level(date(2026, 9, 1), date(2026, 11, 30))

        assert [s["level"] for s in result["data"]] == [1, 3, 4]
        assert result["_partial_fetch"] is True
        second_window_start = datetime(2026, 9, 1, tzinfo=UTC) - timedelta(hours=6) + timedelta(days=30)
        assert result["failed_windows"] == [(second_window_start, second_window_start + timedelta(days=30))]
        assert result["coverage_start"] == datetime(2026, 9, 1, tzinfo=UTC)

    @pytest.mark.anyio
    async def test_a_401_in_any_window_empties_the_endpoint(self):
        from aiohttp import ClientResponseError

        client = self._client_with_windows(ClientResponseError(MagicMock(), (), status=401))

        assert await client._async_get_ring_battery_level(date(2026, 9, 1), date(2026, 11, 30)) == {"data": []}

    @pytest.mark.anyio
    async def test_a_rejected_token_in_a_window_still_raises(self):
        from homeassistant.helpers.config_entry_oauth2_flow import OAuth2TokenRequestReauthError

        client = self._client_with_windows(
            OAuth2TokenRequestReauthError(domain="oura", request_info=MagicMock(), history=(), status=400)
        )

        with pytest.raises(OAuth2TokenRequestReauthError):
            await client._async_get_ring_battery_level(date(2026, 9, 1), date(2026, 11, 30))

    @pytest.mark.anyio
    async def test_returns_empty_on_401(self):
        """Battery level returns empty data on 401 (feature not available)."""
        from aiohttp import ClientResponseError
        from custom_components.oura.api import OuraApiClient

        hass = MagicMock()
        hass.config.time_zone = "UTC"
        session = MagicMock()
        entry = MagicMock()
        client = OuraApiClient(hass, session, entry)

        err = ClientResponseError(request_info=MagicMock(), history=(), status=401)
        client._async_get = AsyncMock(side_effect=err)

        result = await client._async_get_ring_battery_level(date(2024, 1, 15), date(2024, 1, 16))

        assert result == {"data": []}

    @pytest.mark.anyio
    async def test_returns_empty_on_404(self):
        """Battery level returns empty data on 404."""
        from aiohttp import ClientResponseError
        from custom_components.oura.api import OuraApiClient

        hass = MagicMock()
        hass.config.time_zone = "UTC"
        session = MagicMock()
        entry = MagicMock()
        client = OuraApiClient(hass, session, entry)

        err = ClientResponseError(request_info=MagicMock(), history=(), status=404)
        client._async_get = AsyncMock(side_effect=err)

        result = await client._async_get_ring_battery_level(date(2024, 1, 15), date(2024, 1, 16))

        assert result == {"data": []}


# ---------------------------------------------------------------------------
# Binary sensor: OuraRingChargingBinarySensor
# ---------------------------------------------------------------------------

class TestOuraRingChargingBinarySensor:
    """Tests for OuraRingChargingBinarySensor."""

    def _make_sensor(self, coordinator_data):
        from custom_components.oura.binary_sensor import OuraRingChargingBinarySensor

        coordinator = MagicMock()
        coordinator.data = coordinator_data
        entry = MagicMock()
        entry.entry_id = "test_entry"
        coordinator.entry = entry

        sensor = OuraRingChargingBinarySensor.__new__(OuraRingChargingBinarySensor)
        sensor.coordinator = coordinator
        sensor._attr_unique_id = f"{entry.entry_id}_ring_battery_charging"
        return sensor

    def test_is_on_true_when_charging(self):
        """is_on returns True when ring is charging."""
        sensor = self._make_sensor({"ring_battery_charging": True})
        assert sensor.is_on is True

    def test_is_on_false_when_not_charging(self):
        """is_on returns False when ring is not charging."""
        sensor = self._make_sensor({"ring_battery_charging": False})
        assert sensor.is_on is False

    def test_is_on_none_when_no_data(self):
        """is_on returns None when coordinator has no data."""
        sensor = self._make_sensor(None)
        assert sensor.is_on is None

    def test_available_true_when_data_present(self):
        """available returns True when charging data is present."""
        sensor = self._make_sensor({"ring_battery_charging": True})
        assert sensor.available is True

    def test_available_false_when_charging_none(self):
        """available returns False when charging value is None (not yet loaded)."""
        sensor = self._make_sensor({"ring_battery_charging": None})
        assert sensor.available is False

    def test_available_false_when_key_missing(self):
        """available returns False when ring_battery_charging key is absent."""
        sensor = self._make_sensor({"sleep_score": 85})
        assert sensor.available is False

    def test_available_false_when_coordinator_data_none(self):
        """available returns False when coordinator.data is None."""
        sensor = self._make_sensor(None)
        assert sensor.available is False


# ---------------------------------------------------------------------------
# Device info: ring config enriches model and sw_version
# ---------------------------------------------------------------------------

class TestDeviceInfoEnrichment:
    """Tests for device info enrichment from ring configuration."""

    def _make_sensor_entity(self, coordinator_data):
        from custom_components.oura.sensor import OuraSensor
        from custom_components.oura.const import SENSOR_TYPES

        coordinator = MagicMock()
        coordinator.data = coordinator_data
        entry = MagicMock()
        entry.entry_id = "test_entry"
        coordinator.entry = entry

        sensor_type = "ring_battery_level"
        sensor = OuraSensor.__new__(OuraSensor)
        sensor.coordinator = coordinator
        sensor._sensor_type = sensor_type
        return sensor

    @pytest.mark.parametrize(
        ("hardware_type", "expected_model"),
        [("gen4", "Oura Ring 4"), ("or5", "Oura Ring 5")],
    )
    def test_model_uses_hardware_type(
        self, hardware_type: str, expected_model: str
    ):
        """device_info model maps hardware_type to a display name."""
        sensor = self._make_sensor_entity(
            {
                "ring_hardware_type": hardware_type,
                "ring_firmware_version": "2.8.10",
            }
        )
        info = sensor.device_info
        assert info["model"] == expected_model

    def test_sw_version_uses_firmware_version(self):
        """device_info sw_version is set from ring firmware_version."""
        sensor = self._make_sensor_entity({"ring_hardware_type": "gen4", "ring_firmware_version": "2.8.10"})
        info = sensor.device_info
        assert info["sw_version"] == "2.8.10"

    def test_model_defaults_when_no_config(self):
        """device_info model falls back to 'Oura Ring' when no ring config available."""
        sensor = self._make_sensor_entity({})
        info = sensor.device_info
        assert info["model"] == "Oura Ring"

    def test_sw_version_none_when_no_firmware(self):
        """device_info sw_version is None when firmware_version not available."""
        sensor = self._make_sensor_entity({"ring_hardware_type": "gen3"})
        info = sensor.device_info
        assert info.get("sw_version") is None

    def test_model_defaults_when_coordinator_data_none(self):
        """device_info model falls back to 'Oura Ring' when coordinator.data is None."""
        sensor = self._make_sensor_entity(None)
        info = sensor.device_info
        assert info["model"] == "Oura Ring"
