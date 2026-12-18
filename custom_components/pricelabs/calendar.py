"""Read-only reservation calendar with booked revenue in each event."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import PriceLabsCoordinator
from .entity import PriceLabsEntity
from .models import Reservation, calendar_description

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([ReservationCalendar(entry.runtime_data)])


class ReservationCalendar(PriceLabsEntity, CalendarEntity):
    """Confirmed stays with exact IDs and financial details; no writes."""

    _attr_translation_key = "reservations"

    def __init__(self, coordinator: PriceLabsCoordinator) -> None:
        super().__init__(coordinator, "reservations")

    def _event(self, reservation: Reservation) -> CalendarEvent:
        start, end = reservation.bounds(self.coordinator.tz, self.coordinator.check_in, self.coordinator.check_out)
        revenue = reservation.rental_revenue
        summary = f"Reserved · {revenue:,.2f} {reservation.currency}" if revenue is not None and reservation.currency else "Reserved"
        return CalendarEvent(
            start=start, end=end, summary=summary,
            uid=reservation.reservation_id, description=calendar_description(reservation)
        )

    @property
    def event(self) -> CalendarEvent | None:
        now = self.coordinator.now
        events = (self._event(r) for r in self.coordinator.data.reservations)
        return next((event for event in events if event.end > now), None)

    async def async_get_events(self, hass: HomeAssistant, start_date: datetime, end_date: datetime) -> list[CalendarEvent]:
        if not self.available:
            raise HomeAssistantError("PriceLabs reservations are unavailable")
        events = (self._event(r) for r in self.coordinator.data.reservations)
        return [event for event in events if event.end > start_date and event.start < end_date]
