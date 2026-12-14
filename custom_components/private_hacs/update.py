"""Update entities: one per tracked repository."""
from __future__ import annotations

from typing import Any

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, REF_TYPE_RELEASE, SIGNAL_REPOS_CHANGED
from .manager import PrivateHacsManager
from .repository import Repository


def _unique_id(key: str) -> str:
    return f"{DOMAIN}_{key}"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    manager: PrivateHacsManager = hass.data[DOMAIN][entry.entry_id]["manager"]
    known: set[str] = set()

    @callback
    def _sync() -> None:
        """Add entities for new repositories, drop those of removed ones."""
        current = {repo.key for repo in manager.store.all()}
        new = [
            PrivateHacsUpdateEntity(manager, key) for key in sorted(current - known)
        ]
        known.intersection_update(current)
        known.update(current)
        if new:
            async_add_entities(new)
        _remove_stale(hass, entry, current)

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_REPOS_CHANGED, _sync))
    _sync()


@callback
def _remove_stale(hass: HomeAssistant, entry: ConfigEntry, keys: set[str]) -> None:
    ent_reg = er.async_get(hass)
    wanted_ids = {_unique_id(key) for key in keys}
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.domain == "update" and ent.unique_id not in wanted_ids:
            ent_reg.async_remove(ent.entity_id)

    dev_reg = dr.async_get(hass)
    keep_devices = keys | {entry.entry_id}
    for dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        names = {ident[1] for ident in dev.identifiers if ident[0] == DOMAIN}
        if names and not names & keep_devices:
            dev_reg.async_remove_device(dev.id)


class PrivateHacsUpdateEntity(UpdateEntity):
    """Installed vs. latest version of one tracked repository.

    The latest version comes from the last update check (button or service);
    until then the state is unknown. Nothing is polled in the background.
    """

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_supported_features = UpdateEntityFeature.INSTALL

    def __init__(self, manager: PrivateHacsManager, key: str) -> None:
        self._manager = manager
        self._key = key
        repo = self._repo
        assert repo is not None
        self._attr_unique_id = _unique_id(key)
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
        return self._repo is not None

    @property
    def title(self) -> str | None:
        repo = self._repo
        return repo.integration_name if repo else None

    @property
    def installed_version(self) -> str | None:
        repo = self._repo
        return repo.installed_label if repo else None

    @property
    def latest_version(self) -> str | None:
        repo = self._repo
        if repo is None or not repo.checked:
            return None
        if not repo.update_available:
            return repo.installed_label
        return repo.latest_label

    @property
    def release_url(self) -> str | None:
        repo = self._repo
        if repo and repo.ref_type == REF_TYPE_RELEASE and repo.latest_version:
            return f"https://github.com/{repo.full_name}/releases/tag/{repo.latest_version}"
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        repo = self._repo
        if repo is None:
            return None
        return {
            "repository": repo.full_name,
            "ref_type": repo.ref_type,
            "ref": repo.ref,
            "last_checked": repo.last_checked,
            "previous_version": repo.previous_label,
        }

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install the tracked ref. A restart is needed to load the new code."""
        self._attr_in_progress = True
        self.async_write_ha_state()
        try:
            await self._manager.install_or_update(self._key)
        finally:
            self._attr_in_progress = False
            self.async_write_ha_state()
