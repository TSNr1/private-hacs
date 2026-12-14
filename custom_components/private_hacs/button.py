"""Buttons: check for updates, and restore the previous version of a repository."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SIGNAL_REPOS_CHANGED
from .manager import PrivateHacsManager
from .repository import Repository

_RESTORE_PREFIX = f"{DOMAIN}_restore_"


def _restore_unique_id(key: str) -> str:
    return f"{_RESTORE_PREFIX}{key}"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    manager: PrivateHacsManager = hass.data[DOMAIN][entry.entry_id]["manager"]
    async_add_entities([CheckUpdatesButton(entry, manager)])
    known: set[str] = set()

    @callback
    def _sync() -> None:
        """One restore button per repository; drop those of removed ones."""
        current = {repo.key for repo in manager.store.all()}
        new = [RestorePreviousButton(manager, key) for key in sorted(current - known)]
        known.intersection_update(current)
        known.update(current)
        if new:
            async_add_entities(new)
        ent_reg = er.async_get(hass)
        wanted = {_restore_unique_id(key) for key in current}
        for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
            if (
                ent.domain == "button"
                and ent.unique_id.startswith(_RESTORE_PREFIX)
                and ent.unique_id not in wanted
            ):
                ent_reg.async_remove(ent.entity_id)

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_REPOS_CHANGED, _sync))
    _sync()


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


class RestorePreviousButton(ButtonEntity):
    """Go back to the version that the last install replaced.

    Only available while a replaced version is kept. Pressing it again goes
    forward again, because the version that is installed becomes the backup.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "restore_previous"
    _attr_should_poll = False

    def __init__(self, manager: PrivateHacsManager, key: str) -> None:
        self._manager = manager
        self._key = key
        repo = self._repo
        assert repo is not None
        self._attr_unique_id = _restore_unique_id(key)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=repo.full_name,
            manufacturer="GitHub",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def _repo(self) -> Repository | None:
        return self._manager.store.get(self._key)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_REPOS_CHANGED, self.async_write_ha_state
            )
        )

    @property
    def available(self) -> bool:
        repo = self._repo
        return repo is not None and repo.can_rollback

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        repo = self._repo
        return {"previous_version": repo.previous_label if repo else None}

    async def async_press(self) -> None:
        await self._manager.rollback(self._key)

