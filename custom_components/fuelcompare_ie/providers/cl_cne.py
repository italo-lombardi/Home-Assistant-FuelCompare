"""ClCneProvider — Chilean per-station fuel prices from the CNE API.

Source: Comisión Nacional de Energía (CNE), the Chilean energy regulator —
the official "Bencina en Línea" price reports every station must file.
Docs: https://apidocs.cne.cl

Authentication
--------------
Free account at https://api.cne.cl/register. The config flow's Account step
asks for the account email and password (``REQUIRES_LOGIN``) and checks them
with ``async_validate_login``. The provider logs in with
``POST https://api.cne.cl/api/login`` (form fields ``email``, ``password``) and
keeps the returned ``token`` until the API rejects it, then logs in once more.

Credentials and tokens are never logged or put in error messages. The API
answers a missing/invalid token with HTTP 200 and ``{"status": "Token is
Invalid"}`` (or "Authorization Token not found"), not a 401, so a bare
``status`` object is treated as an auth failure.

DISABLED until someone with an account confirms it (built from the documented
shape, untested live).

Endpoint
--------
  GET https://api.cne.cl/api/v4/estaciones   (Authorization: Bearer <token>)

A JSON list (or wrapped under ``data`` / ``estaciones``) of::

    {"codigo": "co110101", "distribuidor": {"marca": "COPEC"},
     "ubicacion": {"nombre_comuna": "Iquique", "direccion": "...",
                   "latitud": "-20.2", "longitud": "-70.1", ...},
     "precios": {"93": {"precio": "1290", "unidad_cobro": "$/L",
                        "fecha_actualizacion": "2026-12-14",
                        "hora_actualizacion": "08:15:00", ...}, ...}}

Fuel mapping (same as cl_copec): 93 → unleaded, 95 → products["Gasolina 95"],
97 → premium_unleaded, DI → diesel. Attended prices win; the self-service
codes (A93, A95, A97, ADI) fill in when a station has no attended price.
Prices not charged per litre (GLP/GNC per m³) are skipped.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderAuthError, ProviderError, StationData
from .cl_copec import GASOLINA_95, parse_coord, parse_price, station_data, stations_near

_LOGGER = logging.getLogger(__name__)

_LOGIN_URL = "https://api.cne.cl/api/login"
_STATIONS_URL = "https://api.cne.cl/api/v4/estaciones"
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 3)
_TZ = ZoneInfo("America/Santiago")

_CODE_KEYS: dict[str, str] = {
    "93": "unleaded",
    "95": GASOLINA_95,
    "97": "premium_unleaded",
    "DI": "diesel",
}

_CACHE_TTL = 3600
# Shared by every CNE entry whatever its credentials: the data is the same
# national list for all accounts. Side effect: an entry with a bad password or
# expired token is served the cache and only reports its auth failure when it
# is the one that refreshes it. No fail-fast cache on errors here, so one
# entry's bad credentials never block another entry's download.
_cache: tuple[float, dict[str, StationData]] | None = None
_lock = asyncio.Lock()


class _AuthRejected(Exception):
    """The API answered with a bare status object (missing/invalid token)."""


def _lastupdated(entry: dict[str, Any]) -> str | None:
    """ISO timestamp (Chile local time) of one price entry, or None."""
    date = entry.get("fecha_actualizacion")
    if not date:
        return None
    try:
        dt = datetime.fromisoformat(
            f"{date}T{entry.get('hora_actualizacion') or '00:00:00'}"
        )
    except ValueError:
        return None
    return dt.replace(tzinfo=_TZ).isoformat()


def _parse(raw: bytes) -> dict[str, StationData]:
    """Parse the estaciones response → {codigo: StationData}. Runs in a thread."""
    try:
        body = json.loads(raw)
    except ValueError as err:
        raise ProviderError("CNE API returned non-JSON data.") from err
    if isinstance(body, dict):
        rows = body.get("data", body.get("estaciones"))
        if rows is None and "status" in body:
            raise _AuthRejected
    else:
        rows = body
    if not isinstance(rows, list):
        raise ProviderError("CNE API changed shape (expected a station list).")

    stations: dict[str, StationData] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("codigo"):
            continue
        loc = row.get("ubicacion") or {}
        prices: dict[str, float] = {}
        dates: list[str] = []
        # Self-service ("A93") first so the attended price ("93") overwrites it.
        for code, entry in sorted(
            (row.get("precios") or {}).items(), key=lambda kv: not kv[0].startswith("A")
        ):
            key = _CODE_KEYS.get(code) or _CODE_KEYS.get(code.removeprefix("A"))
            if key is None or not isinstance(entry, dict):
                continue
            if entry.get("unidad_cobro", "$/L") != "$/L":
                continue
            price = parse_price(entry.get("precio"))
            if price is None:
                continue
            prices[key] = price
            if stamp := _lastupdated(entry):
                dates.append(stamp)
        sid = str(row["codigo"])
        stations[sid] = station_data(
            _CODE_KEYS,
            prices,
            max(dates) if dates else None,
            brand=(row.get("distribuidor") or {}).get("marca") or None,
            address=loc.get("direccion") or None,
            county=loc.get("nombre_comuna") or None,
            latitude=parse_coord(loc.get("latitud")),
            longitude=parse_coord(loc.get("longitud")),
            source_station_id=sid,
        )
    if not stations:
        raise ProviderError("CNE API returned no stations.")
    return stations


class ClCneProvider(BaseProvider):
    """Official Chilean per-station prices from the CNE API (account needed)."""

    COUNTRY = "CL"
    PROVIDER_KEY = "cl_cne"
    LABEL = "CNE Bencina en Línea (Chile)"
    # Keyed, no account yet to verify it — built but hidden until tested.
    DISABLED: ClassVar[bool] = True
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "location_search"
    STATION_PAGE_URL: ClassVar[str] = "https://www.bencinaenlinea.cl"
    POLL_INTERVAL_SECONDS = _CACHE_TTL
    CURRENCY: ClassVar[str] = "$"
    REQUIRES_LOGIN: ClassVar[bool] = True
    API_KEY_REGISTRATION_URL = "https://api.cne.cl/register"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "products",
            "name",
            "brand",
            "address",
            "county",
            "latitude",
            "longitude",
            "lastupdated",
        }
    )

    def __init__(
        self,
        station_id: str,
        api_key: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
    ) -> None:
        self._station_id = station_id
        # Credentials arrive as "<email>:<password>"; an email has no ":", so
        # split on the first one and the password may contain ":".
        email, _, password = (api_key or "").partition(":")
        self._login_form = {"email": email, "password": password}
        self._token: str | None = None
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else 10.0

    def __repr__(self) -> str:
        return f"{type(self).__name__}(station_id={self._station_id!r})"

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Return the station with code ``station_id``."""
        station = (await self._stations(session)).get(station_id)
        if station is None:
            raise ProviderError(
                f"CNE station '{station_id}' not found. "
                "Pick it again via the config-flow location search."
            )
        return dict(station)

    async def async_validate_login(self, session: ClientSession) -> None:
        """Log in once; raise ProviderAuthError on bad credentials (config flow)."""
        self._token = await self._login(session)

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        """Return the station name for the config flow, or None."""
        try:
            station = (await self._stations(session)).get(station_id)
        except Exception as err:
            _LOGGER.debug("CNE station-name lookup failed: %s", err)
            return None
        return station.get("name") if station else None

    async def async_list_stations(
        self, session: ClientSession, **kwargs: Any
    ) -> list[tuple[str, str]]:
        """Return (station code, label) pairs within the radius."""
        lat = kwargs.get("lat", self._latitude)
        lng = kwargs.get("lng", self._longitude)
        radius_km = float(kwargs.get("radius_km") or self._radius_km)
        if lat is None or lng is None:
            return []
        try:
            stations = await self._stations(session)
        except Exception as err:
            _LOGGER.debug("CNE station list failed: %s", err)
            return []
        return stations_near(stations, lat, lng, radius_km)

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _stations(self, session: ClientSession) -> dict[str, StationData]:
        """Return the parsed station list, downloading it at most hourly."""
        global _cache
        async with _lock:
            if _cache is not None and time.monotonic() - _cache[0] < _CACHE_TTL:
                return _cache[1]
            try:
                stations = await self._download(session)
            except _AuthRejected:
                self._token = None  # expired: log in again, once
                try:
                    stations = await self._download(session)
                except _AuthRejected:
                    raise ProviderError(
                        "CNE API rejected the token from a fresh login."
                    ) from None
            _cache = (time.monotonic(), stations)
            return stations

    async def _download(self, session: ClientSession) -> dict[str, StationData]:
        if self._token is None:
            self._token = await self._login(session)
        headers = {
            "User-Agent": UA_HEADER,
            "Accept": "application/json",
            "Authorization": f"Bearer {self._token}",
        }
        try:
            async with session.get(
                _STATIONS_URL, headers=headers, timeout=_TIMEOUT, allow_redirects=False
            ) as resp:
                status = resp.status
                raw = await resp.read()
        except (ClientError, TimeoutError) as err:
            raise ProviderError(
                f"CNE station request failed ({type(err).__name__})."
            ) from None
        if status == 401:
            raise _AuthRejected
        if status != 200:
            raise ProviderError(f"CNE station request returned HTTP {status}.")
        return await asyncio.to_thread(_parse, raw)

    async def _login(self, session: ClientSession) -> str:
        form = self._login_form
        if not all(form.values()):
            raise ProviderAuthError(
                "CNE account email or password is missing. "
                "Enter them in the entry's options."
            )
        try:
            async with session.post(
                _LOGIN_URL,
                data=form,
                headers={"User-Agent": UA_HEADER, "Accept": "application/json"},
                timeout=_TIMEOUT,
                allow_redirects=False,
            ) as resp:
                status = resp.status
                body = await resp.json(content_type=None) if status == 200 else None
        except (ClientError, TimeoutError, ValueError) as err:
            raise ProviderError(f"CNE login failed ({type(err).__name__}).") from None
        # Only credential rejections are auth errors; rate limits, WAF blocks
        # and redirects are connection problems.
        if status not in (200, 400, 401, 422):
            raise ProviderError(f"CNE login failed (HTTP {status}).")
        token = body.get("token") if isinstance(body, dict) else None
        if not isinstance(token, str) or not token:
            raise ProviderAuthError(
                f"CNE login failed (HTTP {status}). Check the email and password "
                "in the entry's options."
            )
        return token
