"""Constants for the Fuel Compare integration."""

import aiohttp as _aiohttp
import homeassistant.const as _ha_const

DOMAIN = "fuelcompare_ie"

# Event fired on the HA bus when a tracked fuel price changes between polls.
# Payload: {station_id, station_name, fuel_type, old_price, new_price}.
EVENT_PRICE_CHANGED = f"{DOMAIN}_price_changed"

# A price is considered stale when the last successful fetch is older than this
# multiple of the provider's poll interval (covers one missed cycle + slack).
# Reused with two units, same intent ("persistently not updating"): the is_stale
# property treats data older than N× the poll interval as stale (time), and the
# coordinator raises the provider-stale repairs nudge after N consecutive failed
# polls (count).
STALE_FETCH_INTERVAL_MULTIPLIER = 3

# Partial failures: when a poll succeeds but a field the previous poll had comes
# back empty (one fuel's request failed, an enrichment lookup failed), the
# coordinator keeps the last value. Prices are held for at most this many poll
# intervals since last seen, so a fuel the station really stopped selling
# disappears; every other field is held until a poll provides a new value.
HOLD_PRICE_POLLS = 5

# Config flow
CONF_STATION_ID = "station_id"
CONF_COUNTRY = "country"
CONF_PROVIDER = "provider"
CONF_LATITUDE = "latitude"
CONF_LONGITUDE = "longitude"
CONF_RADIUS_KM = "radius_km"
CONF_STATION_COUNTY = "station_county"  # stored for county_search providers
CONF_API_KEY = "api_key"  # optional API key for providers that require authentication
CONF_POSTAL_CODE = "postal_code"  # for postal-code-centric providers (e.g. be_carbu)
CONF_STATION_PAGE_URL = "station_page_url"  # provider page URL for the selected station
CONF_SHOW_ON_MAP = "show_on_map"  # options toggle: expose station as device_tracker
# Entity/device ID scheme. Entries created before this key existed (absent) keep
# legacy IDs "<domain>_<station_id>_*", which collide when two providers share
# a station_id (e.g. country-code national records). New entries get scheme 2:
# IDs scoped by provider key. Existing entries are never migrated.
CONF_ENTITY_ID_SCHEME = "entity_id_scheme"
ENTITY_ID_SCHEME_PROVIDER_SCOPED = 2

# Defaults
DEFAULT_COUNTRY = "IE"
# Sentinel for legacy pre-provider-abstraction entries (no CONF_PROVIDER key).
# They predate the multi-provider refactor and belong to the now-dead
# fuelcompare.ie scraper; resolving a keyless entry to this value routes it to
# the deprecation repairs issue. NOT a usable fallback — no silent default.
LEGACY_DEAD_PROVIDER = "ie_fuelcompare"
DEFAULT_RADIUS_KM = 10.0

# API
BASE_URL = "https://fuelcompare.ie"
API_TIMEOUT = 10

# Dynamic User-Agent string using actual HA and aiohttp versions.
# Import with: from .const import UA_HEADER
UA_HEADER: str = f"HomeAssistant/{_ha_const.__version__} aiohttp/{_aiohttp.__version__}"
