"""The Oura Ring integration."""
from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_entry_oauth2_flow, config_validation as cv

from .api import OuraApiClient
from .const import (
    DOMAIN,
    CONF_UPDATE_INTERVAL,
    CONF_HISTORICAL_MONTHS,
    CONF_HISTORICAL_DATA_IMPORTED,
    CONF_STATISTICS_RECONCILE_DAYS,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_HISTORICAL_MONTHS,
    DEFAULT_STATISTICS_RECONCILE_DAYS,
)
from .coordinator import OuraDataUpdateCoordinator
from .history import async_remove_store as async_remove_event_store
from .lifetime import async_remove_store as async_remove_lifetime_store

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.CALENDAR]

SERVICE_RECONCILE_STATISTICS = "reconcile_statistics"
ATTR_DAYS = "days"
RECONCILE_SERVICE_SCHEMA = vol.Schema(
    {vol.Optional(ATTR_DAYS): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440))}
)

# Config entry only (no YAML configuration)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _async_register_services(hass: HomeAssistant) -> None:
    """Register integration services once for the domain."""
    if hass.services.has_service(DOMAIN, SERVICE_RECONCILE_STATISTICS):
        return

    async def _handle_reconcile(call: ServiceCall) -> None:
        """Backfill recent Oura data into long-term statistics on demand."""
        requested_days = call.data.get(ATTR_DAYS)
        for coordinator in hass.data.get(DOMAIN, {}).values():
            if not isinstance(coordinator, OuraDataUpdateCoordinator):
                continue
            days = requested_days or coordinator.entry.options.get(
                CONF_STATISTICS_RECONCILE_DAYS, DEFAULT_STATISTICS_RECONCILE_DAYS
            )
            await coordinator.async_reconcile_statistics(max(1, days))

    hass.services.async_register(
        DOMAIN,
        SERVICE_RECONCILE_STATISTICS,
        _handle_reconcile,
        schema=RECONCILE_SERVICE_SCHEMA,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Oura Ring from a config entry."""
    _LOGGER.debug("Setting up Oura Ring entry. Entry data keys: %s", list(entry.data.keys()))

    Implementation = (
        await config_entry_oauth2_flow.async_get_config_entry_implementation(
            hass, entry
        )
    )

    session = config_entry_oauth2_flow.OAuth2Session(hass, entry, Implementation)

    # Log session state for debugging
    _LOGGER.debug("OAuth2Session created. Valid token: %s", session.valid_token)

    # Pass the entry to the API client so it can access the token directly
    api_client = OuraApiClient(hass, session, entry)

    # Get update interval from options, or use default
    update_interval = entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
    coordinator = OuraDataUpdateCoordinator(hass, api_client, entry, update_interval)

    # Persistent flag in config entry options; prevents re-importing on every restart
    historical_data_imported = entry.options.get(CONF_HISTORICAL_DATA_IMPORTED, False)
    historical_days = (
        entry.options.get(CONF_HISTORICAL_MONTHS, DEFAULT_HISTORICAL_MONTHS) * 30
    )

    await coordinator.lifetime.async_load()
    await coordinator.events.async_load()

    if not historical_data_imported:
        # The full historical import below covers today's reconcile window.
        coordinator.mark_reconciled_today()

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Import only after platforms are set up so statistics use the registered entity IDs (#81).
    if not historical_data_imported:
        _LOGGER.info("Loading %d days of historical data...", historical_days)

        try:
            await coordinator.async_load_historical_data(historical_days)

            new_options = {**entry.options, CONF_HISTORICAL_DATA_IMPORTED: True}
            hass.config_entries.async_update_entry(entry, options=new_options)
            _LOGGER.info("Historical data import complete - flag saved to prevent re-import")
        except Exception as err:
            _LOGGER.error("Failed to load historical data: %s", err)
            # Regular updates still work; let the next poll reconcile instead.
            coordinator.reset_reconcile_marker()
    else:
        _LOGGER.debug("Historical data already imported - skipping")
        if not coordinator.lifetime.initialized:
            # Installs from before the lifetime counters; in the background, not to hold up startup.
            entry.async_create_background_task(
                hass,
                coordinator.async_initialize_lifetime(historical_days),
                "oura_lifetime_counters_init",
            )

    # Must come after the import flag is saved, otherwise saving it triggers a reload.
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    _async_register_services(hass)

    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        # A reload reads the event file right away; a delayed save would land after it.
        await coordinator.async_flush_events()
        # Remove the domain service once the last entry is gone.
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, SERVICE_RECONCILE_STATISTICS)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the lifetime counter state and the history events of a removed entry."""
    await async_remove_lifetime_store(hass, entry.entry_id)
    await async_remove_event_store(hass, entry.entry_id)
