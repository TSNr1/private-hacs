"""Fixtures for tests that run inside a Home Assistant test instance."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/private_hacs."""
    yield


@pytest.fixture(autouse=True)
def clean_config_dir(hass):
    """The test config folder is shared: remove what installs leave behind."""
    config = Path(hass.config.path())
    targets = [
        config / "custom_components" / "foo",
        config / "custom_components" / "bar",
        config / ".private_hacs_backups",
    ]

    def wipe() -> None:
        for target in targets:
            shutil.rmtree(target, ignore_errors=True)

    wipe()
    yield
    wipe()
