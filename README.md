# PriceLabs for Home Assistant

An unofficial, read-only custom integration for the [PriceLabs Customer API](https://developers.pricelabs.co/customer-api/api-reference/overview). Display your rental reservations, actual booked rental revenue, and recommended nightly pricing in Home Assistant. Supports any PriceLabs-connected channel/PMS that supplies reservation data, with a separate configuration entry for each listing.

[![Open your Home Assistant instance and add PriceLabs as a custom integration repository](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=brianoncode&repository=ha-pricelabs&category=integration)

**Status: initial 0.1.0 development release.** The API contract and parsing are covered by unit tests; live Home Assistant testing is required before relying on it in production.

> [!NOTE]
> **AI-generated project:** The initial implementation, tests, and documentation were written by OpenAI's ChatGPT under the repository owner's direction. This project is experimental; please review the code and validate it in your own environment before relying on it.

## Installation

1. In PriceLabs Account Settings → API Details, enable the Customer API and obtain a key. [API access](https://help.pricelabs.co/portal/en/kb/articles/pricelabs-api) may incur a per-listing monthly charge. The built-in ChatGPT connection is not an API key.
2. Click the Home Assistant badge above to open this repository in Marketplace/HACS, or manually add it as a **custom repository**, category **Integration**: `https://github.com/brianoncode/ha-pricelabs`. Install PriceLabs and restart Home Assistant. Alternatively, copy `custom_components/pricelabs` into your HA configuration directory and restart.
3. From Settings → Devices & services → Add integration, choose **PriceLabs**.
4. Enter the Customer API key and select a listing. Set its IANA time zone (e.g. `America/Los_Angeles`) and scheduled check-in/checkout times (24-hour HH:MM). The default is 16:00/11:00. Enable or disable the optional 90-day pricing forecast.
5. Repeat for additional listings. Use the integration's Reconfigure menu to change schedule settings or disable price forecasts later.

Keep the API key private. Setup does not request or store guest names, phone numbers or addresses. The integration sends no data to third-party services other than PriceLabs and does not modify the originating booking calendar, prices, availability, or reservation records.

## Entities

Home Assistant creates a device per listing; the exact entity IDs depend on the device/entity name and Home Assistant's registry. Each listing has:

| Entity | Meaning |
| --- | --- |
| Calendar: Reservations | Confirmed stays, timed using configured check-in/checkout, with reservation ID and actual imported rental revenue in each event. |
| Sensor: Current reservation revenue | Entire scheduled current stay's rental revenue. Unknown when there is no unambiguous current booking or the revenue isn't supplied. |
| Sensor: Next reservation revenue | Entire next scheduled reservation's rental revenue. |
| Sensor: Recommended nightly rate | Today's PriceLabs recommendation, with optional 90-day `daily_rates` forecast attribute. Not booked revenue. |

Revenue sensors expose structured attributes: reservation ID, channel confirmation code (when provided), arrival/departure dates, nights, currency, imported rental revenue, average daily rate, cleaning fees, OTA commission, source-reported total cost, source-reported host payout (when provided), guest count, and booking channel. Missing amounts are not substituted with zero. Cancellation/blocked dates are excluded. The calendar's event UID is the reservation ID; the same ID is present in its description.

**Financial semantics:** Rental revenue comes directly from PriceLabs' imported `rental_revenue`, not the recommended rate or a calculated future price. ADR is reservation rental revenue divided by nights; it is not a per-night price breakdown. `total_cost` and `host_payout` are separate API fields and their availability/meaning varies by PMS. The integration never assumes that `total_cost` is a final payout. Reconcile against the channel's actual payout report before using this information for accounting. Currency is not converted.

## Booking calendar and dashboard

Use the reservation calendar directly in a Home Assistant calendar card. Its events include the imported rental revenue in the event title, and additional financial fields in the description.

Example (replace entity IDs with yours):

```yaml
type: calendar
entities:
  - calendar.example_listing_reservations
initial_view: dayGridMonth
```

Use the current and next revenue sensors in any dashboard entity/tile card. Additional fields such as `average_daily_rate` can be surfaced through template sensors or a Markdown card.

For an existing read-only Airbnb iCal/other PMS calendar, preserve that calendar as the scheduling source. The integration offers a structured read-only action to look up a booking's financial data by exact ID. This works even when effective check-in times are overridden in another automation. If the PMS provides both a reservation ID and a channel confirmation code, either can be matched exactly.

```yaml
action: pricelabs.get_reservations
data:
  listing_id: "example-listing-id"
  pms: airbnb
  reservation_id: "EXAMPLE-RESERVATION"
response_variable: booking_data
```

The response contains `listing_id`, `pms`, `updated_at` and `reservations` (a list of matching financial records). Omit `reservation_id` to retrieve all cached confirmed bookings for the selected listing. Treat zero matches or multiple matches as unknown; never attribute an unrelated stay's revenue. Airbnb's iCal description typically contains a reservation URL whose last path segment is the confirmation code. Extract that ID and use it in the action; do not copy guest contact fields. For channels where no shared ID exists, use the standalone PriceLabs calendar rather than guessing.

## Refresh and limitations

- Polls PriceLabs every two hours, uses local minute-boundary updates for current/next scheduled stays, and uses the Home Assistant shared asynchronous HTTP session.
- Fetches reservations by check-in dates for a rolling year of history and year of future bookings. Events outside the window are not returned. Pricing forecast is 90 days.
- A failed reservation refresh makes revenue and calendar entities unavailable. Pricing endpoint failures do not make reservations unavailable.
- The calendar represents the Property Management System's reported bookings, not actual arrival, private occupancy, or a replacement for existing check-in/checkout automations. It cannot edit external iCal feeds.
- Reservations depend on the connected PMS supplying Portfolio Analytics data; some channels provide incomplete financial fields or no bookings.
- The service uses the current in-memory snapshot. There is no persistent booking archive; restart re-fetches the API. This is a read-only dashboard integration, not an accounting ledger.
- The source implements the published [reservation endpoint](https://developers.pricelabs.co/customer-api/api-reference/customer-api/reservations/get-reservations) and [prices endpoint](https://developers.pricelabs.co/customer-api/api-reference/customer-api/prices/for-listings).

## Development

Run the API and model unit tests (Python 3.12+; aiohttp required):

```bash
python -m pip install aiohttp
python -m unittest discover -s tests -v
python -m compileall -q custom_components
```

Tests use fabricated listings/IDs and no live API credentials. Contributions and issues are welcome. Do not include credentials, real reservation codes, guest information or real financial data in issues/tests.

This project is independent of PriceLabs and Home Assistant. The integration code is licensed under MIT.

### Branding

The PriceLabs icon and wordmark bundled in `custom_components/pricelabs/brand/` are from the [official PriceLabs website](https://hello.pricelabs.co/press/) and are used solely to identify the service this integration connects to. These assets and their associated trademarks remain the property of their respective owners and are not covered by this project's MIT license. Their use does not imply affiliation, sponsorship, or endorsement.

Home Assistant 2026.3 or later can display these bundled brand images automatically.
