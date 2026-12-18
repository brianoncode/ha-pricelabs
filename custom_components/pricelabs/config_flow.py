"""Configure a PriceLabs listing with API key discovery."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict, SelectSelector, SelectSelectorConfig, SelectSelectorMode,
    TextSelector, TextSelectorConfig, TextSelectorType,
)

from .api import PriceLabsAuthError, PriceLabsClient, PriceLabsError
from .const import (
    CONF_CHECK_IN, CONF_CHECK_OUT, CONF_LISTING, CONF_LISTING_ID, CONF_LISTING_NAME,
    CONF_PMS, CONF_PRICES, CONF_TIME_ZONE, DEFAULT_CHECK_IN, DEFAULT_CHECK_OUT, DOMAIN,
)


def key_schema() -> vol.Schema:
    return vol.Schema({vol.Required(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))})


class PriceLabsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._api_key = ""
        self._listings: dict[str, dict[str, Any]] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            try:
                rows = await PriceLabsClient(async_get_clientsession(self.hass), key).listings()
            except PriceLabsAuthError:
                errors["base"] = "invalid_auth"
            except PriceLabsError:
                errors["base"] = "cannot_connect"
            else:
                self._listings = {f"{str(row['pms_name']).lower()}:{row['listing_id']}": row for row in rows}
                if not self._listings:
                    errors["base"] = "no_listings"
                else:
                    self._api_key = key
                    return await self.async_step_listing()
        return self.async_show_form(step_id="user", data_schema=key_schema(), errors=errors)

    async def async_step_listing(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            selected = user_input[CONF_LISTING]
            if selected not in self._listings:
                errors[CONF_LISTING] = "invalid_listing"
            else:
                try:
                    tz = ZoneInfo(user_input[CONF_TIME_ZONE])
                    arrival = time.fromisoformat(user_input[CONF_CHECK_IN])
                    departure = time.fromisoformat(user_input[CONF_CHECK_OUT])
                    if arrival.tzinfo is not None or departure.tzinfo is not None:
                        raise ValueError
                except (ZoneInfoNotFoundError, ValueError):
                    errors["base"] = "invalid_schedule"
                else:
                    row = self._listings[selected]
                    listing_id = str(row["listing_id"])
                    pms = str(row["pms_name"]).lower()
                    name = str(row.get("listing_name") or row.get("property_name") or listing_id)
                    await self.async_set_unique_id(f"{pms}:{listing_id}")
                    self._abort_if_unique_id_configured()
                    today = datetime.now(tz).date()
                    try:
                        await PriceLabsClient(async_get_clientsession(self.hass), self._api_key).reservations(
                            listing_id, pms, today - timedelta(days=1), today + timedelta(days=1)
                        )
                    except PriceLabsAuthError:
                        errors["base"] = "reservation_access"
                    except PriceLabsError:
                        errors["base"] = "cannot_connect"
                    else:
                        return self.async_create_entry(title=name, data={
                            CONF_API_KEY: self._api_key, CONF_LISTING_ID: listing_id, CONF_PMS: pms,
                            CONF_LISTING_NAME: name, CONF_TIME_ZONE: tz.key,
                            CONF_CHECK_IN: arrival.isoformat(timespec="minutes"),
                            CONF_CHECK_OUT: departure.isoformat(timespec="minutes"),
                            CONF_PRICES: user_input[CONF_PRICES],
                        })
        options = [
            SelectOptionDict(value=key, label=f"{row.get('listing_name') or row.get('property_name') or row['listing_id']} ({key})")
            for key, row in self._listings.items()
        ]
        return self.async_show_form(step_id="listing", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_LISTING): SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)),
            vol.Required(CONF_TIME_ZONE, default=self.hass.config.time_zone): str,
            vol.Required(CONF_CHECK_IN, default=DEFAULT_CHECK_IN): str,
            vol.Required(CONF_CHECK_OUT, default=DEFAULT_CHECK_OUT): str,
            vol.Required(CONF_PRICES, default=True): bool,
        }))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                tz = ZoneInfo(user_input[CONF_TIME_ZONE])
                arrival = time.fromisoformat(user_input[CONF_CHECK_IN])
                departure = time.fromisoformat(user_input[CONF_CHECK_OUT])
                if arrival.tzinfo is not None or departure.tzinfo is not None:
                    raise ValueError
            except (ZoneInfoNotFoundError, ValueError):
                errors["base"] = "invalid_schedule"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={
                    CONF_TIME_ZONE: tz.key,
                    CONF_CHECK_IN: arrival.isoformat(timespec="minutes"),
                    CONF_CHECK_OUT: departure.isoformat(timespec="minutes"),
                    CONF_PRICES: user_input[CONF_PRICES],
                })
        return self.async_show_form(step_id="reconfigure", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_TIME_ZONE, default=entry.data[CONF_TIME_ZONE]): str,
            vol.Required(CONF_CHECK_IN, default=entry.data[CONF_CHECK_IN]): str,
            vol.Required(CONF_CHECK_OUT, default=entry.data[CONF_CHECK_OUT]): str,
            vol.Required(CONF_PRICES, default=entry.data.get(CONF_PRICES, True)): bool,
        }))

    async def async_step_reauth(self, entry_data: dict[str, Any]):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            key = user_input[CONF_API_KEY].strip()
            try:
                rows = await PriceLabsClient(async_get_clientsession(self.hass), key).listings()
            except PriceLabsAuthError:
                errors["base"] = "invalid_auth"
            except PriceLabsError:
                errors["base"] = "cannot_connect"
            else:
                if any(str(row["listing_id"]) == entry.data[CONF_LISTING_ID] and str(row["pms_name"]).lower() == entry.data[CONF_PMS] for row in rows):
                    return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: key})
                errors["base"] = "invalid_listing"
        return self.async_show_form(step_id="reauth_confirm", data_schema=key_schema(), errors=errors)
