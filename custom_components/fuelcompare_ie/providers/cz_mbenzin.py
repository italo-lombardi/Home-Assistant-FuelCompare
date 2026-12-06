"""CzMbenzinProvider — Czech per-station fuel prices via the mBenzin.cz map.

Source: mBenzin.cz price map (community-maintained Czech fuel-price service).
API:    https://www.mbenzin.cz/Mapa-cen/data

Authentication
--------------
Requests carry a personal access key as the ``klic`` query parameter. The key
is free, obtained by request from mBenzin.cz; it is the sanctioned programmatic
access path — the key bypasses the site's browser-verification page that an
unkeyed request receives. Because no key ships with the integration, this
provider is ``DISABLED`` by default — built and tested but hidden from the
config flow until a user with a key enables it (see README).
``REQUIRES_API_KEY`` is True; the config flow collects the key.

This complements (does not replace) ``cz_ccs``, which serves the national
government price *caps* only; mBenzin provides real per-station prices.

Endpoint used
-------------
  GET /Mapa-cen/data?fuel={code}&ccs=0&klic={key}   → {"markers": [...]} JSON

The API serves one fuel per request, so a full station record is assembled by
fetching each configured fuel's marker set and joining by station id. All CZ
stations are returned per fuel; the user supplies a location (lat/lng + radius)
and the provider filters locally, the same shape as the other location-search
providers.

Failure modes (all raise ProviderError; the key is never echoed)
----------------------------------------------------------------
  HTTP 429            → rate limited (mBenzin allows ~20 pages/hour/key)
  HTTP 401 / 403      → key missing/rejected
  HTTP 200 + HTML     → browser-verification page = key not accepted
  non-JSON / no markers → treated as key-not-accepted
The key is a ``klic`` query parameter, so an aiohttp ``ClientResponseError``
string would embed the request URL (key included). Error messages therefore
use only the HTTP status / exception class name, never the URL or the raw
exception text — the key must not reach logs or the repairs UI.

Marker shape
------------
Each marker is ``{"url": "/Ceny-benzinu-a-nafty/<City>/<Station>/<id>",
"name": str, "price": float, "lat": float, "lng": float, "addr": str?,
"chain": str?, ...}``. The station id is the last URL path segment.

Fuel code mapping (mBenzin code → StationData key)
--------------------------------------------------
  n95         Natural 95   → unleaded
  benzinplus  Natural 98   → premium_unleaded
  diesel      Diesel       → diesel
  dieselplus  Diesel Plus  → premium_diesel
  lpg         LPG          → lpg
  cng         CNG          → cng
  adblue      AdBlue       → adblue
"""

from __future__ import annotations

import logging
import time
from typing import Any, ClassVar

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import filter_within_radius
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_API_URL = "https://www.mbenzin.cz/Mapa-cen/data"
_TIMEOUT = ClientTimeout(total=max(API_TIMEOUT, 30))
_DEFAULT_RADIUS_KM = 10.0
# mBenzin permits ~20 pages/hour/key; one poll fetches up to 7 fuels, so a 6h
# cadence (≈28 requests/day) stays comfortably under the limit.
_POLL_INTERVAL = 6 * 3600

# Short TTL for the per-instance fuel-map cache. Long enough that the two calls
# a single config-flow setup makes back-to-back (list_stations + name lookup)
# reuse one fetch; far shorter than the 6h poll so normal refreshes are live.
_FUELS_CACHE_TTL = 120.0

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "application/json, */*",
}

# mBenzin fuel code → StationData key. All map to existing keys (no new
# contract key). The fetch order is fixed so the request count is predictable.
_FUEL_CODE_TO_KEY: dict[str, str] = {
    "n95": "unleaded",
    "benzinplus": "premium_unleaded",
    "diesel": "diesel",
    "dieselplus": "premium_diesel",
    "lpg": "lpg",
    "cng": "cng",
    "adblue": "adblue",
}


