# Fuel Compare for Home Assistant

Live fuel prices from 44 providers across 34 countries (plus EU) — Ireland, UK, Germany, France, Italy, Australia, Mexico, and more — straight into your Home Assistant dashboard. Covers unleaded, diesel, E10, LPG, and premium grades where available. No YAML required.

![Sensors](assets/sensors.png)

## Features

- Opening hours, station name, brand, address, coordinates, and facility sensors per station
- `data_fetch_problem` binary sensor and `last_successful_fetch` timestamp sensor for automations
- Stale-retention: entities keep their last known value through transient outages
- Price-movement attributes, a `price_changed` automation trigger, and a dashboard card (`custom:fuelcompare-card`)
- Station picker in config flow for location-based providers
- Prices in each provider's local currency
- Translated into 41 languages

## Setup

1. Install via HACS
2. Go to **Settings → Devices & Services → Add Integration**
3. Search for **Fuel Compare**
4. Select your country and data source
5. For location-based providers: enter coordinates and radius, then pick a station from the list
6. For Ireland fuelcompare.ie: **disabled — the site shut down on 30 June 2026.** Use FuelFinder.ie instead.
