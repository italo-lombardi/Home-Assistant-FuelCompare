"""KrOpinetProvider — South Korean national average fuel prices via Opinet.

Source: Opinet (오피넷), the official fuel-price portal run by the Korea
National Oil Corporation (KNOC).
API:    https://www.opinet.co.kr/api/avgAllPrice.do

Authentication
--------------
Every request carries a ``code={api_key}`` query parameter. The key is a free
OpenAPI key registered at Opinet (https://www.opinet.co.kr → OpenAPI). Because
no key ships with the integration, this provider is ``DISABLED`` by default —
built and tested but hidden from the config flow until a user with a key
enables it (see README). ``REQUIRES_API_KEY`` is True; the config flow collects
the key.

An invalid or missing key does NOT return an HTTP error — Opinet answers
``HTTP 200`` with an empty ``<RESULT></RESULT>`` body (no ``<OIL>`` rows).
``async_fetch`` treats "no OIL rows" as a failure and raises ``ProviderError``
so a bad key surfaces as an error rather than silently empty prices.

Endpoint used
-------------
  GET /api/avgAllPrice.do?code={key}&out=xml   → national average per fuel

Response shape (XML)::

    <RESULT>
      <OIL>
        <PRODCD>B027</PRODCD>   fuel product code
        <PRODNM>휘발유</PRODNM>   fuel name (unused)
        <PRICE>1650.50</PRICE>  won per litre
        <DIFF>-2.30</DIFF>      change vs previous day (unused)
      </OIL>
      ...
    </RESULT>

National averages
-----------------
Opinet's ``avgAllPrice.do`` publishes nationwide weighted averages only — no
per-station data. Korea is exposed as a single pseudo-station whose
``station_id`` is the ISO 3166-1 alpha-2 country code ``KR`` (mirrors
eu_oil_bulletin's one-pseudo-station-per-country model).

Per-station data (Opinet's ``lowTop10.do`` cheapest-by-region endpoint, which
returns KATEC-projected station coordinates needing an inverse-TM + datum shift
to WGS84) is intentionally out of scope for this provider — it is a different
feature (cheapest-N stations, not a national average). See the ponytail note.

Price units
-----------
Opinet reports prices already in won per litre (e.g. ``1650.50``), so no
divisor is applied — only a float parse and a positivity guard.

Fuel product code mapping (Opinet PRODCD → StationData key)
-----------------------------------------------------------
  B027  휘발유 (gasoline)          → unleaded
  B034  고급휘발유 (premium)        → premium_unleaded
  D047  경유 (diesel)              → diesel
  K015  등유 (kerosene)            → kerosene
  C004  차량용 LPG (vehicle LPG)   → lpg
All other product codes are ignored.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from typing import ClassVar

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_AVG_URL = "https://www.opinet.co.kr/api/avgAllPrice.do"
_TIMEOUT = ClientTimeout(total=max(API_TIMEOUT, 15))

_STATION_ID = "KR"
_POLL_INTERVAL = 3600  # Opinet refreshes daily; hourly poll is ample.

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "application/xml, text/xml, */*",
}

# Opinet PRODCD → StationData key.
# ponytail: the five product-code bindings (B027/B034/D047/K015/C004) and the
# <OIL> child element names (PRODCD/PRICE) are derived from Opinet's documented
# OpenAPI and a known-working reference client, but are UNVERIFIED against a
# live response because confirming them needs a valid Opinet key (an invalid
# key returns an empty <RESULT>, never sample rows). The five fuel *categories*
# are confirmed to exist in Opinet's product list; only the exact code→category
# binding is pending. A tester with a key should confirm the codes + element
# names. A wrong code→key binding only mislabels one fuel; it never crashes.
_PRODCD_MAP: dict[str, str] = {
    "B027": "unleaded",
    "B034": "premium_unleaded",
    "D047": "diesel",
    "K015": "kerosene",
    "C004": "lpg",
}


class KrOpinetProvider(BaseProvider):
    """Fetch South Korean national average fuel prices from Opinet.

    Opinet publishes nationwide averages only, so a single pseudo-station
    (``station_id='KR'``) is exposed via the country-picker config flow
    (``STATION_LOOKUP_MODE='global_list'``), mirroring eu_oil_bulletin.

    DISABLED by default: requires a free Opinet OpenAPI key that does not ship
    with the integration. Enable via the README once a key is registered.
    """

    COUNTRY = "KR"
    PROVIDER_KEY = "kr_opinet"
    LABEL = "Opinet (South Korea)"
    # Keyed provider with no bundled key — ship built-but-hidden until a tester
    # enables it with their own free Opinet key (see README).
    DISABLED: ClassVar[bool] = True
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "global_list"
    POLL_INTERVAL_SECONDS = _POLL_INTERVAL
    CURRENCY: ClassVar[str] = "₩"

    REQUIRES_API_KEY = True
    API_KEY_REGISTRATION_URL = "https://www.opinet.co.kr"
    STATION_PAGE_URL: ClassVar[str] = "https://www.opinet.co.kr"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "kerosene",
            "lpg",
            "name",
        }
    )

    STATION_ID_HINT = (
        "South Korea is served as a single national-average entry (station id "
        "'KR'). A free Opinet OpenAPI key is required — register at "
        "opinet.co.kr (OpenAPI)."
    )

    def __init__(
        self, station_id: str = _STATION_ID, api_key: str | None = None
    ) -> None:
        """Initialise the provider.

        Args:
            station_id:  Always 'KR' (single national pseudo-station); accepted
                         for interface compatibility.
            api_key:     Opinet OpenAPI key. Required — without it the API
                         returns HTTP 200 with an empty RESULT.
        """
        self._station_id = (station_id or _STATION_ID).upper()
        self._api_key = api_key or ""

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return the national average fuel prices for South Korea.

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: Ignored beyond the name ('KR'); Opinet is national only.

        Returns:
            StationData dict with fuel prices in KRW/litre.

        Raises:
            ProviderError: on HTTP/network error, non-XML or malformed body, an
                           empty RESULT, or no recognised fuel prices (all of
                           which a missing/invalid key can produce).
        """
        prices = await self._fetch_avg_prices(session)
        if not prices:
            raise ProviderError(
                "Opinet returned no fuel prices. Verify the API key is valid "
                "and active (an invalid key yields an empty response)."
            )
        return {
            "unleaded": prices.get("unleaded"),
            "premium_unleaded": prices.get("premium_unleaded"),
            "diesel": prices.get("diesel"),
            "kerosene": prices.get("kerosene"),
            "lpg": prices.get("lpg"),
            "name": "South Korea (national average)",
        }

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the display name for the single national entry."""
        return f"{self.LABEL} - South Korea"

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: object,
    ) -> list[tuple[str, str]]:
        """Return the single national pseudo-station for the country picker.

        Opinet has no spatial dimension (national average only); any lat/lng
        kwargs are ignored.
        """
        return [(_STATION_ID, "South Korea (national average)")]

    # ── Internal helpers ────────────────────────────────────────────────────

    async def _fetch_avg_prices(self, session: ClientSession) -> dict[str, float]:
        """GET avgAllPrice.do and return {StationData key: KRW/litre}.

        Raises:
            ProviderError: on HTTP/network error, non-XML body, or malformed
                           XML. An empty-but-valid RESULT returns {} (the caller
                           raises for that so a bad key surfaces as an error).
        """
        params = {"code": self._api_key, "out": "xml"}
        try:
            async with session.get(
                _AVG_URL, params=params, headers=_HEADERS, timeout=_TIMEOUT
            ) as resp:
                resp.raise_for_status()
                text = await resp.text()
        except (ClientError, OSError, ValueError, TypeError) as err:
            # Never interpolate `err`: the API key is a ?code= query param, so
            # aiohttp's ClientResponseError string embeds the full request URL
            # (key included). A key-free message keeps it out of logs and the
            # repairs UI (see ProviderError's contract in base.py).
            raise ProviderError(
                f"Opinet request failed ({type(err).__name__})."
            ) from err

        try:
            root = ET.fromstring(text)
        except ET.ParseError as err:
            raise ProviderError(
                f"Opinet returned a non-XML or malformed response: {err}"
            ) from err

        prices: dict[str, float] = {}
        for oil in root.findall(".//OIL"):
            code = (oil.findtext("PRODCD") or "").strip()
            key = _PRODCD_MAP.get(code)
            if key is None:
                continue
            val = _price_krw_per_litre(oil.findtext("PRICE"))
            if val is not None:
                prices[key] = val
        return prices


# ── Module-level helpers ──────────────────────────────────────────────────────


def _price_krw_per_litre(raw: str | None) -> float | None:
    """Parse an Opinet PRICE string (won per litre) to a positive float, or None."""
    if raw is None:
        return None
    try:
        val = float(raw.strip())
    except (ValueError, AttributeError):
        return None
    if val <= 0:
        return None
    return round(val, 2)
