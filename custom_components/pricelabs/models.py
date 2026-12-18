"""Normalize PriceLabs data, without requiring Home Assistant."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo


def money(value: Any) -> Decimal | None:
    """Keep missing values distinct from zero; reject invalid numeric data."""
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def integer(value: Any) -> int | None:
    result = money(value)
    if result is None or result != result.to_integral_value() or result < 0:
        return None
    return int(result)


def number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def currency_code(value: Any) -> str | None:
    return value.upper() if isinstance(value, str) and len(value) == 3 and value.isalpha() else None


@dataclass(frozen=True)
class Reservation:
    """One PMS reservation; only non-personal booking and pricing fields."""

    reservation_id: str
    channel_confirmation_code: str | None
    check_in: date
    check_out: date
    status: str
    currency: str | None
    rental_revenue: Decimal | None
    total_cost: Decimal | None
    cleaning_fees: Decimal | None
    ota_commission: Decimal | None
    host_payout: Decimal | None
    guest_count: int | None
    booking_channel: str | None

    @classmethod
    def from_api(cls, row: dict[str, Any]) -> Reservation:
        raw_id = row.get("reservation_id")
        if raw_id is None or not str(raw_id).strip():
            raise ValueError("Missing reservation ID")
        start = date.fromisoformat(row["check_in"])
        end = date.fromisoformat(row["check_out"])
        if start >= end:
            raise ValueError("Invalid reservation dates")
        return cls(
            reservation_id=str(raw_id),
            channel_confirmation_code=str(row["channelConfirmationCode"]) if row.get("channelConfirmationCode") else None,
            check_in=start,
            check_out=end,
            status=str(row.get("booking_status", "")).lower().strip(),
            currency=currency_code(row.get("currency")),
            rental_revenue=money(row.get("rental_revenue")),
            total_cost=money(row.get("total_cost")),
            cleaning_fees=money(row.get("cleaning_fees")),
            ota_commission=money(row.get("ota_commission")),
            host_payout=money(row.get("host_payout")),
            guest_count=integer(row.get("guest_count")),
            booking_channel=str(row["booking_channel"]) if row.get("booking_channel") else None,
        )

    @property
    def nights(self) -> int:
        return (self.check_out - self.check_in).days

    @property
    def adr(self) -> Decimal | None:
        return self.rental_revenue / self.nights if self.rental_revenue is not None else None

    def bounds(self, tz: ZoneInfo, arrival: time, departure: time) -> tuple[datetime, datetime]:
        return datetime.combine(self.check_in, arrival, tz), datetime.combine(self.check_out, departure, tz)

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible financial fields and stable matching identifiers."""
        return {
            "reservation_id": self.reservation_id,
            "channel_confirmation_code": self.channel_confirmation_code,
            "check_in": self.check_in.isoformat(),
            "check_out": self.check_out.isoformat(),
            "booking_status": self.status,
            "currency": self.currency,
            "nights": self.nights,
            "rental_revenue": number(self.rental_revenue),
            "average_daily_rate": round(float(self.adr), 2) if self.adr is not None else None,
            "total_cost": number(self.total_cost),
            "cleaning_fees": number(self.cleaning_fees),
            "ota_commission": number(self.ota_commission),
            "host_payout": number(self.host_payout),
            "guest_count": self.guest_count,
            "booking_channel": self.booking_channel,
        }


def booked_reservations(rows: list[dict[str, Any]], listing_id: str) -> tuple[Reservation, ...]:
    """Return confirmed reservations only; a cancellation supersedes duplicates."""
    records: dict[str, Reservation] = {}
    cancelled: set[str] = set()
    for row in rows:
        if str(row.get("listing_id")) != listing_id:
            continue
        if str(row.get("booking_status", "")).strip().lower() in {"cancelled", "canceled"}:
            cancelled.add(str(row.get("reservation_id")))
            continue
        if str(row.get("booking_status", "")).strip().lower() != "booked":
            continue
        reservation = Reservation.from_api(row)
        records[reservation.reservation_id] = reservation
    return tuple(sorted(
        (r for key, r in records.items() if key not in cancelled),
        key=lambda r: (r.check_in, r.check_out, r.reservation_id),
    ))


def select_stays(reservations: tuple[Reservation, ...], now: datetime, tz: ZoneInfo, arrival: time, departure: time) -> tuple[Reservation | None, Reservation | None]:
    """Pick current and next scheduled stays; do not guess on overlapping stays."""
    current: list[Reservation] = []
    upcoming: list[tuple[datetime, Reservation]] = []
    for reservation in reservations:
        start, end = reservation.bounds(tz, arrival, departure)
        if start <= now < end:
            current.append(reservation)
        elif start > now:
            upcoming.append((start, reservation))
    upcoming.sort(key=lambda item: item[0])
    future = upcoming[0][1] if upcoming and (len(upcoming) == 1 or upcoming[0][0] != upcoming[1][0]) else None
    return current[0] if len(current) == 1 else None, future


def find_reservations(reservations: tuple[Reservation, ...], reservation_id: str | None = None) -> list[dict[str, Any]]:
    """Exact-match either the PMS ID or the channel confirmation code."""
    return [
        r.as_dict()
        for r in reservations
        if reservation_id is None or reservation_id in (r.reservation_id, r.channel_confirmation_code)
    ]


def calendar_description(reservation: Reservation) -> str:
    fields = reservation.as_dict()
    labels = (
        ("reservation_id", "Reservation ID"),
        ("channel_confirmation_code", "Channel confirmation code"),
        ("nights", "Nights"),
        ("rental_revenue", "Rental revenue"),
        ("average_daily_rate", "Average nightly rate"),
        ("cleaning_fees", "Cleaning fee"),
        ("ota_commission", "OTA commission"),
        ("host_payout", "Host payout (reported)"),
        ("total_cost", "Total cost (reported)"),
        ("guest_count", "Guest count"),
        ("booking_channel", "Booking channel"),
    )
    monetary = {"rental_revenue", "average_daily_rate", "cleaning_fees", "ota_commission", "host_payout", "total_cost"}
    parts = []
    for key, label in labels:
        value = fields[key]
        if value is not None:
            text = f"{value:,.2f} {reservation.currency or '(currency unknown)'}" if key in monetary else str(value)
            parts.append(f"{label}: {text}")
    return "\n".join(parts)


def parse_price(row: dict[str, Any]) -> dict[str, Any]:
    """A daily recommendation is not realized booking revenue."""
    def price(key: str) -> float | None:
        value = money(row.get(key))
        return number(value) if value is not None and value >= 0 else None
    return {
        "date": date.fromisoformat(row["date"]).isoformat(),
        "recommended_rate": price("price"),
        "user_price": price("user_price"),
        "booked_price": price("booked_price"),
        "min_stay": integer(row.get("min_stay")),
        "booking_status": row.get("booking_status"),
    }
