"""Fixtures for tests that run inside a Home Assistant test instance."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/private_hacs."""
    yield
