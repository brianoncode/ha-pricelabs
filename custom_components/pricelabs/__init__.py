"""Home Assistant integration for the PriceLabs Customer API."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
import homeassistant.helpers.config_validation as cv

from .const import CONF_LISTING_ID, CONF_PMS, DOMAIN
from .coordinator import PriceLabsCoordinator
from .models import find_reservations

PLATFORMS = [Platform.SENSOR, Platform.CALENDAR]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register a read-only action for matching calendar bookings by exact ID."""

    async def get_reservations(call: ServiceCall) -> dict:
        listing_id = call.data[CONF_LISTING_ID]
        pms = call.data[CONF_PMS].lower()
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.data.get(CONF_LISTING_ID) != listing_id or entry.data.get(CONF_PMS) != pms:
                continue
            coordinator: PriceLabsCoordinator | None = getattr(entry, "runtime_data", None)
            if entry.state is not ConfigEntryState.LOADED or coordinator is None or not coordinator.last_update_success or coordinator.data is None:
                raise HomeAssistantError("PriceLabs reservation data is unavailable")
            return {
                "listing_id": listing_id, "pms": pms,
                "updated_at": coordinator.data.updated_at.isoformat(),
                "reservations": find_reservations(coordinator.data.reservations, call.data.get("reservation_id")),
            }
        raise HomeAssistantError("No matching PriceLabs listing configured")

    hass.services.async_register(
        DOMAIN, "get_reservations", get_reservations,
        schema=vol.Schema({
            vol.Required(CONF_LISTING_ID): cv.string,
            vol.Required(CONF_PMS): cv.string,
            vol.Optional("reservation_id"): cv.string,
        }),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = PriceLabsCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start_boundary_updates()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
