"""Update entities, update check, repair issue and button (real HA test instance)."""
from __future__ import annotations

import io
import tarfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    device_registry as dr,
)
from homeassistant.helpers import (
    entity_registry as er,
)
from homeassistant.helpers import (
    issue_registry as ir,
)
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.private_hacs.const import (
    CONF_GITHUB_TOKEN,
    DOMAIN,
    STORAGE_KEY,
)
from custom_components.private_hacs.github import (
    GitHubAuthError,
    GitHubRateLimitError,
)
from custom_components.private_hacs.repairs import async_create_fix_flow

SHA_A = "a" * 40
SHA_B = "b" * 40


def branch_repo(**extra):
    return {
        "full_name": "Owner/Repo",
        "ref_type": "branch",
        "ref": "main",
        "integration_name": "foo",
        "installed_version": "main",
        "installed_sha": SHA_A,
        **extra,
    }


def release_repo(**extra):
    return {
        "full_name": "Owner/Rel",
        "ref_type": "release",
        "ref": None,
        "integration_name": "bar",
        "installed_version": "v1.0.0",
        "installed_sha": SHA_A,
        **extra,
    }


def make_client(**results):
    client = MagicMock()
    defaults = {
        "verify_token": {"login": "me"},
        "get_repo": {},
        "get_latest_release": None,
        "get_tag_commit": None,
        "get_branch_commit": None,
        "download_tarball": b"",
    }
    defaults.update(results)
    for name, value in defaults.items():
        setattr(client, name, AsyncMock(return_value=value))
    return client


