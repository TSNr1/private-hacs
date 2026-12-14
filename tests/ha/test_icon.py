"""The update entity shows the icon of the managed integration when it can."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from test_update import branch_repo, make_client, setup_integration, update_entity

MODULE = "custom_components.private_hacs.update"
OWN = "/api/brands/integration/foo/icon.png"


def put_icon(hass: HomeAssistant, name: str = "foo") -> None:
    brand = Path(hass.config.path("custom_components", name, "brand"))
    brand.mkdir(parents=True, exist_ok=True)
    (brand / "icon.png").write_bytes(b"png")


async def picture(hass: HomeAssistant, *, version: str, known: dict, hass_storage) -> str:
    with (
        patch(f"{MODULE}.HA_VERSION", version),
        patch(f"{MODULE}.async_get_custom_components", AsyncMock(return_value=known)),
    ):
        await setup_integration(hass, hass_storage, [branch_repo()], make_client())
        await hass.async_block_till_done()
    return hass.states.get(update_entity(hass)).attributes["entity_picture"]


async def test_own_icon_is_used(hass: HomeAssistant, hass_storage):
    put_icon(hass)
    assert await picture(hass, version="2026.3.0", known={"foo": object()}, hass_storage=hass_storage) == OWN


async def test_newer_versions_count_too(hass: HomeAssistant, hass_storage):
    put_icon(hass)
    assert await picture(hass, version="2026.12.1", known={"foo": object()}, hass_storage=hass_storage) == OWN


async def test_older_home_assistant_keeps_the_default(hass: HomeAssistant, hass_storage):
    put_icon(hass)
    result = await picture(hass, version="2026.2.3", known={"foo": object()}, hass_storage=hass_storage)
    assert "foo" not in result


async def test_integration_without_icon_keeps_the_default(hass: HomeAssistant, hass_storage):
    result = await picture(hass, version="2026.3.0", known={"foo": object()}, hass_storage=hass_storage)
    assert "foo" not in result
    assert "private_hacs" in result


async def test_integration_not_known_to_home_assistant_yet_keeps_the_default(
    hass: HomeAssistant, hass_storage
):
    put_icon(hass)
    result = await picture(hass, version="2026.3.0", known={}, hass_storage=hass_storage)
    assert "foo" not in result


async def test_icon_appears_after_the_files_change(hass: HomeAssistant, hass_storage):
    with (
        patch(f"{MODULE}.HA_VERSION", "2026.3.0"),
        patch(f"{MODULE}.async_get_custom_components", AsyncMock(return_value={"foo": object()})),
    ):
        entry = await setup_integration(hass, hass_storage, [branch_repo()], make_client())
        entity_id = update_entity(hass)
        assert "foo" not in hass.states.get(entity_id).attributes["entity_picture"]

        put_icon(hass)
        from custom_components.private_hacs.const import DOMAIN

        hass.data[DOMAIN][entry.entry_id]["manager"]._notify_changed()
        await hass.async_block_till_done()
        assert hass.states.get(entity_id).attributes["entity_picture"] == OWN
