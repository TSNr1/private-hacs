"""Diagnostics download for Private HACS (the token is redacted)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant

from .const import CONF_GITHUB_TOKEN, DOMAIN

TO_REDACT = {CONF_GITHUB_TOKEN, "token", "authorization"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return the tracked repositories and what is on disk, without secrets."""
    manager = hass.data[DOMAIN][entry.entry_id]["manager"]
    files = await manager.async_describe_files()
    repositories = []
    for repo in manager.store.all():
        data = repo.to_dict()
        data["update_available"] = repo.update_available
        data["can_rollback"] = repo.can_rollback
        data["files"] = files.get(repo.full_name)
        repositories.append(data)
    return {
        "home_assistant": HA_VERSION,
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "repositories": repositories,
    }
