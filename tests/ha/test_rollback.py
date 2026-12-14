"""Rollback, backup and diagnostics (real HA test instance)."""
from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_update import (
    SHA_A,
    SHA_B,
    branch_repo,
    make_client,
    make_tarball,
    setup_integration,
    update_entity,
)

from custom_components.private_hacs.const import DOMAIN
from custom_components.private_hacs.diagnostics import (
    async_get_config_entry_diagnostics,
)

NEW = {"custom_components/foo/__init__.py": b"# new", "custom_components/foo/manifest.json": b'{"version": "2"}'}
OLD = {"custom_components/foo/__init__.py": b"# old", "custom_components/foo/manifest.json": b'{"version": "1"}'}


def restore_button(hass, key="owner/repo"):
    return er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, f"{DOMAIN}_restore_{key}"
    )


def foo_file(hass: HomeAssistant, base: str = "custom_components") -> str:
    return Path(hass.config.path(base, "foo", "__init__.py")).read_text()


async def install_old_then_new(hass: HomeAssistant, hass_storage):
    """Install OLD (SHA_A) and then NEW (SHA_B) through the service."""
    client = make_client(
        get_branch_commit=SHA_A, download_tarball=make_tarball(OLD)
    )
    entry = await setup_integration(
        hass,
        hass_storage,
        [branch_repo(installed_version=None, installed_sha=None)],
        client,
    )
    await hass.services.async_call(DOMAIN, "install", {"full_name": "owner/repo"}, blocking=True)
    client.get_branch_commit.return_value = SHA_B
    client.download_tarball.return_value = make_tarball(NEW)
    await hass.services.async_call(DOMAIN, "install", {"full_name": "owner/repo"}, blocking=True)
    await hass.async_block_till_done()
    return entry, client


async def test_first_install_has_nothing_to_restore(hass: HomeAssistant, hass_storage):
    client = make_client(get_branch_commit=SHA_A, download_tarball=make_tarball(OLD))
    await setup_integration(
        hass, hass_storage, [branch_repo(installed_version=None, installed_sha=None)], client
    )
    await hass.services.async_call(DOMAIN, "install", {"full_name": "owner/repo"}, blocking=True)
    await hass.async_block_till_done()

    button = restore_button(hass)
    assert button is not None
    assert hass.states.get(button).state == "unavailable"
    with pytest.raises(HomeAssistantError, match="No previous version"):
        await hass.services.async_call(DOMAIN, "rollback", {"full_name": "owner/repo"}, blocking=True)


async def test_update_keeps_the_old_version_and_enables_the_button(
    hass: HomeAssistant, hass_storage
):
    await install_old_then_new(hass, hass_storage)

    assert foo_file(hass) == "# new"
    assert foo_file(hass, ".private_hacs_backups") == "# old"
    state = hass.states.get(restore_button(hass))
    assert state.state != "unavailable"
    assert state.attributes["previous_version"] == "main@aaaaaaa"
    update = hass.states.get(update_entity(hass))
    assert update.attributes["previous_version"] == "main@aaaaaaa"


async def test_button_restores_the_previous_version_and_asks_for_a_restart(
    hass: HomeAssistant, hass_storage
):
    await install_old_then_new(hass, hass_storage)
    ir.async_get(hass).async_delete(DOMAIN, "restart_required_foo")

    await hass.services.async_call(
        "button", "press", {"entity_id": restore_button(hass)}, blocking=True
    )
    await hass.async_block_till_done()

    assert foo_file(hass) == "# old"
    assert foo_file(hass, ".private_hacs_backups") == "# new"
    assert hass.states.get(update_entity(hass)).attributes["installed_version"] == "main@aaaaaaa"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_foo")
    assert issue is not None
    assert issue.translation_placeholders["version"] == "main"


async def test_rollback_twice_goes_forward_again(hass: HomeAssistant, hass_storage):
    await install_old_then_new(hass, hass_storage)
    for _ in range(2):
        await hass.services.async_call(DOMAIN, "rollback", {"full_name": "owner/repo"}, blocking=True)
        await hass.async_block_till_done()

    assert foo_file(hass) == "# new"
    state = hass.states.get(update_entity(hass))
    assert state.attributes["installed_version"] == "main@bbbbbbb"
    assert state.attributes["previous_version"] == "main@aaaaaaa"


async def test_reinstalling_the_same_version_keeps_the_older_backup(
    hass: HomeAssistant, hass_storage
):
    await install_old_then_new(hass, hass_storage)
    await hass.services.async_call(DOMAIN, "install", {"full_name": "owner/repo"}, blocking=True)
    await hass.async_block_till_done()

    assert foo_file(hass, ".private_hacs_backups") == "# old"
    state = hass.states.get(update_entity(hass))
    assert state.attributes["previous_version"] == "main@aaaaaaa"


async def test_failed_rollback_keeps_everything(hass: HomeAssistant, hass_storage):
    await install_old_then_new(hass, hass_storage)
    Path(hass.config.path(".private_hacs_backups", "foo")).rename(
        hass.config.path(".private_hacs_backups", "gone")
    )

    with pytest.raises(HomeAssistantError, match="Rollback failed"):
        await hass.services.async_call(DOMAIN, "rollback", {"full_name": "owner/repo"}, blocking=True)

    assert foo_file(hass) == "# new"
    assert hass.states.get(update_entity(hass)).attributes["installed_version"] == "main@bbbbbbb"


async def test_removing_the_repository_removes_button_and_backup(
    hass: HomeAssistant, hass_storage
):
    await install_old_then_new(hass, hass_storage)
    button = restore_button(hass)
    assert button is not None

    await hass.services.async_call(
        DOMAIN, "remove_repository", {"full_name": "owner/repo"}, blocking=True
    )
    await hass.async_block_till_done()

    assert restore_button(hass) is None
    assert hass.states.get(button) is None
    assert not Path(hass.config.path(".private_hacs_backups", "foo")).exists()


async def test_rollback_of_an_unknown_repository_is_an_error(hass: HomeAssistant, hass_storage):
    await setup_integration(hass, hass_storage, [], make_client())
    with pytest.raises(HomeAssistantError, match="not tracked"):
        await hass.services.async_call(DOMAIN, "rollback", {"full_name": "a/b"}, blocking=True)


async def test_diagnostics_hide_the_token(hass: HomeAssistant, hass_storage):
    entry, _ = await install_old_then_new(hass, hass_storage)

    data = await async_get_config_entry_diagnostics(hass, entry)

    assert data["entry"]["data"] == {"github_token": "**REDACTED**"}
    repo = data["repositories"][0]
    assert repo["full_name"] == "Owner/Repo"
    assert repo["can_rollback"] is True
    assert repo["files"]["installed_manifest_version"] == "2"
    assert repo["files"]["backup_manifest_version"] == "1"
    assert data["home_assistant"]


async def test_diagnostics_without_repositories(hass: HomeAssistant, hass_storage):
    entry = await setup_integration(hass, hass_storage, [], make_client())
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["repositories"] == []
    assert isinstance(entry, MockConfigEntry)
