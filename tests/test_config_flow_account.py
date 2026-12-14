"""Config/options flow tests for REQUIRES_LOGIN providers (Account step)."""

from __future__ import annotations

from typing import ClassVar
from unittest.mock import AsyncMock, patch

import pytest
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.fuelcompare_ie.const import (
    CONF_API_KEY,
    CONF_COUNTRY,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_PROVIDER,
    CONF_RADIUS_KM,
    CONF_STATION_ID,
    DOMAIN,
)
from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY
from custom_components.fuelcompare_ie.providers.base import (
    BaseProvider,
    ProviderAuthError,
    ProviderError,
)

_KEY = "cl_fake_login"
_EMAIL = "user@example.com"
_PASSWORD = "pa:ss"


class _FakeLoginProvider(BaseProvider):
    COUNTRY = "CL"
    PROVIDER_KEY = _KEY
    LABEL = "Fake Login Provider"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "manual_id"
    REQUIRES_LOGIN = True
    API_KEY_REGISTRATION_URL = "https://example.com/register"
    CURRENCY = "$"
    CAPABILITIES: frozenset = frozenset()

    validate = AsyncMock()
    seen_keys: ClassVar[list] = []

    def __init__(self, station_id: str, api_key: str | None = None, **kw) -> None:
        self.seen_keys.append(api_key)

    async def async_validate_login(self, session) -> None:
        await self.validate()

    async def async_fetch(self, session, station_id):
        return {}

    async def async_fetch_station_name(self, session, station_id):
        return None


@pytest.fixture(autouse=True)
def fake_provider():
    _FakeLoginProvider.validate = AsyncMock()
    _FakeLoginProvider.seen_keys = []
    PROVIDER_REGISTRY[_KEY] = _FakeLoginProvider
    yield _FakeLoginProvider
    PROVIDER_REGISTRY.pop(_KEY, None)


async def _to_account(hass: HomeAssistant) -> dict:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_COUNTRY: "CL"}
    )
    if result["step_id"] == "provider":
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PROVIDER: _KEY}
        )
    assert result["step_id"] == "account"
    return result


async def test_account_step_shown_and_creates_entry(
    hass: HomeAssistant, fake_provider
) -> None:
    result = await _to_account(hass)
    assert result["description_placeholders"] == {
        "registration_url": "https://example.com/register"
    }
    assert {str(k) for k in result["data_schema"].schema} == {
        CONF_EMAIL,
        CONF_PASSWORD,
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: f" {_EMAIL} ", CONF_PASSWORD: _PASSWORD}
    )
    assert result["step_id"] == "station"
    fake_provider.validate.assert_awaited_once()
    assert fake_provider.seen_keys == [f"{_EMAIL}:{_PASSWORD}"]

    with patch(
        "custom_components.fuelcompare_ie.config_flow._fetch_station_name",
        new_callable=AsyncMock,
        return_value="Station X",
    ) as fetch_name:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_STATION_ID: "s1"}
        )
    assert fetch_name.await_args.args[3] == f"{_EMAIL}:{_PASSWORD}"
    with patch(
        "custom_components.fuelcompare_ie.async_setup_entry",
        new_callable=AsyncMock,
        return_value=True,
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    assert result["options"][CONF_API_KEY] == f"{_EMAIL}:{_PASSWORD}"


@pytest.mark.parametrize(
    ("email", "password", "side_effect", "error"),
    [
        ("  ", _PASSWORD, None, "missing_login"),
        (_EMAIL, "", None, "missing_login"),
        (_EMAIL, "bad", ProviderAuthError("no"), "invalid_auth"),
        (_EMAIL, _PASSWORD, ProviderError("down"), "cannot_connect"),
    ],
)
async def test_account_step_errors(
    hass: HomeAssistant, fake_provider, email, password, side_effect, error
) -> None:
    fake_provider.validate.side_effect = side_effect
    result = await _to_account(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: email, CONF_PASSWORD: password}
    )
    assert result["step_id"] == "account"
    assert result["errors"] == {"base": error}
    suggested = {
        str(k): (k.description or {}).get("suggested_value")
        for k in result["data_schema"].schema
    }
    assert suggested == {CONF_EMAIL: email, CONF_PASSWORD: None}


async def test_fetch_station_name_passes_login(hass: HomeAssistant) -> None:
    from custom_components.fuelcompare_ie.config_flow import _fetch_station_name

    await _fetch_station_name(hass, "s1", _KEY, "a@b.c:pw")
    assert _FakeLoginProvider.seen_keys == ["a@b.c:pw"]


def _entry(hass: HomeAssistant, location: bool) -> MockConfigEntry:
    data = {CONF_PROVIDER: _KEY, CONF_STATION_ID: "s1"}
    if location:
        data |= {CONF_LATITUDE: -33.4, CONF_LONGITUDE: -70.6}
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=data,
        options={CONF_API_KEY: f"{_EMAIL}:{_PASSWORD}", CONF_RADIUS_KM: 5.0},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(
    "password_input", [{}, {CONF_PASSWORD: ""}, {CONF_PASSWORD: _PASSWORD}]
)
@pytest.mark.parametrize("location", [True, False])
async def test_options_prefills_and_skips_login_when_unchanged(
    hass: HomeAssistant, fake_provider, location, password_input
) -> None:
    entry = _entry(hass, location)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    keys = {str(k): k for k in result["data_schema"].schema}
    assert keys[CONF_EMAIL].default() == _EMAIL
    assert keys[CONF_PASSWORD].default is vol.UNDEFINED
    assert CONF_API_KEY not in keys
    assert _PASSWORD not in repr(result["data_schema"].schema)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_EMAIL: _EMAIL, **password_input}
    )
    assert result["type"] == "create_entry"
    assert result["data"][CONF_API_KEY] == f"{_EMAIL}:{_PASSWORD}"
    assert CONF_EMAIL not in result["data"] and CONF_PASSWORD not in result["data"]
    fake_provider.validate.assert_not_awaited()


async def test_options_changed_login_is_validated(
    hass: HomeAssistant, fake_provider
) -> None:
    entry = _entry(hass, True)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_EMAIL: "new@example.com", CONF_PASSWORD: "pw2"}
    )
    assert result["type"] == "create_entry"
    assert result["data"][CONF_API_KEY] == "new@example.com:pw2"
    fake_provider.validate.assert_awaited_once()


@pytest.mark.parametrize(
    ("email", "password", "side_effect", "error"),
    [
        ("", "", None, "missing_login"),
        (_EMAIL, "bad", ProviderAuthError("no"), "invalid_auth"),
        ("new@example.com", "", ProviderError("down"), "cannot_connect"),
    ],
)
async def test_options_login_errors(
    hass: HomeAssistant, fake_provider, email, password, side_effect, error
) -> None:
    fake_provider.validate.side_effect = side_effect
    entry = _entry(hass, True)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_EMAIL: email, CONF_PASSWORD: password}
    )
    assert result["type"] == "form"
    assert result["errors"] == {"base": error}
    suggested = {
        str(k): (k.description or {}).get("suggested_value")
        for k in result["data_schema"].schema
    }
    assert suggested[CONF_EMAIL] == email
    assert suggested[CONF_PASSWORD] is None
    assert entry.options[CONF_API_KEY] == f"{_EMAIL}:{_PASSWORD}"
