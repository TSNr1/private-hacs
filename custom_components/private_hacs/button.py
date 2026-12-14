"""Button: check all tracked repositories for updates."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .manager import PrivateHacsManager


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    manager: PrivateHacsManager = hass.data[DOMAIN][entry.entry_id]["manager"]
    async_add_entities([CheckUpdatesButton(entry, manager)])


class CheckUpdatesButton(ButtonEntity):
    """Ask GitHub whether the tracked repositories have newer versions."""

    _attr_has_entity_name = True
    _attr_translation_key = "check_updates"
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, manager: PrivateHacsManager) -> None:
        self._manager = manager
        self._attr_unique_id = f"{entry.entry_id}_check_updates"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Private HACS",
            manufacturer="Private HACS",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_press(self) -> None:
        await self._manager.async_check_updates()
