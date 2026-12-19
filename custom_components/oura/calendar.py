"""Calendar of Oura history: sleep, charging, ring-off, workouts, sessions, rest mode and tags."""
from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .binary_sensor import _oura_device_info
from .const import ATTRIBUTION, DOMAIN
from .coordinator import OuraDataUpdateCoordinator
from .history import OuraEvent


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Oura history calendar."""
    async_add_entities([OuraHistoryCalendar(hass.data[DOMAIN][entry.entry_id])])


# Calendar events must have a positive duration. An ongoing event ends this long
# after now: the calendar updates its state at an event's end, so it stays on.
_MIN_DURATION = timedelta(minutes=1)


def _calendar_event(event: OuraEvent, now: datetime) -> CalendarEvent:
    end = now + _MIN_DURATION if event.ongoing else event.end
    return CalendarEvent(
        start=dt_util.as_local(event.start),
        end=dt_util.as_local(max(end, event.start + _MIN_DURATION)),
        summary=event.summary,
        description=event.description or None,
        uid=event.uid,
    )


class OuraHistoryCalendar(CoordinatorEntity[OuraDataUpdateCoordinator], CalendarEntity):
    """Past Oura periods with their exact start and end."""

    _attr_attribution = ATTRIBUTION
    # A history view: events appear once Oura reports them, so its state and triggers rarely fire.
    _attr_entity_registry_enabled_default = False
    _attr_has_entity_name = True
    _attr_translation_key = "history"

    def __init__(self, coordinator: OuraDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_history"

    @property
    def device_info(self) -> DeviceInfo:
        return _oura_device_info(self.coordinator)

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.utcnow()
        event = self.coordinator.events.current_or_next(now)
        return _calendar_event(event, now) if event else None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.events.async_add_listener(self.async_write_ha_state))

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        now = dt_util.utcnow()
        return [_calendar_event(e, now) for e in self.coordinator.events.events(start_date, end_date, now)]
