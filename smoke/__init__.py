"""Smoke tests — providers vs. real upstream APIs.

Skipped by default. Enable with FUELCOMPARE_RUN_SMOKE=1.

These live OUTSIDE tests/ to avoid inheriting
pytest-homeassistant, which installs a process-wide
socket block that smoke tests need to bypass.

Run with:

    FUELCOMPARE_RUN_SMOKE=1 pytest smoke -p no:pytest_homeassistant -p no:respx --no-cov -v
"""