class CzMbenzinProvider(BaseProvider):
    """Fetch Czech per-station fuel prices from the mBenzin.cz map API.

    All CZ stations are returned by the API (one fuel per request); the user
    supplies a location (lat/lng + radius) and the provider filters locally,
    the same shape as the other location-search providers.

    DISABLED by default: requires a free mBenzin.cz access key that does not
    ship with the integration. Enable via the README once a key is registered.

    Station ID is the trailing numeric segment of the mBenzin station URL.
    """

    COUNTRY = "CZ"
    PROVIDER_KEY = "cz_mbenzin"
    LABEL = "mBenzin.cz (Czech Republic)"
    # Keyed provider with no bundled key — ship built-but-hidden until a tester
    # enables it with their own free key (see README).
    DISABLED: ClassVar[bool] = True
    CONFIG_MODE = "location"
    STATION_LOOKUP_MODE = "location_search"
    POLL_INTERVAL_SECONDS = _POLL_INTERVAL
    CURRENCY: ClassVar[str] = "Kč"

    REQUIRES_API_KEY = True
    API_KEY_REGISTRATION_URL = "https://www.mbenzin.cz"
    STATION_PAGE_URL: ClassVar[str] = "https://www.mbenzin.cz"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "premium_diesel",
            "lpg",
            "cng",
            "adblue",
            "name",
            "address",
            "latitude",
            "longitude",
            "county",
        }
    )

    STATION_ID_HINT = (
        "Enter the mBenzin station id (the trailing number of the station's "
        "mbenzin.cz URL). Use the location search to browse nearby stations. A "
        "free mBenzin.cz access key (API key) is required — request one at "
        "mbenzin.cz."
    )

    def __init__(
        self,
        station_id: str,
        county: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
        api_key: str | None = None,
    ) -> None:
        """Initialise the provider.

        Args:
            station_id:  mBenzin station id (trailing URL segment) as a string.
            county:      Unused (no county filtering); stored for compatibility.
            latitude:    User's reference latitude for location-based searches.
            longitude:   User's reference longitude for location-based searches.
            radius_km:   Search radius in kilometres.
            api_key:     mBenzin access key. Required — without it the API
                         returns a browser-verification page instead of JSON.
        """
        self._station_id = station_id
        self._county = county
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else _DEFAULT_RADIUS_KM
        self._api_key = api_key or ""
        # Short-TTL cache of the 7-fuel fetch, shared across the calls a single
        # config-flow setup makes back-to-back (async_list_stations then
        # async_fetch_station_name) so one setup costs ~7 requests, not ~14 —
        # mBenzin allows only ~20 pages/hour/key.
        self._fuels_cache: dict[str, dict[str, dict[str, Any]]] | None = None
        self._fuels_cache_at: float = 0.0

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return normalised data for the given mBenzin station id.

        Fetches each fuel's marker set and joins by station id.

        Raises:
            ProviderError: station not found, API error, rate limit, or a
                           missing/rejected key (never echoes the key).
        """
        by_fuel = await self._fetch_all_fuels(session)

        # Find the station across all fuel maps; collect its per-fuel prices.
        prices: dict[str, float] = {}
        identity: dict[str, Any] | None = None
        for key, markers in by_fuel.items():
            marker = markers.get(station_id)
            if marker is None:
                continue
            if identity is None:
                identity = marker
            val = _price(marker.get("price"))
            if val is not None:
                prices[key] = val

        if identity is None:
            raise ProviderError(
                f"mBenzin station '{station_id}' not found in the current data. "
                "Verify the station id via the location search."
            )
        return _build_station_data(identity, prices)

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None."""
        try:
            by_fuel = await self._fetch_all_fuels(session)
        except ProviderError as err:
            _LOGGER.debug("cz_mbenzin name lookup failed: %s", err)
            return None
        for markers in by_fuel.values():
            marker = markers.get(station_id)
            if marker:
                return _station_label(marker)
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_id, label) pairs within radius of a point.

        Returns an empty list on any failure or when no location is given.
        """
        lat = kwargs["lat"] if kwargs.get("lat") is not None else self._latitude
        lng = kwargs["lng"] if kwargs.get("lng") is not None else self._longitude
        radius_km = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )

        if lat is None or lng is None:
            _LOGGER.debug("cz_mbenzin async_list_stations without lat/lng — []")
            return []

        try:
            by_fuel = await self._fetch_all_fuels(session)
        except ProviderError as err:
            _LOGGER.debug("cz_mbenzin async_list_stations failed: %s", err)
            return []

        # Union of all stations across fuels (a station may sell only some).
        stations: dict[str, dict[str, Any]] = {}
        for markers in by_fuel.values():
            for sid, marker in markers.items():
                stations.setdefault(sid, marker)

        result: list[tuple[str, str]] = []
        for sid, marker in filter_within_radius(
            stations.items(), lat, lng, radius_km, lat_key="lat", lng_key="lng"
        ):
            result.append((sid, _station_label(marker)))
        result.sort(key=lambda x: x[1].lower())
        return result

    # ── Internal helpers ────────────────────────────────────────────────────

    async def _fetch_all_fuels(
        self, session: ClientSession
    ) -> dict[str, dict[str, dict[str, Any]]]:
        """Fetch every fuel's markers; return {StationData key: {station_id: marker}}.

        Result is cached on the instance for ``_FUELS_CACHE_TTL`` seconds so the
        back-to-back calls one config-flow setup makes (async_list_stations then
        async_fetch_station_name) share a single 7-request fetch instead of
        issuing ~14 requests in seconds against mBenzin's ~20/hour/key cap. The
        coordinator's own poll cadence (6h) is far longer than the TTL, so
        normal polls always refetch.

        Raises:
            ProviderError: on the first fuel that fails (rate limit, auth, HTML
                           challenge, non-JSON, or network error).
        """
        now = time.monotonic()
        if (
            self._fuels_cache is not None
            and now - self._fuels_cache_at < _FUELS_CACHE_TTL
        ):
            return self._fuels_cache

        out: dict[str, dict[str, dict[str, Any]]] = {}
        for code, key in _FUEL_CODE_TO_KEY.items():
            markers = await self._fetch_fuel(session, code)
            # ponytail: markers join by the trailing URL segment (_station_id),
            # assumed globally unique across mBenzin (the <id> in
            # /Ceny-benzinu-a-nafty/<City>/<Station>/<id>). If two stations ever
            # shared that id they'd collide here; unverifiable without a key.
            out[key] = {_station_id(m): m for m in markers if _station_id(m)}

        self._fuels_cache = out
        self._fuels_cache_at = now
        return out

    async def _fetch_fuel(
        self, session: ClientSession, fuel_code: str
    ) -> list[dict[str, Any]]:
        """GET one fuel's marker list. Raises ProviderError (key never echoed)."""
        params = {"fuel": fuel_code, "ccs": "0", "klic": self._api_key}
        try:
            async with session.get(
                _API_URL, params=params, headers=_HEADERS, timeout=_TIMEOUT
            ) as resp:
                status = resp.status
                if status == 429:
                    raise ProviderError(
                        "mBenzin rate limit reached (HTTP 429). Reduce polling "
                        "or wait before retrying."
                    )
                if status in (401, 403):
                    raise ProviderError(
                        f"mBenzin rejected the access key (HTTP {status})."
                    )
                if status != 200:
                    raise ProviderError(f"mBenzin request failed (HTTP {status}).")
                try:
                    data = await resp.json(content_type=None)
                except (ValueError, TypeError) as err:
                    # Non-JSON = the browser-verification HTML page → key not
                    # accepted. Use the class name only, never the body/URL.
                    raise ProviderError(
                        "mBenzin returned a non-JSON response "
                        f"({type(err).__name__}); the access key was not "
                        "accepted (browser-verification page)."
                    ) from err
        except ProviderError:
            raise
        except (ClientError, OSError) as err:
            # ClientResponseError embeds the request URL (key included) — never
            # interpolate it; use the exception class name only.
            raise ProviderError(
                f"mBenzin request failed ({type(err).__name__})."
            ) from err

        markers = data.get("markers") if isinstance(data, dict) else None
        if not isinstance(markers, list):
            raise ProviderError(
                "mBenzin response had no marker list; the access key was likely "
                "not accepted."
            )
        return [m for m in markers if isinstance(m, dict)]


