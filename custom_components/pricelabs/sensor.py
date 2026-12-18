"""Current and next booking revenue plus optional nightly price forecast."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import PriceLabsEntity
from .coordinator import PriceLabsCoordinator
from .models import Reservation, number

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: PriceLabsCoordinator = entry.runtime_data
    entities = [
        ReservationRevenueSensor(coordinator, "current"),
        ReservationRevenueSensor(coordinator, "next"),
    ]
    if coordinator.include_prices:
        entities.append(NightlyRateSensor(coordinator))
    async_add_entities(entities)


class ReservationRevenueSensor(PriceLabsEntity, SensorEntity):
    """Actual reservation-level accommodation revenue, not a recommendation."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: PriceLabsCoordinator, when: str) -> None:
        super().__init__(coordinator, f"{when}_reservation_revenue")
        self._index = 0 if when == "current" else 1
        self._attr_translation_key = f"{when}_reservation_revenue"

    @property
    def reservation(self) -> Reservation | None:
        return self.coordinator.stays[self._index]

    @property
    def native_value(self) -> float | None:
        reservation = self.reservation
        return number(reservation.rental_revenue) if reservation and reservation.currency else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        reservation = self.reservation
        return reservation.currency if reservation else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        reservation = self.reservation
        return reservation.as_dict() if reservation is not None else {}


class NightlyRateSensor(PriceLabsEntity, SensorEntity):
    """Today's recommended price and a 90-day date-keyed forecast."""

    _attr_translation_key = "recommended_nightly_rate"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2
    _unrecorded_attributes = frozenset({"daily_rates"})

    def __init__(self, coordinator: PriceLabsCoordinator) -> None:
        super().__init__(coordinator, "recommended_nightly_rate")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.prices is not None and self.coordinator.data.price_currency is not None

    @property
    def native_value(self) -> float | None:
        today = self.coordinator.now.date().isoformat()
        return next((row["recommended_rate"] for row in self.coordinator.data.prices or () if row["date"] == today), None)

    @property
    def native_unit_of_measurement(self) -> str | None:
        return self.coordinator.data.price_currency

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"daily_rates": {row["date"]: row for row in self.coordinator.data.prices or ()}}
