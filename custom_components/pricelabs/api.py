"""Read-only asynchronous PriceLabs Customer API client."""
from __future__ import annotations

from datetime import date
from typing import Any

import aiohttp

from .const import API_BASE


class PriceLabsError(Exception):
    """A sanitized API error."""


class PriceLabsAuthError(PriceLabsError):
    """Invalid credentials or API access denied."""


class PriceLabsClient:
    """Uses the Home Assistant shared HTTP session."""

    def __init__(self, session: aiohttp.ClientSession, key: str) -> None:
        self._session = session
        self._key = key

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            async with self._session.request(
                method, f"{API_BASE}/{path}", headers={"X-API-Key": self._key},
                timeout=aiohttp.ClientTimeout(total=30), allow_redirects=False, **kwargs
            ) as response:
                if response.status in (401, 403):
                    raise PriceLabsAuthError(f"PriceLabs access denied ({response.status})")
                if response.status != 200:
                    raise PriceLabsError(f"PriceLabs request failed ({response.status})")
                return await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise PriceLabsError("PriceLabs connection or response error") from None

    async def listings(self) -> list[dict[str, Any]]:
        payload = await self._request("GET", "listings_minimal")
        if not isinstance(payload, dict) or not isinstance(payload.get("listings"), list):
            raise PriceLabsError("Invalid listing response")
        return [
            row for row in payload["listings"]
            if isinstance(row, dict) and row.get("listing_id") is not None and row.get("pms_name")
        ]

    async def reservations(self, listing_id: str, pms: str, start: date, end: date) -> list[dict[str, Any]]:
        """Paginate by check-in dates. End date is exclusive."""
        rows: list[dict[str, Any]] = []
        offset = 0
        limit = 100
        while True:
            payload = await self._request("GET", "reservation_data", params={
                "pms": pms, "listing_id": listing_id, "start_date": start.isoformat(),
                "end_date": end.isoformat(), "limit": limit, "offset": offset,
            })
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list) or not isinstance(payload.get("next_page"), bool):
                raise PriceLabsError("Invalid reservation response")
            page = payload["data"]
            if any(not isinstance(row, dict) for row in page):
                raise PriceLabsError("Invalid reservation row")
            rows.extend(page)
            if not payload["next_page"]:
                return rows
            if not page or offset >= 100000:
                raise PriceLabsError("Invalid reservation pagination")
            offset += limit

    async def prices(self, listing_id: str, pms: str, start: date, end: date) -> dict[str, Any]:
        payload = await self._request("POST", "listing_prices", json={"listings": [{
            "id": listing_id, "pms": pms, "dateFrom": start.isoformat(),
            "dateTo": end.isoformat(), "reason": False,
        }]})
        if isinstance(payload, list):
            for row in payload:
                if isinstance(row, dict) and str(row.get("id")) == listing_id and str(row.get("pms", "")).lower() == pms.lower() and isinstance(row.get("data"), list):
                    return row
        raise PriceLabsError("No pricing data for selected listing")