# ── Module-level helpers ──────────────────────────────────────────────────────


def _station_id(marker: dict[str, Any]) -> str:
    """Trailing path segment of the marker URL, or '' when absent/malformed."""
    url = marker.get("url")
    if not isinstance(url, str):
        return ""
    return url.rstrip("/").rsplit("/", 1)[-1] if "/" in url else ""


def _station_label(marker: dict[str, Any]) -> str:
    """A '<name>, <address>' label for pickers (name only when no address)."""
    name = str(marker.get("name") or _station_id(marker) or "station")
    addr = marker.get("addr")
    if isinstance(addr, str) and addr.strip():
        return f"{name}, {addr.strip()}"
    return name


def _price(raw: object) -> float | None:
    """Parse a marker price (already Kč/litre) to a positive float, or None."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    if val <= 0:
        return None
    return round(val, 2)


def _coord(raw: object) -> float | None:
    """Parse a lat/lng value to float, or None."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def _build_station_data(
    marker: dict[str, Any],
    prices: dict[str, float],
) -> StationData:
    """Assemble a StationData dict from a marker + its per-fuel prices."""
    return {
        "unleaded": prices.get("unleaded"),
        "premium_unleaded": prices.get("premium_unleaded"),
        "diesel": prices.get("diesel"),
        "premium_diesel": prices.get("premium_diesel"),
        "lpg": prices.get("lpg"),
        "cng": prices.get("cng"),
        "adblue": prices.get("adblue"),
        "name": str(marker.get("name")) if marker.get("name") else None,
        "address": str(marker.get("addr")) if marker.get("addr") else None,
        "county": "CZ",
        "latitude": _coord(marker.get("lat")),
        "longitude": _coord(marker.get("lng")),
    }
