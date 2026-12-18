"""Offline tests using synthetic data, without importing the HA runtime."""
import asyncio
from datetime import date, datetime, time
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

# Load the independent HTTP client and model module without importing HA setup.
package = types.ModuleType("custom_components.pricelabs")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "pricelabs")]
sys.modules[package.__name__] = package

from custom_components.pricelabs.api import PriceLabsClient, PriceLabsAuthError, PriceLabsError
from custom_components.pricelabs.models import (
    Reservation, booked_reservations, calendar_description, find_reservations,
    money, parse_price, select_stays,
)


def row(**overrides):
    return {
        "listing_id": "test-listing", "reservation_id": "TESTPMS1",
        "channelConfirmationCode": "TESTOTA1",
        "booking_status": "booked", "check_in": "2026-04-12", "check_out": "2026-04-15",
        "rental_revenue": "480.00", "total_cost": "501.50", "cleaning_fees": 100,
        "ota_commission": "78.50", "guest_count": 3, "currency": "USD",
        **overrides,
    }


class ModelsTest(unittest.TestCase):
    def test_actual_revenue_not_recommendation(self):
        reservation = Reservation.from_api(row())
        self.assertEqual(reservation.nights, 3)
        self.assertEqual(reservation.adr, 160)
        self.assertEqual(reservation.as_dict()["rental_revenue"], 480)
        self.assertIsNone(reservation.host_payout)
        self.assertIn("Rental revenue: 480.00 USD", calendar_description(reservation))
        self.assertIn("Reservation ID: TESTPMS1", calendar_description(reservation))
        self.assertIn("Total cost (reported)", calendar_description(reservation))

    def test_unknown_and_zero_distinct(self):
        self.assertIsNone(money(None))
        self.assertIsNone(money("nan"))
        self.assertIsNone(money("not supplied"))
        self.assertEqual(money("0"), 0)
        reservation = Reservation.from_api(row(rental_revenue=None, cleaning_fees=0))
        self.assertIsNone(reservation.adr)
        self.assertIsNone(reservation.as_dict()["rental_revenue"])
        self.assertEqual(reservation.as_dict()["cleaning_fees"], 0)

    def test_cancelled_blocked_and_other_listings_excluded(self):
        rows = [row(), row(booking_status="cancelled"), row(reservation_id="BLOCKED",booking_status="blocked"),
                row(reservation_id="OTHER", listing_id="wrong"), row(reservation_id="VALID")]
        self.assertEqual([r.reservation_id for r in booked_reservations(rows,"test-listing")], ["VALID"])

    def test_bad_dates_rejected(self):
        with self.assertRaises(ValueError):
            Reservation.from_api(row(check_out="2026-04-11"))

    def test_exact_matching(self):
        reservations = booked_reservations([row()], "test-listing")
        self.assertEqual(len(find_reservations(reservations, "TESTPMS1")), 1)
        self.assertEqual(len(find_reservations(reservations, "TESTOTA1")), 1)
        self.assertEqual(find_reservations(reservations, "TEST"), [])
        self.assertEqual(len(find_reservations(reservations)), 1)

    def test_back_to_back_and_local_boundaries(self):
        tz = ZoneInfo("America/Los_Angeles")
        reservations = booked_reservations([
            row(),
            row(reservation_id="NEXT", check_in="2026-04-15", check_out="2026-04-17")
        ], "test-listing")
        def stays(day, hour):
            return select_stays(reservations, datetime(2026,4,day,hour,tzinfo=tz), tz, time(16), time(11))
        self.assertIsNone(stays(12,15)[0])
        self.assertEqual(stays(12,16)[0].reservation_id,"TESTPMS1")
        self.assertIsNone(stays(15,11)[0])
        self.assertEqual(stays(15,11)[1].reservation_id,"NEXT")
        self.assertEqual(stays(15,16)[0].reservation_id,"NEXT")
        self.assertIsNone(stays(17,11)[0])

    def test_overlapping_reservations_do_not_guess(self):
        reservations = booked_reservations([row(), row(reservation_id="DUP")], "test-listing")
        tz=ZoneInfo("UTC")
        current, _=select_stays(reservations,datetime(2026,4,13,tzinfo=tz),tz,time(16),time(11))
        self.assertIsNone(current)

    def test_daily_price_sentinels(self):
        price = parse_price({"date":"2026-04-12","price":"200","user_price":-1,"booked_price":"160","min_stay":"2"})
        self.assertEqual(price["recommended_rate"],200)
        self.assertEqual(price["booked_price"],160)
        self.assertIsNone(price["user_price"])
        self.assertEqual(price["min_stay"],2)


class Response:
    def __init__(self, body, status=200):
        self.body = body
        self.status = status
    async def __aenter__(self):
        return self
    async def __aexit__(self,*args):
        return False
    async def json(self):
        return self.body


class ClientTest(unittest.IsolatedAsyncioTestCase):
    async def test_api_contract_and_pagination(self):
        session = MagicMock()
        session.request.side_effect = [
            Response({"listings":[{"listing_id":"test-listing","pms_name":"airbnb"}]}),
            Response({"data":[row()], "next_page":True}),
            Response({"data":[row(reservation_id="PAGE2")], "next_page":False}),
            Response([{"id":"test-listing","pms":"airbnb","currency":"USD","data":[{"date":"2026-04-12","price":200}]}]),
        ]
        client = PriceLabsClient(session,"test-key")
        self.assertEqual((await client.listings())[0]["listing_id"],"test-listing")
        rows = await client.reservations("test-listing","airbnb",date(2026,4,1),date(2026,5,1))
        self.assertEqual(len(rows),2)
        self.assertEqual(session.request.call_args_list[2].kwargs["params"]["offset"],100)
        payload = await client.prices("test-listing","airbnb",date(2026,4,1),date(2026,5,1))
        self.assertEqual(payload["currency"],"USD")
        request = session.request.call_args_list[3]
        self.assertEqual(request.args[0],"POST")
        self.assertEqual(request.kwargs["json"]["listings"][0]["dateFrom"],"2026-04-01")
        self.assertEqual(request.kwargs["headers"]["X-API-Key"],"test-key")
        self.assertFalse(request.kwargs["allow_redirects"])

    async def test_bad_auth_and_malformed_payload(self):
        session=MagicMock()
        session.request.side_effect=[Response({},403),Response({"data":[]})]
        client=PriceLabsClient(session,"test-key")
        with self.assertRaises(PriceLabsAuthError):
            await client.listings()
        with self.assertRaises(PriceLabsError):
            await client.reservations("test-listing","airbnb",date(2026,4,1),date(2026,5,1))

if __name__ == "__main__":
    unittest.main()
