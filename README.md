# Fuel Compare — Home Assistant Custom Integration

<a href="https://github.com/italo-lombardi/Home-Assistant-FuelCompare/releases"><img src="https://img.shields.io/github/v/release/italo-lombardi/Home-Assistant-FuelCompare" alt="GitHub Release"></a>
<a href="https://www.home-assistant.io/integrations/#marketplace"><img src="https://img.shields.io/badge/Marketplace-Integration-41BDF5.svg" alt="Home Assistant Marketplace"></a>
<a href="https://github.com/italo-lombardi/Home-Assistant-FuelCompare"><img src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fanalytics.home-assistant.io%2Fcustom_integrations.json&query=%24.fuelcompare_ie.total&label=installs&color=41BDF5" alt="HACS Installs"></a>
<a href="https://www.home-assistant.io/"><img src="https://img.shields.io/badge/Home%20Assistant-2024.1%2B-blue.svg" alt="Home Assistant"></a>
<a href="https://github.com/italo-lombardi/Home-Assistant-FuelCompare/blob/main/LICENSE"><img src="https://img.shields.io/github/license/italo-lombardi/Home-Assistant-FuelCompare?logo=gnu&logoColor=white" alt="License"></a>
<img src="https://img.shields.io/badge/coverage-100%25-brightgreen" alt="Test Coverage">
[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-ffdd00?style=flat&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/italolombardi)
[![PayPal](https://img.shields.io/badge/PayPal-00457C?style=flat&logo=paypal&logoColor=white)](https://paypal.me/ItaloLombardi)

[![Open in Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=italo-lombardi&repository=Home-Assistant-FuelCompare&category=integration)
[![Add to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=fuelcompare_ie)

> ⚠️ **Early multi-country release — testers welcome.** 27 providers are verified in Home Assistant against live upstream data (✅ Tested), 9 are smoke-tested against live upstreams from a dev install (🤖 Smoke-tested), and 11 are currently disabled because their upstream is broken (4) or requires an API key the project lacks (7: Fuel Prices QLD, Tankerkoenig, Drivstoffpriser, **SAFPIS SA**, **Opinet (South Korea)**, **mBenzin.cz**, **CNE (Chile)**) (⚠️ Disabled). The former fuelcompare.ie provider was removed after its site shut down on 30 June 2026 — switch affected entries to FuelFinder.ie. **If you hold a subscriber token / API key for any key-gated provider and can test it, please [open a GitHub issue](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues) or discussion — disabled providers are hidden in setup, so I'll enable it in a beta release for you to try.** See the [status legend](#supported-data-sources) below. Please install, try it out, and open an issue for any bug, missing data point, or improvement idea.

> **Disclaimer:** This is an independent, unofficial custom integration. It is not affiliated with, endorsed by, or connected to any of the data providers it accesses. All provider names, websites, and trademarks are the property of their respective owners. This project reads publicly available data for personal, non-commercial use only.

> 🇮🇪 **fuelcompare.ie users — the upstream site was shut down on 30 June 2026 and is no longer reachable.** The `ie_fuelcompare` provider is now disabled and existing entries will surface an error-severity repairs issue in Home Assistant. Please delete affected entries and re-add them using **FuelFinder.ie** instead.

---

## What this is

A [Home Assistant](https://www.home-assistant.io/) custom integration that tracks live fuel prices and station information from 47 providers across 36 countries (plus an EU-wide regional source). Each station you configure creates a set of sensors covering prices, opening hours, location, and real-time open/closed status.

Each provider refreshes at the cadence its source publishes — from every 15 minutes to daily (most hourly or daily; Servo Saver VIC daily, as its data is published with a 24-hour delay), and every 6 hours for the EC Weekly Oil Bulletin (published weekly) — via Home Assistant's `DataUpdateCoordinator`. Most providers require no API key.

---

## Supported Data Sources

47 providers across 36 countries (plus EU). Select a country in the config flow to see available providers.

| Provider | Country | Key Fuel Types | Lookup | Requires API Key | Status |
|----------|---------|----------------|--------|------------------|--------|
| Albania National Average (cargopedia.net) | 🇦🇱 Albania | Unleaded, Diesel, LPG | Country picker | — | ✅ Tested |
| Govern d'Andorra | 🇦🇩 Andorra | Unleaded, Premium, Diesel, Kerosene | Pick from list | — | ✅ Tested |
| Fuel Prices QLD (Australia) | 🇦🇺 Australia | Unleaded, Diesel, E10, E85, LPG, Premium, Premium 98 | Location + picker | 🔑 | ⚠️ Disabled (untested, API key required) |
| FuelCheck NSW (Australia) | 🇦🇺 Australia | Unleaded, Diesel, E10, E85, LPG, Premium, Premium 98 | Location + picker | — | ✅ Tested |
| FuelWatch (Australia WA) | 🇦🇺 Australia | Unleaded, Diesel, LPG, Premium, Premium 98, Opening Hours | Location + picker | — | ✅ Tested |
| Servo Saver VIC (Australia) | 🇦🇺 Australia | Unleaded, Diesel, E10, E85, LPG, Premium, Premium 98, Opening Hours | Location + picker | 🔑 ([how to get it](#servo-saver-vic-api-key)) | ✅ Tested |
| SAFPIS (Australia — SA) | 🇦🇺 Australia | Unleaded, Diesel, E10, E85, LPG, Premium, Premium 98 | Location + picker | 🔑 | ⚠️ Disabled (API key required — testers welcome) |
| e-control (Austria) | 🇦🇹 Austria | Unleaded, Diesel, CNG | Location + picker | — | ✅ Tested |
| Carbu.com (Belgium) | 🇧🇪 Belgium | Unleaded, Premium, Diesel, LPG, CNG | Location + picker | — | ✅ Tested |
| Heating oil max price (Belgium) | 🇧🇪 Belgium | Kerosene (heating oil) | National | — | ✅ Tested |
| cijenegoriva.ba (Bosnia and Herzegovina) | 🇧🇦 Bosnia & Herzegovina | Diesel, LPG | Location + picker | — | ⚠️ Disabled (upstream unavailable) |
| Régie de l'énergie (Canada — QC) | 🇨🇦 Canada | Unleaded, Diesel, Premium | Location + picker | — | ✅ Tested |
| CNE Bencina en Línea (Chile) | 🇨🇱 Chile | Unleaded (93), Gasolina 95, Premium (97), Diesel | Location + picker | 🔑 ([how to get it](#cne-chile-api-key)) | ⚠️ Disabled (API key required — testers welcome) |
| Copec station feed (Chile) | 🇨🇱 Chile | Unleaded (93), Gasolina 95, Premium (97), Diesel, Kerosene, AdBlue | Location + picker | — | 🤖 Smoke-tested |
| MINGOR (Croatia) | 🇭🇷 Croatia | Unleaded, Diesel, LPG | County picker → station | — | ✅ Tested |
| MF ČR Price Caps (Czech Republic) | 🇨🇿 Czech Republic | Unleaded, Diesel | Country picker | — | 🤖 Smoke-tested |
| mBenzin.cz (Czech Republic) | 🇨🇿 Czech Republic | Unleaded, Premium, Diesel, Diesel Plus, LPG, CNG, AdBlue | Location + picker | 🔑 | ⚠️ Disabled (API key required — testers welcome) |
| FuelFinder (Denmark) | 🇩🇰 Denmark | Unleaded, Diesel, Premium | Location + picker | — | ⚠️ Disabled (upstream unavailable) |
| EC Weekly Oil Bulletin (EU) | 🇪🇺 European Union | Unleaded, Diesel, LPG, Kerosene | Country picker | — | ✅ Tested |
| Statistics Finland — National Average | 🇫🇮 Finland | E10, Diesel, Premium Diesel (renewable), Kerosene (light fuel oil) | Location + picker | — | 🤖 Smoke-tested |
| Prix Carburants (France) | 🇫🇷 France | Unleaded, Diesel, E10, E85, LPG | Location + picker | — | ✅ Tested |
| Tankerkoenig (Germany) | 🇩🇪 Germany | Unleaded, Diesel, E10 | Location + picker (API key required) | 🔑 | ⚠️ Disabled (untested, API key required) |
| Greek Ministry of Energy | 🇬🇷 Greece | Unleaded, Diesel, Premium, LPG | Location + picker | — | ✅ Tested |
| Gasvaktin (Iceland) | 🇮🇸 Iceland | Unleaded, Diesel | Location + picker | — | ✅ Tested |
| FuelFinder.ie | 🇮🇪 Ireland | Diesel, Petrol, Kerosene, CNG | County picker → station | — | ✅ Tested |
| fuelcompare.ie | 🇮🇪 Ireland | Unleaded, Diesel | Numeric station ID | — | ⚠️ Disabled (site shut down on 30 June 2026 — use FuelFinder.ie) |
| pumps.ie | 🇮🇪 Ireland | Unleaded, Diesel, Petrol | Location + picker | — | ⚠️ Disabled (domain stopped resolving, December 2026) |
| MIMIT/MASE (Italy) | 🇮🇹 Italy | Unleaded, Diesel, LPG, CNG, Premium, Premium Diesel, Servito, every other product by name | Location + picker | — | ✅ Tested |
| Saurida (Lithuania) | 🇱🇹 Lithuania | Unleaded, Diesel, Premium, LPG | Location + picker | — | ✅ Tested |
| carbu.com Luxembourg | 🇱🇺 Luxembourg | Unleaded, Premium, Diesel, LPG, CNG | Location + picker | — | 🤖 Smoke-tested |
| petrol.lu official max prices | 🇱🇺 Luxembourg | Unleaded, Premium, Diesel, Kerosene | Country picker | — | 🤖 Smoke-tested |
| data.gov.my (Malaysia, MOF) | 🇲🇾 Malaysia | Unleaded (RON95), Premium (RON97), Diesel | Pick from list | — | 🤖 Smoke-tested |
| Malta | 🇲🇹 Malta | Unleaded, Diesel, LPG, Kerosene | Country picker | — | ✅ Tested |
| CRE (Mexico) | 🇲🇽 Mexico | Unleaded, Premium, Diesel | Location + picker | — | ✅ Tested |
| ANRE (Moldova) | 🇲🇩 Moldova | Unleaded, Diesel | Country picker | — | ✅ Tested |
| Min. of Energy (Montenegro) | 🇲🇪 Montenegro | Unleaded, Diesel, Kerosene | Country picker | — | 🤖 Smoke-tested |
| Netherlands (ANWB) | 🇳🇱 Netherlands | Unleaded, Diesel, LPG, Kerosene | Country picker | — | ✅ Tested |
| PompWijzer (Netherlands) | 🇳🇱 Netherlands | Unleaded, Premium, Diesel | Location + picker | — | ✅ Tested |
| Drivstoffpriser (Norway) | 🇳🇴 Norway | Unleaded, Diesel, Premium | Location + picker | 🔑 | ⚠️ Disabled (untested, API key required) |
| ORLEN Wholesale (Poland) | 🇵🇱 Poland | Unleaded, Diesel, E85, LPG, Kerosene | Country picker | — | ✅ Tested |
| DGEG (Portugal) | 🇵🇹 Portugal | Unleaded, Diesel, LPG | Location + picker | — | 🤖 Smoke-tested |
| Monitorul Prețurilor (Romania) | 🇷🇴 Romania | Unleaded, Premium, Diesel, Premium diesel, LPG | Locality + picker | — | ✅ Tested |
| goriva.si (Slovenia) | 🇸🇮 Slovenia | Unleaded, Diesel, Premium, LPG | Location + picker | — | ✅ Tested |
| Opinet (South Korea) | 🇰🇷 South Korea | Unleaded, Premium, Diesel, Kerosene, LPG | National average | 🔑 | ⚠️ Disabled (API key required — testers welcome) |
| MINETUR (Spain) | 🇪🇸 Spain | Unleaded, Diesel, Premium, LPG | Location + picker | — | ⚠️ Disabled (upstream unavailable) |
| Bensinpriser.nu (Sweden) | 🇸🇪 Sweden | Unleaded, Diesel, E85 | Location + picker | — | 🤖 Smoke-tested |
| TCS Benzinpreis-Radar (Switzerland) | 🇨🇭 Switzerland | Unleaded, Diesel, Premium | Location + picker | — | ✅ Tested |
| Fuel Finder (UK) | 🇬🇧 United Kingdom | Unleaded, Diesel, Premium, Opening Hours | Location + picker | — | ✅ Tested |

**Status legend:**
- ✅ **Tested** — running in Home Assistant with live upstream data, and verified correct: either on a production install over multiple polls, or with prices, fuel mapping and units checked station-by-station against the upstream source.
- 🤖 **Smoke-tested** — deployed in a dev Home Assistant; `async_list_stations` and `async_fetch` returned populated sensors (`fetch_problem` = off, fuel prices live). Not yet long-running tested.
- ⚠️ **Disabled** — provider is currently failing against its upstream (empty list, HTTP 4xx/5xx, or stale cache without refresh) **or** requires an API key the project does not have. Hidden from the config flow so new entries cannot be created. Existing entries continue loading from cache. Will be re-enabled once the upstream contract is fixed or a tester confirms the API-key flow works.

**Requires API Key:** 🔑 = key required (free registration usually). — = no key, public endpoint.

> **Disabled provider for your country?** If you have an API key, want to volunteer testing time, or already verified one of these against your real upstream — please [open a GitHub issue](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues/new) and I will re-enable it. Most disabled rows are one polling round of confirmation away from going green.

**Data attribution:** Malaysia prices are from the Ministry of Finance Malaysia via [data.gov.my](https://data.gov.my/data-catalogue/fuelprice) (CC BY 4.0). Chile prices in the CNE provider are from the Comisión Nacional de Energía via [api.cne.cl](https://api.cne.cl) (Bencina en Línea); the Copec provider reads the station list Copec S.A. publishes for its station locator.

---

## Installation

### Via the Marketplace (recommended)

Fuel Compare is in the official Home Assistant Marketplace — no need to add a repository URL.

1. Open **Settings → Marketplace** in Home Assistant.
2. Search for **Fuel Compare** and install it.
3. Restart Home Assistant.

> On Home Assistant older than 2026.11 (no built-in Marketplace), install via HACS instead — search for **Fuel Compare** in HACS; it is a default repository, so no custom-repository URL is needed.

### Manual

1. Copy the `custom_components/fuelcompare_ie` folder into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

---

## Configuration

1. Go to **Settings → Devices & Services → Add Integration** and search for **Fuel Compare**.
2. Select your **country**.
3. Select the **data source** (if multiple providers exist for your country).
4. Follow the provider steps:
   - **Location-based providers** — enter coordinates and radius; a station picker shows nearby stations sorted cheapest-first.
   - **County/region providers** — select a region, then pick a station from the list.
   - **Station ID providers** — enter the station ID from the provider's website URL.
5. Confirm or edit the suggested station name.

Each config entry is independent — you can track stations from multiple countries simultaneously.

### Servo Saver VIC API key

Servo Saver VIC (Australia — Victoria) needs a free **API Consumer ID** issued by Service Victoria. It is not self-service — the request is reviewed by hand:

1. Apply on the official form: [Apply for Servo Saver Public API](https://www.service.vic.gov.au/find-services/transport-and-driving/servo-saver/help-centre/servo-saver-public-api/apply-for-servo-saver-public-api) (overview: [Servo Saver Public API](https://www.service.vic.gov.au/find-services/transport-and-driving/servo-saver/help-centre/servo-saver-public-api)). Anyone can apply; it is free. **Not** developer.vic.gov.au — that portal has no fuel API.
2. Wait for approval — Service Victoria says up to **14 days** (longer under high demand). They email you the Consumer ID and the API documentation.
3. In Fuel Compare, pick **Australia → Servo Saver VIC** and paste the Consumer ID when asked for the API key.

If the ID is rejected (HTTP 403 in the log) after it was issued, contact `fuel.program@service.vic.gov.au`. The key is personal — the terms forbid sharing it.

Good to know:
- **Prices are 24 hours behind** by design (Service Victoria publishes the data with a 24-hour delay), so *Price Last Updated* typically reads "yesterday". The integration polls once a day.
- **Attribution:** fuel price data for Victoria is provided by **Service Victoria** (© State of Victoria, CC BY 4.0), under the [Servo Saver Public API Terms and Acceptable Use Policy](https://www.service.vic.gov.au/find-services/transport-and-driving/servo-saver/help-centre/servo-saver-public-api/terms-and-acceptable-use-policy).

### CNE Chile API key

The CNE provider (Chile, official Comisión Nacional de Energía data) needs a free account. It is disabled until a tester confirms it works — see the call-out above.

1. Register at [api.cne.cl/register](https://api.cne.cl/register).
2. In Fuel Compare, pick **Chile → CNE Bencina en Línea** and, in the API key field, enter either:
   - `email:password` of your CNE account (everything after the first `:` is the password). The integration logs in and renews the token by itself — recommended; or
   - a bearer token you got from the CNE login yourself. When it expires the entry reports a fetch problem; paste a new token in the entry's options.

Credentials are stored in the entry's options like any other API key and are never written to the log.

Fuel grades (both Chilean providers): 93 → Unleaded, 97 → Premium Unleaded, Diesel → Diesel, and 95 gets its own **Gasolina 95** sensor. 95 is not put in Premium Unleaded 98, which would mislabel it. CNE: the attended-service price is used; the self-service price only fills in when a station has no attended price. Prices are whole pesos per litre; LPG/CNG (charged per m³) are not shown.

---

## Entities created

The exact set of entities depends on what data the provider exposes. All providers create at least the sensors below; richer providers add extras (location, opening hours, price confidence, facilities, etc.).

![Sensors screenshot](assets/sensors.png)

### Core entities (all providers)

| Entity | Description |
|--------|-------------|
| `sensor.<name>_<fuel_type>` | Fuel price in the provider's currency (e.g. `_diesel`, `_unleaded`) |
| `sensor.<name>_station_name` | Full station name |
| `sensor.<name>_brand` | Chain / brand name |
| `sensor.<name>_price_last_updated` | Timestamp of the last price update on the source site |
| `sensor.<name>_last_successful_fetch` | Timestamp of the last successful poll by this integration |
| `binary_sensor.<name>_is_open` | `on` = open now, `off` = closed |
| `binary_sensor.<name>_data_fetch_problem` | `on` = last poll failed, `off` = healthy |

### Optional entities (provider-dependent)

| Entity | Description |
|--------|-------------|
| `sensor.<name>_county` | County or region |
| `sensor.<name>_working_hours` | Today's opening hours |
| `sensor.<name>_opening_hours` | Full OSM opening hours string |
| `sensor.<name>_location` | `"{lat},{lng}"` coordinates |
| `sensor.<name>_price_confidence` | Freshness tier (`fresh` / `likely` / `outdated`) |
| `binary_sensor.<name>_has_price` | `on` = at least one community price exists |
| `sensor.<name>_accessibility` | Accessibility facilities |
| `sensor.<name>_offerings` | Station offerings (car wash, etc.) |
| `sensor.<name>_amenities` | Amenities (toilets, etc.) |
| `sensor.<name>_payments` | Accepted payment methods |

`last_successful_fetch` reflects **this integration's poll cadence**. `price_last_updated` reflects when the **source site** last recorded a price change. Use the former to detect integration outages; use the latter to see how fresh the source data is.

---

## Automations

The integration fires a **fuel price changed** event whenever a tracked price
moves between updates. The **recommended** way to react to it is the named
automation trigger — pick it in the automation editor's *Triggers* tab (no YAML
needed), optionally scoped to one station:

```yaml
triggers:
  - trigger: fuelcompare_ie.price_changed
    # optional — limit to one configured station; omit to fire for any:
    # config_entry_id: <your Fuel Compare station>
conditions:
  - condition: template
    value_template: "{{ trigger.event.data.fuel_type == 'diesel' }}"
actions:
  - action: notify.mobile_app
    data:
      message: >
        {{ trigger.event.data.station_name }} diesel:
        {{ trigger.event.data.old_price }} → {{ trigger.event.data.new_price }}
```

The event payload carries `station_id`, `station_name`, `fuel_type`,
`old_price`, and `new_price`.

Equivalent (older) form, watching the raw event — still supported, but the
named trigger above is preferred:

```yaml
triggers:
  - trigger: event
    event_type: fuelcompare_ie_price_changed
```

> The named trigger needs Home Assistant **2025.11** or newer (it uses HA's
> trigger platform); the raw-event form works on any version.

---

## Dashboard card

The integration bundles an optional **Fuel Compare Card** — a fancy price board
for one configured station. It auto-registers as a Lovelace resource on setup
(no manual resource step needed in storage-mode dashboards).

Add it from the dashboard's **Add Card** picker ("Fuel Compare Card"), or in
YAML:

```yaml
type: custom:fuelcompare-card
device: <your Fuel Compare station device>
# optional:
title: Local Shell
show_movement: true      # up/down/flat price-change arrows (default on)
show_history: true       # 7-day price sparkline (default on)
show_status: true        # open/closed pill (default on)
details_expanded: false  # start with "More info" open (default off)
```

The visual editor always offers every option. Some depend on what the
station's provider supplies — movement and history need price sensors, the
open/closed pill needs opening hours — so an option can have no effect for a
given provider; the editor says so.

The card shows a tile per fuel the station reports, with the price in the
provider's currency, a colour-coded movement arrow (down = cheaper = green),
a "stale" badge when the source hasn't refreshed recently, the station brand,
and an open/closed pill. Pick the station in the visual editor — the device
selector is filtered to Fuel Compare stations.

Each price tile is clickable — it opens Home Assistant's more-info dialog for
that fuel sensor. When the station exposes extra details (address, phone,
website, opening hours, today's working hours, facilities, price confidence, …),
a collapsible **More info** section appears below the tiles (collapsed by
default) with a tidy table and facility chips — only the fields the station
actually provides. Rows are matched by each entity's translation key, so they
keep working after you rename an entity.

---

## Behaviour during fetch failures

A failure never blanks a value that was already known. The same rules apply to every provider:

| What failed | What you see |
|---|---|
| The whole poll (source down, timeout, HTTP error) | Every entity keeps its last value. `Data Fetch Problem` turns on. |
| Part of a poll (one fuel's request, a station-details lookup) | The missing field keeps its last value: **prices for up to 5 poll intervals**, other fields (phone, website, amenities, brand, …) until the source sends a new value. |
| A Home Assistant restart | Held values and the last successful fetch time are restored. If the first poll after the restart fails, partly or entirely, entities still show their last values and `Data Fetch Problem` turns on. |

A price that stays missing for more than 5 poll intervals goes `unavailable`: the source has most likely stopped listing that fuel. The source can't tell the integration *why* a value is missing, so a fuel a station really stopped selling also takes up to 5 polls to disappear.

To detect failures, monitor:

- `binary_sensor.<name>_data_fetch_problem` — flips to `on` immediately when a poll fails.
- `sensor.<name>_last_successful_fetch` — compare against `now()` to alert after a threshold (e.g. 6 hours).

Example automation:

```yaml
- alias: "Fuel Compare integration unhealthy"
  trigger:
    - platform: state
      entity_id: binary_sensor.my_station_data_fetch_problem
      to: "on"
      for: "01:00:00"
  action:
    - service: notify.mobile_app
      data:
        message: >
          Fuel Compare hasn't fetched successfully for over an hour.
          Last success: {{ state_attr('binary_sensor.my_station_data_fetch_problem',
          'last_successful_fetch') }}.
```

---

## Requirements

- Home Assistant 2024.1.0 or newer
- Internet access from the Home Assistant host

## Supported languages

41 translations: Albanian, Basque, Bosnian, Bulgarian, Catalan, Chinese (Simplified), Chinese (Traditional), Croatian, Czech, Danish, Dutch, English, Estonian, Finnish, French, Galician, German, Greek, Hungarian, Icelandic, Irish, Italian, Japanese, Korean, Latvian, Lithuanian, Luxembourgish, Norwegian Bokmål, Norwegian Nynorsk, Polish, Portuguese, Romanian, Russian, Serbian, Slovak, Slovenian, Spanish, Swedish, Turkish, Ukrainian, Welsh.

## Sibling integrations

Other Home Assistant custom integrations by the same author:

| Integration | What it does |
|-------------|-------------|
| [Entity Guard](https://github.com/italo-lombardi/Home-Assistant-EntityGuard) | Enforce desired entity states via declarative rules — replaces N hand-written auto-off / auto-lock automations with built-in cooldowns, rate limiting, and a custom dashboard card. |
| [Entity Availability](https://github.com/italo-lombardi/Home-Assistant-EntityAvailability) | Monitor entity availability across groups — tracks offline entities, uptime percentages, battery health, and degraded states with a custom dashboard card. |
| [Entity Distance](https://github.com/italo-lombardi/Home-Assistant-EntityDistance) | Track distance between people, devices, and zones — direction of travel, closing speed, ETA, proximity detection, and today's time together, all from a single config entry. |
| [Entity State Tracker](https://github.com/italo-lombardi/Home-Assistant-EntityStateTracker) | Tracks time-in-state and transitions across time frames — per-state breakdowns and compliance scoring, with a custom card |
| [WashWise](https://github.com/italo-lombardi/Home-Assistant-WashWise) | Decide whether to wash your car, bike, or solar panels — or skip garden irrigation — based on the weather forecast. Produces a verdict, 0–100 score, blocking reason, and per-day breakdown with a custom Lovelace card. |
| [DashSnap](https://github.com/italo-lombardi/DashSnap) | Record or screenshot any web page via headless Chromium — HA dashboards, Grafana, public pages. Available as a Home Assistant Add-on or standalone Docker container. |
| [DashSnap Integration](https://github.com/italo-lombardi/DashSnap-Integration) | Trigger DashSnap recordings and screenshots from HA automations and scripts. |

## License

GPL-3.0 — see [LICENSE](LICENSE).

## Issues & contributions

Bug reports and pull requests are welcome at [italo-lombardi/Home-Assistant-FuelCompare](https://github.com/italo-lombardi/Home-Assistant-FuelCompare/issues).