def make_tarball(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        top = tarfile.TarInfo("owner-repo-abc")
        top.type = tarfile.DIRTYPE
        tf.addfile(top)
        for name, content in files.items():
            info = tarfile.TarInfo(f"owner-repo-abc/{name}")
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    return buf.getvalue()


async def setup_integration(hass, hass_storage, repos, client):
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"repositories": repos},
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_GITHUB_TOKEN: "token"},
        unique_id=DOMAIN,
        title="Private HACS",
    )
    entry.add_to_hass(hass)
    with patch("custom_components.private_hacs.GitHubClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def update_entity(hass, key="owner/repo"):
    return er.async_get(hass).async_get_entity_id("update", DOMAIN, f"{DOMAIN}_{key}")


async def check(hass, **data):
    await hass.services.async_call(
        DOMAIN, "check_updates", data, blocking=True
    )
    await hass.async_block_till_done()


async def test_entities_start_unknown_without_network(hass: HomeAssistant, hass_storage):
    client = make_client()
    await setup_integration(hass, hass_storage, [branch_repo()], client)

    entity_id = update_entity(hass)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state.state == "unknown"
    assert state.attributes["installed_version"] == "main@aaaaaaa"
    assert state.attributes["title"] == "foo"
    # Nothing but the token check at startup: no background polling.
    client.get_branch_commit.assert_not_called()
    client.get_latest_release.assert_not_called()


async def test_check_finds_branch_update(hass: HomeAssistant, hass_storage):
    client = make_client(get_branch_commit=SHA_B)
    await setup_integration(hass, hass_storage, [branch_repo()], client)

    await check(hass)

    state = hass.states.get(update_entity(hass))
    assert state.state == "on"
    assert state.attributes["installed_version"] == "main@aaaaaaa"
    assert state.attributes["latest_version"] == "main@bbbbbbb"
    saved = hass_storage[STORAGE_KEY]["data"]["repositories"][0]
    assert saved["latest_sha"] == SHA_B
    assert saved["last_checked"]


async def test_check_without_update(hass: HomeAssistant, hass_storage):
    client = make_client(get_branch_commit=SHA_A)
    await setup_integration(hass, hass_storage, [branch_repo()], client)

    await check(hass)

    state = hass.states.get(update_entity(hass))
    assert state.state == "off"
    assert state.attributes["latest_version"] == state.attributes["installed_version"]


async def test_check_finds_release_update(hass: HomeAssistant, hass_storage):
    client = make_client(get_latest_release={"tag_name": "v1.1.0"})
    await setup_integration(hass, hass_storage, [release_repo()], client)

    await check(hass, full_name="owner/rel")

    state = hass.states.get(update_entity(hass, "owner/rel"))
    assert state.state == "on"
    assert state.attributes["installed_version"] == "v1.0.0"
    assert state.attributes["latest_version"] == "v1.1.0"
    assert state.attributes["release_url"] == "https://github.com/Owner/Rel/releases/tag/v1.1.0"


async def test_pinned_commit_never_has_update(hass: HomeAssistant, hass_storage):
    repo = branch_repo(ref_type="commit", ref=SHA_A, installed_version=SHA_A[:7])
    client = make_client()
    await setup_integration(hass, hass_storage, [repo], client)

    await check(hass)

    assert hass.states.get(update_entity(hass)).state == "off"


async def test_rate_limit_is_reported_and_state_kept(hass: HomeAssistant, hass_storage):
    client = make_client()
    client.get_branch_commit = AsyncMock(side_effect=GitHubRateLimitError("limit"))
    await setup_integration(hass, hass_storage, [branch_repo()], client)

    with pytest.raises(HomeAssistantError, match="rate limit"):
        await check(hass)

    assert hass.states.get(update_entity(hass)).state == "unknown"


async def test_auth_error_is_reported(hass: HomeAssistant, hass_storage):
    client = make_client()
    client.get_branch_commit = AsyncMock(side_effect=GitHubAuthError("nope"))
    await setup_integration(hass, hass_storage, [branch_repo()], client)

    with pytest.raises(HomeAssistantError, match="token"):
        await check(hass)


async def test_install_through_update_entity_creates_restart_issue(
    hass: HomeAssistant, hass_storage
):
    client = make_client(
        get_branch_commit=SHA_B,
        download_tarball=make_tarball({"custom_components/foo/__init__.py": b"# new"}),
    )
    await setup_integration(hass, hass_storage, [branch_repo()], client)
    await check(hass)
    entity_id = update_entity(hass)
    assert hass.states.get(entity_id).state == "on"

    await hass.services.async_call(
        "update", "install", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == "off"
    assert state.attributes["installed_version"] == "main@bbbbbbb"
    installed = Path(hass.config.path("custom_components", "foo", "__init__.py"))
    assert installed.read_text() == "# new"

    issue = ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_foo")
    assert issue is not None
    assert issue.is_fixable
    assert not issue.is_persistent
    assert issue.translation_key == "restart_required"
    assert issue.translation_placeholders["integration"] == "foo"


async def test_failed_install_keeps_old_version_and_state(hass: HomeAssistant, hass_storage):
    client = make_client(get_branch_commit=SHA_B, download_tarball=b"broken")
    await setup_integration(hass, hass_storage, [branch_repo()], client)
    await check(hass)
    entity_id = update_entity(hass)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "update", "install", {"entity_id": entity_id}, blocking=True
        )
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == "on"
    assert state.attributes["installed_version"] == "main@aaaaaaa"
    assert state.attributes["in_progress"] is False
    assert ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_foo") is None


async def test_restart_repair_flow_restarts_home_assistant(hass: HomeAssistant):
    restart_calls = async_mock_service(hass, "homeassistant", "restart")
    flow = await async_create_fix_flow(hass, "restart_required_foo", None)
    flow.hass = hass
    flow.handler = DOMAIN
    flow.flow_id = "flow"

    form = await flow.async_step_init()
    assert form["type"] == "form"
    assert form["step_id"] == "confirm"
    assert not restart_calls

    done = await flow.async_step_confirm({})
    await hass.async_block_till_done()
    assert done["type"] == "create_entry"
    assert len(restart_calls) == 1


async def test_adding_and_removing_a_repository_adds_and_removes_entities(
    hass: HomeAssistant, hass_storage
):
    client = make_client()
    await setup_integration(hass, hass_storage, [], client)
    assert update_entity(hass) is None

    await hass.services.async_call(
        DOMAIN,
        "add_repository",
        {"full_name": "https://github.com/Owner/Repo", "ref_type": "branch", "ref": "main"},
        blocking=True,
    )
    await hass.async_block_till_done()
    entity_id = update_entity(hass)
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "unknown"
    dev_reg = dr.async_get(hass)
    assert dev_reg.async_get_device(identifiers={(DOMAIN, "owner/repo")}) is not None

    await hass.services.async_call(
        DOMAIN, "remove_repository", {"full_name": "owner/repo"}, blocking=True
    )
    await hass.async_block_till_done()
    assert update_entity(hass) is None
    assert hass.states.get(entity_id) is None
    assert dev_reg.async_get_device(identifiers={(DOMAIN, "owner/repo")}) is None


async def test_remove_clears_restart_issue(hass: HomeAssistant, hass_storage):
    client = make_client(
        get_branch_commit=SHA_B,
        download_tarball=make_tarball({"custom_components/foo/__init__.py": b""}),
    )
    await setup_integration(hass, hass_storage, [branch_repo()], client)
    await hass.services.async_call(
        DOMAIN, "install", {"full_name": "owner/repo"}, blocking=True
    )
    assert ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_foo")

    await hass.services.async_call(
        DOMAIN, "remove_repository", {"full_name": "owner/repo"}, blocking=True
    )
    assert ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_foo") is None


async def test_button_runs_the_check(hass: HomeAssistant, hass_storage):
    client = make_client(get_branch_commit=SHA_B)
    entry = await setup_integration(hass, hass_storage, [branch_repo()], client)
    button_id = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, f"{entry.entry_id}_check_updates"
    )
    assert button_id is not None

    await hass.services.async_call(
        "button", "press", {"entity_id": button_id}, blocking=True
    )
    await hass.async_block_till_done()

    client.get_branch_commit.assert_awaited_once()
    assert hass.states.get(update_entity(hass)).state == "on"


async def test_reload_keeps_entities(hass: HomeAssistant, hass_storage):
    client = make_client(get_branch_commit=SHA_B)
    entry = await setup_integration(hass, hass_storage, [branch_repo()], client)
    await check(hass)

    with patch("custom_components.private_hacs.GitHubClient", return_value=client):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    # The last check result survives the reload, no new GitHub request needed.
    assert hass.states.get(update_entity(hass)).state == "on"
    assert client.get_branch_commit.await_count == 1
