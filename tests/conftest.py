"""Root conftest for FuelCompare.ie tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.fuelcompare_ie.const import CONF_STATION_ID, DOMAIN

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


@pytest.fixture
def mock_station_id() -> str:
    """Return a test station ID."""
    return "12345"


@pytest.fixture
def mock_config_entry(mock_station_id: str) -> MockConfigEntry:
    """Create a mock config entry."""
    return MockConfigEntry(
        version=1,
        domain=DOMAIN,
        title=f"Station {mock_station_id}",
        data={CONF_STATION_ID: mock_station_id},
        entry_id="test_entry_id",
        unique_id=f"{DOMAIN}_{mock_station_id}",
    )


@pytest.fixture(autouse=True)
def _clear_it_mase_csv_cache():
    """Isolate tests from it_mase's module-level daily CSV cache."""
    from custom_components.fuelcompare_ie.providers import it_mase

    it_mase._CSV_CACHE.clear()
    it_mase._CSV_LOCKS.clear()
    it_mase._CSV_FAILED.clear()
    yield
    it_mase._CSV_CACHE.clear()
    it_mase._CSV_LOCKS.clear()
    it_mase._CSV_FAILED.clear()


@pytest.fixture(autouse=True)
def _clear_cl_caches():
    """Isolate tests from the Chilean providers' module-level feed caches."""
    import asyncio

    from custom_components.fuelcompare_ie.providers import cl_cne, cl_copec

    for mod in (cl_cne, cl_copec):
        mod._cache = None
        mod._lock = asyncio.Lock()
    cl_copec._failed_at = None
    yield
    for mod in (cl_cne, cl_copec):
        mod._cache = None
    cl_copec._failed_at = None
