"""Config flow for Fuel Compare integration."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithConfigEntry,
)
from homeassistant.const import CONF_EMAIL, CONF_NAME, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_API_KEY,
    CONF_COUNTRY,
    CONF_ENTITY_ID_SCHEME,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_POSTAL_CODE,
    CONF_PROVIDER,
    CONF_RADIUS_KM,
    CONF_SHOW_ON_MAP,
    CONF_STATION_COUNTY,
    CONF_STATION_ID,
    CONF_STATION_PAGE_URL,
    DEFAULT_COUNTRY,
    DEFAULT_RADIUS_KM,
    DOMAIN,
    ENTITY_ID_SCHEME_PROVIDER_SCOPED,
    LEGACY_DEAD_PROVIDER,
)
from .providers import PROVIDER_REGISTRY
from .providers.base import ProviderAuthError, ProviderError

_LOGGER = logging.getLogger(__name__)

_PICKER_LABEL_SUFFIX_RE = re.compile(r"\s*\(#[0-9a-f-]+\)\s*$", re.IGNORECASE)


def _name_from_picker_label(label: str) -> str:
    """Strip the trailing '(#uuid)' suffix from a station picker label."""
    return _PICKER_LABEL_SUFFIX_RE.sub("", label).strip()


_COUNTRY_NAMES: dict[str, str] = {
    # Ireland — primary market
    "IE": "Ireland",
    # Europe — alphabetical by display name
    "AD": "Andorra",
    "AL": "Albania",
    "AT": "Austria",
    "BA": "Bosnia and Herzegovina",
    "BE": "Belgium",
    "HR": "Croatia",
    "CZ": "Czech Republic",
    "DK": "Denmark",
    "FI": "Finland",
    "FR": "France",
    "DE": "Germany",
    "GR": "Greece",
    "IS": "Iceland",
    "IT": "Italy",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "MT": "Malta",
    "MD": "Moldova",
    "ME": "Montenegro",
    "MX": "Mexico",
    "NL": "Netherlands",
    "NO": "Norway",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "SI": "Slovenia",
    "ES": "Spain",
    "SE": "Sweden",
    "CH": "Switzerland",
    "GB": "United Kingdom",
    # Oceania
    "AU": "Australia",
    # Americas
    "CA": "Canada",
    "CL": "Chile",
    # Asia
    "MY": "Malaysia",
    "KR": "South Korea",
    # Cross-country / aggregated
    "EU": "European Union (Oil Bulletin)",
}


def _countries_from_registry() -> list[tuple[str, str]]:
    """Derive (ISO code, display label) list from PROVIDER_REGISTRY.

    Hides countries whose every provider is DISABLED.
    """
    seen: set[str] = set()
    for cls in PROVIDER_REGISTRY.values():
        if getattr(cls, "DISABLED", False):
            continue
        seen.add(cls.COUNTRY)
    pairs = [(code, _COUNTRY_NAMES.get(code, code)) for code in seen]
    pairs.sort(key=lambda x: x[1])
    return pairs


def _providers_for_country(country: str) -> list[tuple[str, str]]:
    """Return (provider_key, label) pairs for a given country code.

    Hides any provider with DISABLED=True so the user can't pick a known-broken
    upstream. Existing entries keep loading because the registry still contains
    the class.
    """
    pairs = [
        (cls.PROVIDER_KEY, cls.LABEL)
        for cls in PROVIDER_REGISTRY.values()
        if cls.COUNTRY == country and not getattr(cls, "DISABLED", False)
    ]
    pairs.sort(key=lambda x: x[1])
    return pairs


# County lists per country — lowercase value stored in entry data, display label shown in UI
_IE_COUNTIES: dict[str, str] = {
    "carlow": "Carlow",
    "cavan": "Cavan",
    "clare": "Clare",
    "cork": "Cork",
    "donegal": "Donegal",
    "dublin": "Dublin",
    "galway": "Galway",
    "kerry": "Kerry",
    "kildare": "Kildare",
    "kilkenny": "Kilkenny",
    "laois": "Laois",
    "leitrim": "Leitrim",
    "limerick": "Limerick",
    "longford": "Longford",
    "louth": "Louth",
    "mayo": "Mayo",
    "meath": "Meath",
    "monaghan": "Monaghan",
    "offaly": "Offaly",
    "roscommon": "Roscommon",
    "sligo": "Sligo",
    "tipperary": "Tipperary",
    "waterford": "Waterford",
    "westmeath": "Westmeath",
    "wexford": "Wexford",
    "wicklow": "Wicklow",
}

_COUNTY_OPTIONS_BY_COUNTRY: dict[str, dict[str, str]] = {
    "IE": _IE_COUNTIES,
    "AL": {
        "albania": "Albania (all)",
    },
    "AT": {
        "burgenland": "Burgenland",
        "carinthia": "Carinthia (Kärnten)",
        "lower_austria": "Lower Austria (Niederösterreich)",
        "salzburg": "Salzburg",
        "styria": "Styria (Steiermark)",
        "tyrol": "Tyrol (Tirol)",
        "upper_austria": "Upper Austria (Oberösterreich)",
        "vienna": "Vienna (Wien)",
        "vorarlberg": "Vorarlberg",
    },
    "BA": {
        "bosnia": "Bosnia and Herzegovina (all)",
    },
    "BE": {
        "belgium": "Belgium (all)",
    },
    "HR": {
        "bjelovarsko-bilogorska": "Bjelovarsko-bilogorska",
        "brodsko-posavska": "Brodsko-posavska",
        "dubrovačko-neretvanska": "Dubrovačko-neretvanska",
        "grad_zagreb": "Grad Zagreb",
        "istarska": "Istarska",
        "karlovačka": "Karlovačka",
        "koprivničko-križevačka": "Koprivničko-križevačka",
        "krapinsko-zagorska": "Krapinsko-zagorska",
        "ličko-senjska": "Ličko-senjska",
        "međimurska": "Međimurska",
        "osječko-baranjska": "Osječko-baranjska",
        "požeško-slavonska": "Požeško-slavonska",
        "primorsko-goranska": "Primorsko-goranska",
        "sisačko-moslavačka": "Sisačko-moslavačka",
        "splitsko-dalmatinska": "Splitsko-dalmatinska",
        "varaždinska": "Varaždinska",
        "virovitičko-podravska": "Virovitičko-podravska",
        "vukovarsko-srijemska": "Vukovarsko-srijemska",
        "zadarska": "Zadarska",
        "zagrebačka": "Zagrebačka",
        "šibensko-kninska": "Šibensko-kninska",
    },
    "CZ": {
        "czech_republic": "Czech Republic (all)",
    },
    "DK": {
        "denmark": "Denmark (all)",
    },
    "FI": {
        "finland": "Finland (all)",
    },
    "FR": {
        "auvergne_rhone_alpes": "Auvergne-Rhône-Alpes",
        "bourgogne_franche_comte": "Bourgogne-Franche-Comté",
        "bretagne": "Bretagne",
        "centre_val_de_loire": "Centre-Val de Loire",
        "corse": "Corse",
        "grand_est": "Grand Est",
        "hauts_de_france": "Hauts-de-France",
        "ile_de_france": "Île-de-France",
        "normandie": "Normandie",
        "nouvelle_aquitaine": "Nouvelle-Aquitaine",
        "occitanie": "Occitanie",
        "pays_de_la_loire": "Pays de la Loire",
        "provence_alpes_cote_d_azur": "Provence-Alpes-Côte d'Azur",
    },
    "DE": {
        "berlin": "Berlin",
        "bavaria": "Bavaria (Bayern)",
        "north_rhine_westphalia": "North Rhine-Westphalia (Nordrhein-Westfalen)",
        "baden_wurttemberg": "Baden-Württemberg",
        "lower_saxony": "Lower Saxony (Niedersachsen)",
        "hesse": "Hesse (Hessen)",
        "saxony": "Saxony (Sachsen)",
        "rhineland_palatinate": "Rhineland-Palatinate (Rheinland-Pfalz)",
        "saxony_anhalt": "Saxony-Anhalt (Sachsen-Anhalt)",
        "thuringia": "Thuringia (Thüringen)",
        "brandenburg": "Brandenburg",
        "mecklenburg_vorpommern": "Mecklenburg-Vorpommern",
        "hamburg": "Hamburg",
        "saarland": "Saarland",
        "schleswig_holstein": "Schleswig-Holstein",
        "bremen": "Bremen",
    },
    "GR": {
        "greece": "Greece (all)",
    },
    "IS": {
        "iceland": "Iceland (all)",
    },
    "IT": {
        "abruzzo": "Abruzzo",
        "basilicata": "Basilicata",
        "calabria": "Calabria",
        "campania": "Campania",
        "emilia_romagna": "Emilia-Romagna",
        "friuli_venezia_giulia": "Friuli-Venezia Giulia",
        "lazio": "Lazio",
        "liguria": "Liguria",
        "lombardia": "Lombardia",
        "marche": "Marche",
        "molise": "Molise",
        "piemonte": "Piemonte",
        "puglia": "Puglia",
        "sardegna": "Sardegna",
        "sicilia": "Sicilia",
        "toscana": "Toscana",
        "trentino_alto_adige": "Trentino-Alto Adige",
        "umbria": "Umbria",
        "valle_d_aosta": "Valle d'Aosta",
        "veneto": "Veneto",
    },
    "LT": {
        "lithuania": "Lithuania (all)",
    },
    "LU": {
        "luxembourg": "Luxembourg (all)",
    },
    "MT": {
        "malta": "Malta (all)",
    },
    "MD": {
        "moldova": "Moldova (all)",
    },
    "ME": {
        "montenegro": "Montenegro (all)",
    },
    "NL": {
        "netherlands": "Netherlands (all)",
    },
    "NO": {
        "norway": "Norway (all)",
    },
    "PL": {
        "poland": "Poland (all)",
    },
    "PT": {
        "aveiro": "Aveiro",
        "beja": "Beja",
        "braga": "Braga",
        "braganca": "Bragança",
        "castelo_branco": "Castelo Branco",
        "coimbra": "Coimbra",
        "evora": "Évora",
        "faro": "Faro",
        "guarda": "Guarda",
        "leiria": "Leiria",
        "lisboa": "Lisboa",
        "portalegre": "Portalegre",
        "porto": "Porto",
        "santarem": "Santarém",
        "setubal": "Setúbal",
        "viana_do_castelo": "Viana do Castelo",
        "vila_real": "Vila Real",
        "viseu": "Viseu",
    },
    "SI": {
        "slovenia": "Slovenia (all)",
    },
    "ES": {
        "andalucia": "Andalucía",
        "aragon": "Aragón",
        "asturias": "Asturias",
        "balearic_islands": "Balearic Islands (Illes Balears)",
        "basque_country": "Basque Country (País Vasco)",
        "canary_islands": "Canary Islands (Canarias)",
        "cantabria": "Cantabria",
        "castilla_la_mancha": "Castilla-La Mancha",
        "castilla_y_leon": "Castilla y León",
        "catalonia": "Catalonia (Catalunya)",
        "extremadura": "Extremadura",
        "galicia": "Galicia",
        "la_rioja": "La Rioja",
        "madrid": "Community of Madrid",
        "murcia": "Region of Murcia",
        "navarre": "Navarre (Navarra)",
        "valencian_community": "Valencian Community",
    },
    "SE": {
        "sweden": "Sweden (all)",
    },
    "CH": {
        "switzerland": "Switzerland (all)",
    },
    "GB": {
        "england": "England",
        "scotland": "Scotland",
        "wales": "Wales",
        "northern_ireland": "Northern Ireland",
    },
    "AU": {
        "western_australia": "Western Australia",
        "nsw_tasmania": "NSW + Tasmania",
        "queensland": "Queensland",
        "victoria": "Victoria",
    },
    "CA": {
        "quebec": "Québec",
    },
    "MY": {
        "malaysia": "Malaysia (all)",
    },
    "EU": {
        "eu": "European Union (all member states)",
    },
}


def _counties_for_country(country: str) -> dict[str, str]:
    """Return {lowercase_key: display_label} county map for a country."""
    return _COUNTY_OPTIONS_BY_COUNTRY.get(country, {})


_EMAIL_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL))
_PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _takes_api_key(provider_cls) -> bool:
    """Whether the provider gets CONF_API_KEY (an API key or encoded login)."""
    return getattr(provider_cls, "REQUIRES_API_KEY", False) or getattr(
        provider_cls, "REQUIRES_LOGIN", False
    )


async def _login_error(hass, provider_cls, email: str, password: str) -> str | None:
    """Try the account login; return an error key, or None when it works."""
    if not email or not password:
        return "missing_login"
    provider = provider_cls("", api_key=f"{email}:{password}")
    try:
        await provider.async_validate_login(async_get_clientsession(hass))
    except ProviderAuthError:
        return "invalid_auth"
    except ProviderError:
        return "cannot_connect"
    return None


async def _fetch_station_name(
    hass, station_id: str, provider_key: str = "", api_key: str = ""
) -> str | None:
    """Resolve station display name via the selected provider.

    Calls provider.async_fetch_station_name() directly so all providers work,
    not just the IE fuelcompare.ie provider.
    """
    provider_cls = PROVIDER_REGISTRY.get(provider_key)
    if provider_cls is None:
        return None
    try:
        session = async_get_clientsession(hass)
        if api_key and _takes_api_key(provider_cls):
            provider = provider_cls(station_id, api_key=api_key)
        else:
            provider = provider_cls(station_id)
        return await provider.async_fetch_station_name(session, station_id)
    except Exception as err:
        _LOGGER.warning("Failed to fetch station name for %s: %s", station_id, err)
    return None


class FuelCompareIEConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Fuel Compare."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow handler for this config entry."""
        return FuelCompareIEOptionsFlow(config_entry)

    def __init__(self) -> None:
        self._country: str = DEFAULT_COUNTRY
        self._provider_key: str = ""
        self._station_id: str = ""
        self._station_county: str = ""  # stored for county_search providers
        self._postal_code: str = ""  # for postal-code-centric providers (e.g. be_carbu)
        self._station_list: list[tuple[str, str]] = []  # for station picker
        self._station_url_map: dict[str, str] = {}  # station_id → provider page URL
        self._station_page_url: str = (
            ""  # URL for selected station (shown on name step)
        )
        self._show_on_map: bool = False
        self._latitude: float | None = None
        self._longitude: float | None = None
        self._radius_km: float = DEFAULT_RADIUS_KM
        self._suggested_name: str = ""
        self._api_key: str = ""  # optional API key for providers that require it
        # Set by async_step_station_picker when the station list comes back
        # empty for a location_search / county_search provider; consumed by
        # the next async_step_location / async_step_county call which
        # re-renders its form with this error key in `errors["base"]` so the
        # user can adjust coords/county without restarting the whole flow.
        self._pending_error: str = ""

    # ---- Step 1: country --------------------------------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select country. Auto-advance when only one country is available."""
        countries = _countries_from_registry()

        if len(countries) == 1:
            self._country = countries[0][0]
            return await self._async_step_provider()

        if user_input is not None:
            self._country = user_input[CONF_COUNTRY]
            return await self._async_step_provider()

        if not countries:
            return self.async_abort(reason="no_providers_for_country")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_COUNTRY, default=DEFAULT_COUNTRY): vol.In(
                        {code: label for code, label in countries}
                    ),
                }
            ),
        )

    # ---- Step 2: provider (auto-skipped when single provider) -------------------

    async def _async_step_provider(self) -> ConfigFlowResult:
        """Resolve provider, then dispatch to the correct config step for its mode."""
        providers = _providers_for_country(self._country)
        if not providers:
            return self.async_abort(reason="no_providers_for_country")
        elif len(providers) == 1:
            self._provider_key = providers[0][0]
        else:
            return await self.async_step_provider()

        return await self._dispatch_after_provider()

    async def _dispatch_after_provider(self) -> ConfigFlowResult:
        """Route to the appropriate step based on provider's STATION_LOOKUP_MODE."""
        provider_cls = PROVIDER_REGISTRY.get(self._provider_key)
        if not provider_cls:
            return await self.async_step_station()
        # Providers that require an account or API key get an extra step first
        if getattr(provider_cls, "REQUIRES_LOGIN", False) and not self._api_key:
            return await self.async_step_account()
        if getattr(provider_cls, "REQUIRES_API_KEY", False) and not self._api_key:
            return await self.async_step_api_key()
        mode = getattr(provider_cls, "STATION_LOOKUP_MODE", "manual_id")
        if mode == "county_search":
            return await self.async_step_county()
        if mode == "global_list":
            # Provider returns a fixed global list of stations/regions
            # (e.g. EU Oil Bulletin: 27 member states + aggregates).
            # No coordinates or county needed — go straight to the picker.
            return await self.async_step_station_picker()
        if (
            getattr(provider_cls, "CONFIG_MODE", None) == "location"
            or mode == "location_search"
        ):
            return await self.async_step_location()
        return await self.async_step_station()

    async def async_step_provider(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select data provider for the chosen country."""
        providers = _providers_for_country(self._country)

        if user_input is not None:
            self._provider_key = user_input[CONF_PROVIDER]
            return await self._dispatch_after_provider()

        return self.async_show_form(
            step_id="provider",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PROVIDER, default=providers[0][0]): vol.In(
                        {key: label for key, label in providers}
                    ),
                }
            ),
        )

    # ---- Step 3a: station ID (manual_id mode) -----------------------------------

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect an API key for providers that require authentication."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api_key = (user_input.get(CONF_API_KEY) or "").strip()
            if not api_key:
                errors[CONF_API_KEY] = "invalid_api_key"
            else:
                self._api_key = api_key
                return await self._dispatch_after_provider()

        provider_cls_for_key = PROVIDER_REGISTRY.get(self._provider_key)
        registration_url: str = getattr(
            provider_cls_for_key,
            "API_KEY_REGISTRATION_URL",
            "",
        )
        return self.async_show_form(
            step_id="api_key",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
            description_placeholders={"registration_url": registration_url},
            errors=errors,
        )

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect and check the account login for REQUIRES_LOGIN providers."""
        errors: dict[str, str] = {}
        provider_cls = PROVIDER_REGISTRY[self._provider_key]

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            error = await _login_error(self.hass, provider_cls, email, password)
            if error is None:
                # Stored like an API key; the provider splits it on the first ":".
                self._api_key = f"{email}:{password}"
                return await self._dispatch_after_provider()
            errors["base"] = error

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL): _EMAIL_SELECTOR,
                vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="account",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_EMAIL: user_input[CONF_EMAIL]} if user_input else {}
            ),
            description_placeholders={
                "registration_url": provider_cls.API_KEY_REGISTRATION_URL
            },
            errors=errors,
        )

    # ---- Step 3b: station ID (manual_id mode) -----------------------------------

    async def async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect and validate the station ID."""
        errors: dict[str, str] = {}

        if user_input is not None:
            station_id = user_input[CONF_STATION_ID].strip()

            if not station_id:
                errors[CONF_STATION_ID] = "invalid_station_id"

            if not errors:
                await self.async_set_unique_id(
                    f"{DOMAIN}_{self._provider_key}_{station_id}"
                )
                self._abort_if_unique_id_configured()

                self._station_id = station_id
                fetched = await _fetch_station_name(
                    self.hass, station_id, self._provider_key, self._api_key
                )
                self._suggested_name = fetched or f"Station {station_id[:8]}"
                return await self.async_step_name()

        provider_cls = PROVIDER_REGISTRY.get(self._provider_key)
        hint = provider_cls.STATION_ID_HINT if provider_cls else "Enter the station ID."
        return self.async_show_form(
            step_id="station",
            data_schema=vol.Schema({vol.Required(CONF_STATION_ID): str}),
            description_placeholders={"hint": hint},
            errors=errors,
        )

    # ---- Step 3b: county selector (county_search mode) --------------------------

    async def async_step_county(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select county — shown for providers with STATION_LOOKUP_MODE='county_search'."""
        if user_input is not None:
            self._station_county = user_input[CONF_STATION_COUNTY]
            return await self.async_step_station_picker()

        # Surface a no-stations-from-picker error on re-entry, then clear it.
        errors: dict[str, str] = {}
        if self._pending_error:
            errors["base"] = self._pending_error
            self._pending_error = ""

        # Build county list from the country. For IE use the 26 counties + all-Ireland.
        county_options = _counties_for_country(self._country)
        if not county_options:
            # No fixed county list for this country — fall back to a free-text
            # locality field. Used by name-search providers (e.g. Romania) whose
            # upstream resolves a typed locality name to a region on the fly,
            # rather than offering a fixed dropdown.
            return self.async_show_form(
                step_id="county",
                data_schema=vol.Schema({vol.Required(CONF_STATION_COUNTY): str}),
                errors=errors,
            )

        return self.async_show_form(
            step_id="county",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_STATION_COUNTY): vol.In(county_options),
                }
            ),
            errors=errors,
        )

    # ---- Step 3c: station picker (county_search / location_search mode) ---------

    async def async_step_station_picker(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a station from a live list — loaded from the provider."""
        errors: dict[str, str] = {}
        provider_cls = PROVIDER_REGISTRY.get(self._provider_key)

        if user_input is not None:
            station_id = user_input.get(CONF_STATION_ID, "")
            if not station_id:
                errors[CONF_STATION_ID] = "invalid_station_id"
            else:
                await self.async_set_unique_id(
                    f"{DOMAIN}_{self._provider_key}_{station_id}"
                )
                self._abort_if_unique_id_configured()
                self._station_id = station_id
                self._station_page_url = self._station_url_map.get(station_id, "")
                if user_input.get(CONF_SHOW_ON_MAP):
                    self._show_on_map = True
                fetched = await _fetch_station_name(
                    self.hass, station_id, self._provider_key, self._api_key
                )
                if not fetched:
                    picker_label = next(
                        (lbl for uid, lbl in self._station_list if uid == station_id),
                        None,
                    )
                    fetched = (
                        _name_from_picker_label(picker_label) if picker_label else None
                    )
                self._suggested_name = fetched or f"Station {station_id[:8]}"
                return await self.async_step_name()

        # Re-render path after a validation error (empty station_id submitted)
        # reuses the previously-loaded station list rather than refetching, so
        # users don't pay the upstream round-trip just to see the error
        # message redisplayed. Tightened to require both: (a) we got here from
        # a user submission, (b) the validation produced an error, AND
        # (c) we have a cached list from the first render. Without the
        # `errors` check the cache would also kick in on legitimate retries
        # where the user navigated back to this step expecting a fresh fetch.
        if user_input is not None and errors and self._station_list:
            station_list: list[tuple[str, str]] = self._station_list
        else:
            station_list = []
            if provider_cls:
                try:
                    session = async_get_clientsession(self.hass)
                    init_kwargs: dict[str, Any] = {}
                    if self._api_key and _takes_api_key(provider_cls):
                        init_kwargs["api_key"] = self._api_key
                    provider_instance = provider_cls("", **init_kwargs)
                    list_kwargs: dict[str, Any] = {"county": self._station_county}
                    if self._postal_code:
                        list_kwargs["postal_code"] = self._postal_code
                    if self._latitude is not None:
                        list_kwargs["lat"] = self._latitude
                    if self._longitude is not None:
                        list_kwargs["lng"] = self._longitude
                    list_kwargs["radius_km"] = self._radius_km
                    station_list = await provider_instance.async_list_stations(
                        session, **list_kwargs
                    )
                    self._station_url_map = {
                        uid: url
                        for uid, _ in station_list
                        if (url := provider_instance.get_station_page_url(uid))
                    }
                except Exception as err:
                    _LOGGER.warning("Failed to load station list: %s", err)

            if not getattr(provider_cls, "PRESERVE_PICKER_ORDER", False):
                station_list = sorted(station_list, key=lambda x: x[1].lower())
            self._station_list = station_list

        has_location_caps = (
            provider_cls is not None
            and {"latitude", "longitude"} <= provider_cls.CAPABILITIES
        )
        needs_station_id = (
            provider_cls is not None
            and getattr(provider_cls, "CONFIG_MODE", "station_id") == "station_id"
        )
        schema_dict: dict = {}
        if not station_list:
            mode = (
                getattr(provider_cls, "STATION_LOOKUP_MODE", "manual_id")
                if provider_cls
                else "manual_id"
            )
            # Order matters here. Each branch returns; the comments below
            # spell out why this exact ordering is necessary.
            #
            # 1. global_list — provider is expected to ALWAYS return its
            #    fixed list (EU member states, ORLEN wholesale, …). An
            #    empty list means the upstream is genuinely broken. Aborting
            #    is the only safe action because the user has no parameter
            #    to adjust. Must run BEFORE the silent-create branch below,
            #    which would otherwise jump to async_step_name with no
            #    station_id and create an unresolvable entry.
            if mode == "global_list":
                return self.async_abort(reason="no_stations_found_global")
            # 2. location_search / county_search — empty list means "no
            #    stations in the searched area". Loop back to the previous
            #    step with an error banner so the user can adjust
            #    coords/radius or pick a different county without
            #    restarting the flow.
            if mode == "location_search":
                self._pending_error = "no_stations_found_location"
                return await self.async_step_location()
            if mode == "county_search":
                self._pending_error = "no_stations_found"
                return await self.async_step_county()
            # 3. Silent-create — only reachable for non-list lookup modes
            #    (manual_id, country, etc.) that build their identity from
            #    earlier flow state instead of a station picker. Guarded by
            #    `unique_id` (must already have one) and `not
            #    needs_station_id` (CONFIG_MODE != "station_id"). Aborts on
            #    duplicate then creates the entry.
            if self.unique_id and not needs_station_id:
                self._abort_if_unique_id_configured()
                return await self.async_step_name()
            # 4. Fallback abort for any combination we don't recognise.
            return self.async_abort(reason="no_stations_found")
        schema_dict[vol.Required(CONF_STATION_ID)] = vol.In(
            {uid: label for uid, label in station_list}
        )
        if has_location_caps:
            schema_dict[vol.Optional(CONF_SHOW_ON_MAP, default=False)] = bool

        return self.async_show_form(
            step_id="station_picker",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    # ---- Step 3d: location (location_search mode) --------------------------------

    async def async_step_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect lat/lng and radius for location-based providers."""
        default_lat = self.hass.config.latitude
        default_lon = self.hass.config.longitude

        # Detect if the selected provider needs a postal code (e.g. be_carbu).
        provider_cls = PROVIDER_REGISTRY.get(self._provider_key)
        needs_postal = provider_cls is not None and getattr(
            provider_cls, "NEEDS_POSTAL_CODE", False
        )

        # Pre-fill prior values when this step is re-entered after an empty
        # station list (so the user only adjusts the radius), otherwise show
        # HA's home coords.
        prefill_lat = self._latitude if self._latitude is not None else default_lat
        prefill_lon = self._longitude if self._longitude is not None else default_lon
        prefill_radius = self._radius_km

        def _location_schema(
            lat: float, lon: float, radius: float, needs_pc: bool
        ) -> vol.Schema:
            schema_dict: dict = {
                vol.Required(CONF_LATITUDE, default=lat): vol.All(
                    vol.Coerce(float), vol.Range(min=-90, max=90)
                ),
                vol.Required(CONF_LONGITUDE, default=lon): vol.All(
                    vol.Coerce(float), vol.Range(min=-180, max=180)
                ),
                vol.Optional(CONF_RADIUS_KM, default=radius): vol.All(
                    vol.Coerce(float), vol.Range(min=0.1, max=500)
                ),
            }
            if needs_pc:
                schema_dict[vol.Optional(CONF_POSTAL_CODE, default="")] = str
            return vol.Schema(schema_dict)

        if user_input is not None:
            errors: dict[str, str] = {}
            try:
                self._latitude = float(user_input[CONF_LATITUDE])
                self._longitude = float(user_input[CONF_LONGITUDE])
                self._radius_km = float(
                    user_input.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM)
                )
            except (ValueError, TypeError):
                errors["base"] = "invalid_location"
                return self.async_show_form(
                    step_id="location",
                    data_schema=_location_schema(
                        prefill_lat, prefill_lon, prefill_radius, needs_postal
                    ),
                    errors=errors,
                )
            if needs_postal:
                self._postal_code = str(user_input.get(CONF_POSTAL_CODE) or "").strip()
            self._station_id = ""
            # 4 decimal places ≈ 11 m precision; stations closer than ~11 m share an entry_id
            unique = f"{DOMAIN}_{self._provider_key}_{self._latitude:.4f}_{self._longitude:.4f}"
            await self.async_set_unique_id(unique)
            # For location_search providers the station picker will overwrite the
            # unique_id with a station-based one, so aborting here would block the
            # user from picking a second station in the same area.  Only abort for
            # providers where lat/lng IS the final identity (global_list, pure
            # location-only providers with a single synthetic station).
            provider_cls_loc = provider_cls
            _lookup_mode = getattr(provider_cls_loc, "STATION_LOOKUP_MODE", "manual_id")
            if _lookup_mode != "location_search":
                self._abort_if_unique_id_configured()
            # Suggested name: set a location-based fallback here only for
            # providers that don't require a station ID (location-only).
            # Station-picker providers overwrite this after the user picks a station.
            _is_station_id_mode = (
                provider_cls_loc is not None
                and getattr(provider_cls_loc, "CONFIG_MODE", "station_id")
                == "station_id"
            )
            if not _is_station_id_mode:
                self._suggested_name = (
                    f"{_COUNTRY_NAMES.get(self._country, self._country)} "
                    f"({self._latitude:.3f}, {self._longitude:.3f})"
                )
            return await self.async_step_station_picker()

        # Surface a no-stations-from-picker error on re-entry, then clear it
        # so it doesn't stick across unrelated future re-renders.
        errors: dict[str, str] = {}
        if self._pending_error:
            errors["base"] = self._pending_error
            self._pending_error = ""

        return self.async_show_form(
            step_id="location",
            data_schema=_location_schema(
                prefill_lat, prefill_lon, prefill_radius, needs_postal
            ),
            errors=errors,
        )

    # ---- Step 4: confirm / edit name --------------------------------------------

    async def async_step_name(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm or edit the entry display name."""
        if user_input is not None:
            title = (user_input.get(CONF_NAME) or "").strip() or self._suggested_name
            data: dict[str, Any] = {
                CONF_COUNTRY: self._country,
                CONF_PROVIDER: self._provider_key,
                CONF_ENTITY_ID_SCHEME: ENTITY_ID_SCHEME_PROVIDER_SCOPED,
            }
            options: dict[str, Any] = {}
            if self._api_key:
                options[CONF_API_KEY] = self._api_key
            if self._show_on_map:
                options[CONF_SHOW_ON_MAP] = True
            if self._station_id:
                data[CONF_STATION_ID] = self._station_id
                if self._station_county:
                    data[CONF_STATION_COUNTY] = self._station_county
            if self._postal_code:
                data[CONF_POSTAL_CODE] = self._postal_code
            if self._station_page_url:
                data[CONF_STATION_PAGE_URL] = self._station_page_url
            if self._latitude is not None and self._longitude is not None:
                data[CONF_LATITUDE] = self._latitude
                data[CONF_LONGITUDE] = self._longitude
                options[CONF_RADIUS_KM] = self._radius_km
            return self.async_create_entry(title=title, data=data, options=options)

        schema_dict: dict = {
            vol.Optional(CONF_NAME, default=self._suggested_name): str,
        }

        return self.async_show_form(
            step_id="name",
            data_schema=vol.Schema(schema_dict),
        )


class FuelCompareIEOptionsFlow(OptionsFlowWithConfigEntry):
    """Handle options for Fuel Compare — preserves the API key across re-opens."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage options, pre-filling the existing API key and radius."""
        is_location_entry = CONF_LATITUDE in self.config_entry.data
        provider_key = self.config_entry.data.get(CONF_PROVIDER, LEGACY_DEAD_PROVIDER)
        provider_cls = PROVIDER_REGISTRY.get(provider_key)
        requires_api_key = getattr(provider_cls, "REQUIRES_API_KEY", False)
        requires_login = getattr(provider_cls, "REQUIRES_LOGIN", False)
        has_location_caps = (
            provider_cls is not None
            and {
                "latitude",
                "longitude",
            }
            <= provider_cls.CAPABILITIES
        )

        existing_key = self.config_entry.options.get(CONF_API_KEY, "")
        key_fields: dict = {}
        if requires_login:
            old_email, _, old_password = existing_key.partition(":")
            # Never prefill the password: schema defaults reach the browser.
            key_fields = {
                vol.Optional(CONF_EMAIL, default=old_email): _EMAIL_SELECTOR,
                vol.Optional(CONF_PASSWORD): _PASSWORD_SELECTOR,
            }
        elif requires_api_key:
            key_fields = {vol.Optional(CONF_API_KEY, default=existing_key): str}
        current_show_on_map = self.config_entry.options.get(CONF_SHOW_ON_MAP, False)

        if is_location_entry:
            current_radius = self.config_entry.options.get(
                CONF_RADIUS_KM,
                self.config_entry.data.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM),
            )
            schema_dict: dict = dict(key_fields)
            schema_dict[vol.Optional(CONF_RADIUS_KM, default=current_radius)] = vol.All(
                vol.Coerce(float), vol.Range(min=0.1, max=500)
            )
            if has_location_caps:
                schema_dict[
                    vol.Optional(CONF_SHOW_ON_MAP, default=current_show_on_map)
                ] = bool
        else:
            schema_dict = dict(key_fields)
            if has_location_caps:
                schema_dict[
                    vol.Optional(CONF_SHOW_ON_MAP, default=current_show_on_map)
                ] = bool
            # Non-location entries with no configurable options finalise immediately.
            if not schema_dict and user_input is None:
                return self.async_create_entry(data={})

        schema = vol.Schema(schema_dict)

        if user_input is not None:
            errors: dict[str, str] = {}
            if CONF_EMAIL in user_input:
                user_input = dict(user_input)
                email = user_input.pop(CONF_EMAIL).strip()
                # Blank password keeps the stored one.
                password = user_input.pop(CONF_PASSWORD, "") or old_password
                user_input[CONF_API_KEY] = f"{email}:{password}"
                # Only log in again when the credentials changed, so editing
                # the radius still works while the upstream is down.
                if user_input[CONF_API_KEY] != existing_key and (
                    error := await _login_error(
                        self.hass, provider_cls, email, password
                    )
                ):
                    errors["base"] = error
                    return self.async_show_form(
                        step_id="init",
                        data_schema=self.add_suggested_values_to_schema(
                            schema, {CONF_EMAIL: email}
                        ),
                        errors=errors,
                    )
            elif (
                CONF_API_KEY in user_input
                and not (user_input[CONF_API_KEY] or "").strip()
            ):
                errors[CONF_API_KEY] = "invalid_api_key"
                return self.async_show_form(
                    step_id="init", data_schema=schema, errors=errors
                )
            return self.async_create_entry(data=user_input)

        return self.async_show_form(step_id="init", data_schema=schema)
