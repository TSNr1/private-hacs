"""Tests for the GitHub client with a fake aiohttp session."""
from __future__ import annotations

import unittest

import helpers

github = helpers.load("github")
const = helpers.load("const")


class FakeContent:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def iter_chunked(self, _size: int):
        for chunk in self._chunks:
            yield chunk


class FakeResponse:
    def __init__(self, status=200, headers=None, json_data=None, chunks=None, content_length=None):
        self.status = status
        self.headers = headers or {}
        self._json = json_data
        self.content = FakeContent(chunks or [])
        self.content_length = content_length

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def json(self):
        return self._json


class FakeSession:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.urls: list[str] = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        return self.response


def client_for(response: FakeResponse):
    session = FakeSession(response)
    return github.GitHubClient(session, "token"), session


class StatusMappingTests(unittest.IsolatedAsyncioTestCase):
    async def test_rate_limit_403(self) -> None:
        client, _ = client_for(FakeResponse(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1760000000"}))
        with self.assertRaises(github.GitHubRateLimitError):
            await client.verify_token()

    async def test_secondary_rate_limit_403(self) -> None:
        client, _ = client_for(FakeResponse(403, {"Retry-After": "60"}))
        with self.assertRaises(github.GitHubRateLimitError):
            await client.verify_token()

    async def test_429(self) -> None:
        client, _ = client_for(FakeResponse(429))
        with self.assertRaises(github.GitHubRateLimitError):
            await client.get_repo("o/r")

    async def test_plain_403_is_auth_error(self) -> None:
        client, _ = client_for(FakeResponse(403, {"X-RateLimit-Remaining": "4000"}))
        with self.assertRaises(github.GitHubAuthError):
            await client.verify_token()

    async def test_401_is_auth_error(self) -> None:
        client, _ = client_for(FakeResponse(401))
        with self.assertRaises(github.GitHubAuthError):
            await client.verify_token()

    async def test_rate_limit_is_not_an_auth_error(self) -> None:
        self.assertFalse(issubclass(github.GitHubRateLimitError, github.GitHubAuthError))

    async def test_404_and_500(self) -> None:
        client, _ = client_for(FakeResponse(404))
        with self.assertRaises(github.GitHubNotFoundError):
            await client.get_repo("o/r")
        client, _ = client_for(FakeResponse(500))
        with self.assertRaises(github.GitHubError):
            await client.get_repo("o/r")


class CommitLookupTests(unittest.IsolatedAsyncioTestCase):
    async def test_tag_commit_uses_commits_endpoint(self) -> None:
        client, session = client_for(FakeResponse(200, json_data={"sha": "abc123"}))
        self.assertEqual(await client.get_tag_commit("o/r", "v1.0.0"), "abc123")
        self.assertEqual(session.urls, [f"{const.GITHUB_API_BASE}/repos/o/r/commits/v1.0.0"])

    async def test_tag_with_slash_and_special_characters(self) -> None:
        client, session = client_for(FakeResponse(200, json_data={"sha": "abc"}))
        await client.get_tag_commit("o/r", "rel/1.0#x")
        self.assertTrue(session.urls[0].endswith("/commits/rel/1.0%23x"))

    async def test_unknown_tag_returns_none(self) -> None:
        client, _ = client_for(FakeResponse(404))
        self.assertIsNone(await client.get_tag_commit("o/r", "nope"))

    async def test_branch_commit(self) -> None:
        client, _ = client_for(FakeResponse(200, json_data={"commit": {"sha": "def456"}}))
        self.assertEqual(await client.get_branch_commit("o/r", "main"), "def456")


class DownloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_download_ok(self) -> None:
        client, _ = client_for(FakeResponse(200, chunks=[b"ab", b"cd"], content_length=4))
        self.assertEqual(await client.download_tarball("o/r", "main"), b"abcd")

    async def test_rejects_large_content_length(self) -> None:
        client, _ = client_for(
            FakeResponse(200, chunks=[b"x"], content_length=const.MAX_TARBALL_BYTES + 1)
        )
        with self.assertRaises(github.GitHubError):
            await client.download_tarball("o/r", "main")

    async def test_rejects_large_stream_without_content_length(self) -> None:
        original = const.MAX_TARBALL_BYTES
        github.MAX_TARBALL_BYTES = 10
        self.addCleanup(setattr, github, "MAX_TARBALL_BYTES", original)
        client, _ = client_for(FakeResponse(200, chunks=[b"x" * 6, b"x" * 6], content_length=None))
        with self.assertRaises(github.GitHubError):
            await client.download_tarball("o/r", "main")

    async def test_download_errors_are_mapped(self) -> None:
        client, _ = client_for(FakeResponse(404))
        with self.assertRaises(github.GitHubNotFoundError):
            await client.download_tarball("o/r", "main")


if __name__ == "__main__":
    unittest.main()
