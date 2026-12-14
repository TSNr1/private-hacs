"""GitHub API client for Private HACS."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import GITHUB_API_BASE, MAX_TARBALL_BYTES, USER_AGENT

_LOGGER = logging.getLogger(__name__)

_CHUNK_SIZE = 64 * 1024


class GitHubError(Exception):
    """Raised on any GitHub API failure."""


class GitHubAuthError(GitHubError):
    """Raised on 401/403 from GitHub (token rejected or lacking access)."""


class GitHubRateLimitError(GitHubError):
    """Raised when GitHub's rate limit is hit (403/429 with rate-limit hints)."""


class GitHubNotFoundError(GitHubError):
    """Raised on 404 from GitHub."""


def _raise_for_status(resp: aiohttp.ClientResponse, url: str) -> None:
    """Map an error response to the matching GitHubError."""
    status = resp.status
    if status < 400:
        return
    headers = resp.headers
    rate_limited = status == 429 or (
        status == 403
        and (
            headers.get("X-RateLimit-Remaining") == "0"
            or headers.get("Retry-After") is not None
        )
    )
    if rate_limited:
        reset = headers.get("X-RateLimit-Reset")
        hint = f" (limit resets at epoch {reset})" if reset else ""
        raise GitHubRateLimitError(f"GitHub rate limit hit for {url}{hint}")
    if status in (401, 403):
        raise GitHubAuthError(f"Auth failed ({status}) for {url}")
    if status == 404:
        raise GitHubNotFoundError(f"Not found: {url}")
    raise GitHubError(f"GitHub error {status} for {url}")


class GitHubClient:
    """Thin authenticated wrapper around the GitHub REST API."""

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self._session = session
        self._token = token

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        }

    async def _get_json(self, url: str) -> Any:
        async with self._session.get(url, headers=self._headers) as resp:
            _raise_for_status(resp, url)
            return await resp.json()

    async def verify_token(self) -> dict[str, Any]:
        """Confirm the token works and return /user payload."""
        return await self._get_json(f"{GITHUB_API_BASE}/user")

    async def get_repo(self, full_name: str) -> dict[str, Any]:
        return await self._get_json(f"{GITHUB_API_BASE}/repos/{full_name}")

    async def get_latest_release(self, full_name: str) -> dict[str, Any] | None:
        try:
            return await self._get_json(
                f"{GITHUB_API_BASE}/repos/{full_name}/releases/latest"
            )
        except GitHubNotFoundError:
            return None

    async def get_tag_commit(self, full_name: str, tag: str) -> str | None:
        """Return the commit SHA a tag points to.

        The commits endpoint resolves any tag (lightweight or annotated) in a
        single request, so it works no matter how many tags the repo has.
        """
        try:
            data = await self._get_json(
                f"{GITHUB_API_BASE}/repos/{full_name}/commits/"
                f"{quote(tag, safe='/')}"
            )
        except GitHubNotFoundError:
            return None
        return data.get("sha")

    async def get_branch_commit(self, full_name: str, branch: str) -> str | None:
        try:
            data = await self._get_json(
                f"{GITHUB_API_BASE}/repos/{full_name}/branches/"
                f"{quote(branch, safe='/')}"
            )
        except GitHubNotFoundError:
            return None
        return data.get("commit", {}).get("sha")

    async def download_tarball(self, full_name: str, ref: str) -> bytes:
        """Download a gzipped tarball for the given ref (size-limited)."""
        url = f"{GITHUB_API_BASE}/repos/{full_name}/tarball/{quote(ref, safe='/')}"
        async with self._session.get(
            url, headers=self._headers, allow_redirects=True
        ) as resp:
            _raise_for_status(resp, url)
            if resp.content_length is not None and resp.content_length > MAX_TARBALL_BYTES:
                raise GitHubError(
                    f"Tarball too large ({resp.content_length} bytes, "
                    f"limit {MAX_TARBALL_BYTES})"
                )
            data = bytearray()
            async for chunk in resp.content.iter_chunked(_CHUNK_SIZE):
                data.extend(chunk)
                if len(data) > MAX_TARBALL_BYTES:
                    raise GitHubError(
                        f"Tarball too large (more than {MAX_TARBALL_BYTES} bytes)"
                    )
            return bytes(data)
