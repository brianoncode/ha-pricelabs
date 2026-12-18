"""PriceLabs cloud polling and local reservation boundary updates."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
import logging
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PriceLabsAuthError, PriceLabsClient, PriceLabsError
from .const import (
    CONF_CHECK_IN, CONF_CHECK_OUT, CONF_LISTING_ID, CONF_LISTING_NAME, CONF_PMS,
    CONF_PRICES, CONF_TIME_ZONE, DOMAIN, FUTURE_DAYS, HISTORY_DAYS, POLL_MINUTES, PRICE_DAYS,
)
from .models import Reservation, booked_reservations, currency_code, parse_price, select_stays

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ListingData:
    reservations: tuple[Reservation, ...]
    prices: tuple[dict[str, Any], ...] | None
    price_currency: str | None
    updated_at: datetime


class PriceLabsCoordinator(DataUpdateCoordinator[ListingData]):
    """One coordinator per selected listing."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        from homeassistant.const import CONF_API_KEY
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=timedelta(minutes=POLL_MINUTES))
        self.entry = entry
        self.client = PriceLabsClient(async_get_clientsession(hass), entry.data[CONF_API_KEY])
        self.listing_id = entry.data[CONF_LISTING_ID]
        self.pms = entry.data[CONF_PMS]
        self.listing_name = entry.data[CONF_LISTING_NAME]
        self.tz = ZoneInfo(entry.data[CONF_TIME_ZONE])
        self.check_in = time.fromisoformat(entry.data[CONF_CHECK_IN])
        self.check_out = time.fromisoformat(entry.data[CONF_CHECK_OUT])
        self.include_prices = entry.data.get(CONF_PRICES, True)
        self._boundary_key: tuple | None = None

    @property
    def now(self) -> datetime:
        return datetime.now(self.tz)

    @property
    def stays(self) -> tuple[Reservation | None, Reservation | None]:
        return select_stays(self.data.reservations, self.now, self.tz, self.check_in, self.check_out)

    async def _async_update_data(self) -> ListingData:
        today = self.now.date()
        try:
            rows = await self.client.reservations(
                self.listing_id, self.pms, today - timedelta(days=HISTORY_DAYS),
                today + timedelta(days=FUTURE_DAYS + 1),
            )
            reservations = booked_reservations(rows, self.listing_id)
        except PriceLabsAuthError as exc:
            raise ConfigEntryAuthFailed(str(exc)) from None
        except (PriceLabsError, ValueError, KeyError, TypeError) as exc:
            raise UpdateFailed("Could not refresh PriceLabs reservations") from None

        prices = None
        currency = None
        if self.include_prices:
            try:
                response = await self.client.prices(self.listing_id, self.pms, today, today + timedelta(days=PRICE_DAYS - 1))
                prices = tuple(sorted((parse_price(row) for row in response["data"]), key=lambda row: row["date"]))
                currency = currency_code(response.get("currency"))
            except (PriceLabsError, ValueError, KeyError, TypeError):
                # Pricing entitlements can differ from reservation data. Revenue remains available.
                _LOGGER.debug("PriceLabs pricing is unavailable for a selected listing")
        return ListingData(reservations, prices, currency, self.now)

    @callback
    def async_start_boundary_updates(self) -> None:
        """Update entities at scheduled stays' boundaries without cloud requests."""
        self.entry.async_on_unload(async_track_time_interval(
            self.hass, self._async_check_boundaries, timedelta(minutes=1)
        ))

    @callback
    def _async_check_boundaries(self, _now: datetime) -> None:
        if not self.data or not self.last_update_success:
            return
        current, upcoming = self.stays
        key = (self.now.date(), current.reservation_id if current else None, upcoming.reservation_id if upcoming else None)
        if key != self._boundary_key:
            self._boundary_key = key
            self.async_update_listeners()
