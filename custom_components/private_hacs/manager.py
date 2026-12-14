"""Repository management — shared by services and the OptionsFlow."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    ISSUE_RESTART_PREFIX,
    REF_TYPE_BRANCH,
    REF_TYPE_COMMIT,
    REF_TYPE_RELEASE,
    REF_TYPE_TAG,
    SIGNAL_REPOS_CHANGED,
)
from .github import (
    GitHubAuthError,
    GitHubClient,
    GitHubError,
    GitHubNotFoundError,
    GitHubRateLimitError,
)
from .installer import (
    InstallerError,
    install_from_tarball,
    remove_integration,
    validate_integration_name,
)
from .repository import Repository
from .store import RepositoryStore

_LOGGER = logging.getLogger(__name__)

# Matches "owner/repo", "github.com/owner/repo", "https://github.com/owner/repo[.git]",
# "git@github.com:owner/repo[.git]". Trailing slashes / .git tolerated.
_REPO_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:github\.com[:/])?"
    r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)"
    r"/"
    r"(?P<repo>[A-Za-z0-9._-]+?)"
    r"(?:\.git)?/?$"
)


class PrivateHacsManager:
    """Operations on the repository registry + custom_components/ directory."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: GitHubClient,
        store: RepositoryStore,
    ) -> None:
        self.hass = hass
        self.client = client
        self.store = store

    @property
    def _custom_components_dir(self) -> Path:
        return Path(self.hass.config.path("custom_components"))

    @staticmethod
    def parse_repo_input(value: str) -> str:
        """Normalize user-supplied repo references to 'owner/repo'."""
        cleaned = value.strip()
        match = _REPO_URL_RE.match(cleaned)
        if not match:
            raise HomeAssistantError(
                f"Could not parse repository reference: {value!r}"
            )
        return f"{match.group('owner')}/{match.group('repo')}"

    async def add_repository(
        self,
        full_name_or_url: str,
        ref_type: str = REF_TYPE_BRANCH,
        ref: str | None = "main",
        integration_name: str | None = None,
    ) -> Repository:
        full_name = self.parse_repo_input(full_name_or_url)

        if ref_type in (REF_TYPE_TAG, REF_TYPE_BRANCH, REF_TYPE_COMMIT) and not ref:
            raise HomeAssistantError(
                f"A ref is required when ref_type is '{ref_type}'"
            )

        if integration_name:
            try:
                validate_integration_name(integration_name)
            except InstallerError as err:
                raise HomeAssistantError(str(err)) from err

        if self.store.get(full_name):
            raise HomeAssistantError(f"{full_name} is already tracked")

        try:
            await self.client.get_repo(full_name)
        except GitHubNotFoundError as err:
            raise HomeAssistantError(
                f"Cannot access {full_name} on GitHub: repository not found "
                "or your token has no access to it. If you're using a "
                "fine-grained PAT, make sure this repository is in its "
                "'Repository access' list."
            ) from err
        except GitHubError as err:
            raise HomeAssistantError(
                f"Cannot access {full_name} on GitHub: {err}"
            ) from err

        repo = Repository(
            full_name=full_name,
            ref_type=ref_type,
            ref=ref,
            integration_name=integration_name,
        )
        self.store.upsert(repo)
        await self.store.async_save()
        self._notify_changed()
        return repo

    async def remove_repository(
        self, full_name_or_url: str, *, delete_files: bool = True
    ) -> None:
        full_name = self.parse_repo_input(full_name_or_url)
        repo = self.store.get(full_name)
        if not repo:
            raise HomeAssistantError(f"{full_name} is not tracked")

        if delete_files and repo.integration_name:
            try:
                await self.hass.async_add_executor_job(
                    remove_integration,
                    self._custom_components_dir,
                    repo.integration_name,
                )
            except InstallerError as err:
                _LOGGER.warning("Could not delete integration files: %s", err)

        if repo.integration_name:
            ir.async_delete_issue(
                self.hass, DOMAIN, f"{ISSUE_RESTART_PREFIX}{repo.integration_name}"
            )
        self.store.remove(full_name)
        await self.store.async_save()
        self._notify_changed()

    def _notify_changed(self) -> None:
        """Tell the entities that repositories or their state changed."""
        async_dispatcher_send(self.hass, SIGNAL_REPOS_CHANGED)

    async def async_check_updates(self, full_name_or_url: str | None = None) -> int:
        """Ask GitHub for the newest version of the installed repositories.

        Without argument all installed repositories are checked. Returns how
        many of them have an update. Only called on request, never in the
        background.
        """
        if full_name_or_url:
            full_name = self.parse_repo_input(full_name_or_url)
            repo = self.store.get(full_name)
            if not repo:
                raise HomeAssistantError(f"{full_name} is not tracked")
            repos = [repo]
        else:
            repos = self.store.all()

        failed: list[str] = []
        fatal: HomeAssistantError | None = None
        for repo in repos:
            if not repo.installed:
                continue
            try:
                await self._fetch_latest(repo)
            except GitHubRateLimitError as err:
                fatal = HomeAssistantError(f"GitHub rate limit reached: {err}")
                fatal.__cause__ = err
                break
            except GitHubAuthError as err:
                fatal = HomeAssistantError(
                    "GitHub rejected the token. Update it in the Private HACS "
                    "options."
                )
                fatal.__cause__ = err
                break
            except GitHubError as err:
                _LOGGER.warning("Update check failed for %s: %s", repo.full_name, err)
                failed.append(repo.full_name)

        await self.store.async_save()
        self._notify_changed()
        if fatal:
            raise fatal
        if failed:
            raise HomeAssistantError(f"Could not check: {', '.join(failed)}")
        return sum(1 for repo in repos if repo.update_available)

    async def _fetch_latest(self, repo: Repository) -> None:
        """Record what GitHub currently has for the repository's ref."""
        if repo.ref_type == REF_TYPE_RELEASE:
            release = await self.client.get_latest_release(repo.full_name)
            repo.latest_version = release.get("tag_name") if release else None
        elif repo.ref_type == REF_TYPE_TAG and repo.ref:
            repo.latest_sha = await self.client.get_tag_commit(
                repo.full_name, repo.ref
            )
        elif repo.ref_type == REF_TYPE_BRANCH and repo.ref:
            repo.latest_sha = await self.client.get_branch_commit(
                repo.full_name, repo.ref
            )
        repo.last_checked = dt_util.utcnow().isoformat()

    async def install_or_update(self, full_name_or_url: str) -> Repository:
        full_name = self.parse_repo_input(full_name_or_url)
        repo = self.store.get(full_name)
        if not repo:
            raise HomeAssistantError(f"{full_name} is not tracked")

        ref = await self._resolve_ref(repo)
        if not ref:
            raise HomeAssistantError(
                f"Could not resolve ref for {full_name} "
                f"({repo.ref_type}={repo.ref!r})"
            )

        try:
            tarball = await self.client.download_tarball(repo.full_name, ref)
        except GitHubError as err:
            raise HomeAssistantError(f"Download failed: {err}") from err

        dest_root = self._custom_components_dir
        await self.hass.async_add_executor_job(_ensure_dir, dest_root)

        try:
            integration_name, _ = await self.hass.async_add_executor_job(
                install_from_tarball,
                tarball,
                dest_root,
                repo.integration_name,
            )
        except InstallerError as err:
            raise HomeAssistantError(f"Install failed: {err}") from err

        repo.integration_name = integration_name
        repo.installed_sha = await self._commit_for_ref(repo, ref)
        repo.installed_version = (
            ref if repo.ref_type != REF_TYPE_COMMIT else ref[:7]
        )
        # What was just installed is the newest state we know of.
        if repo.ref_type == REF_TYPE_RELEASE:
            repo.latest_version = ref
        repo.latest_sha = repo.installed_sha
        repo.last_checked = dt_util.utcnow().isoformat()
        self.store.upsert(repo)
        await self.store.async_save()

        _LOGGER.info(
            "Installed %s into custom_components/%s — restart HA to load",
            full_name,
            integration_name,
        )

        version_label = repo.installed_version or (
            repo.installed_sha[:7] if repo.installed_sha else "?"
        )
        # Not persistent: the issue disappears by itself with the restart that
        # makes it obsolete.
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"{ISSUE_RESTART_PREFIX}{integration_name}",
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="restart_required",
            translation_placeholders={
                "integration": integration_name,
                "repo": repo.full_name,
                "version": version_label,
            },
        )
        self._notify_changed()

        return repo

    async def _resolve_ref(self, repo: Repository) -> str | None:
        if repo.ref_type == REF_TYPE_RELEASE:
            release = await self.client.get_latest_release(repo.full_name)
            return release.get("tag_name") if release else None
        if repo.ref_type in (REF_TYPE_TAG, REF_TYPE_BRANCH, REF_TYPE_COMMIT):
            return repo.ref
        return None

    async def _commit_for_ref(self, repo: Repository, ref: str) -> str | None:
        # The SHA is informational only: the files are already installed, so a
        # failing lookup must not turn the whole install into an error.
        try:
            if repo.ref_type == REF_TYPE_BRANCH:
                return await self.client.get_branch_commit(repo.full_name, ref)
            if repo.ref_type in (REF_TYPE_RELEASE, REF_TYPE_TAG):
                return await self.client.get_tag_commit(repo.full_name, ref)
        except GitHubError as err:
            _LOGGER.warning(
                "Could not look up the commit of %s@%s: %s",
                repo.full_name,
                ref,
                err,
            )
            return None
        if repo.ref_type == REF_TYPE_COMMIT:
            return ref
        return None


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def get_manager(hass: HomeAssistant) -> PrivateHacsManager:
    """Return the manager for the (single) configured Private HACS entry."""
    domain_data = hass.data.get(DOMAIN, {})
    if not domain_data:
        raise HomeAssistantError("Private HACS is not configured")
    return next(iter(domain_data.values()))["manager"]
