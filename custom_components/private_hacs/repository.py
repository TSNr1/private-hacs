"""Repository data model."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .const import REF_TYPE_COMMIT, REF_TYPE_RELEASE


def _sha7(sha: str | None) -> str | None:
    return sha[:7] if sha else None


@dataclass
class Repository:
    """A tracked GitHub repository providing a custom integration."""

    full_name: str
    ref_type: str = REF_TYPE_RELEASE
    ref: str | None = None
    integration_name: str | None = None
    installed_version: str | None = None
    installed_sha: str | None = None
    # Result of the last (manual) update check. Never filled by background
    # polling: Private HACS only talks to GitHub when asked to.
    latest_version: str | None = None
    latest_sha: str | None = None
    last_checked: str | None = None  # ISO 8601, UTC
    # The version that was replaced by the last install. Its files are kept in
    # the backup folder, so it can be restored with one click.
    previous_version: str | None = None
    previous_sha: str | None = None

    @property
    def key(self) -> str:
        return self.full_name.lower()

    @property
    def installed(self) -> bool:
        return bool(self.installed_version or self.installed_sha)

    @property
    def checked(self) -> bool:
        return self.last_checked is not None

    @property
    def update_available(self) -> bool:
        """True if the last check found something newer than what is installed.

        Release tracking compares the release tag, tag/branch tracking compares
        commit SHAs (a branch gets new commits, a tag can be moved). A pinned
        commit never has an update.
        """
        if not self.installed or not self.checked:
            return False
        if self.ref_type == REF_TYPE_COMMIT:
            return False
        if self.ref_type == REF_TYPE_RELEASE:
            return bool(self.latest_version) and (
                self.latest_version != self.installed_version
            )
        return bool(
            self.latest_sha
            and self.installed_sha
            and self.latest_sha != self.installed_sha
        )

    @property
    def installed_label(self) -> str | None:
        """Human readable installed version, or None if not installed."""
        if not self.installed:
            return None
        if self.ref_type == REF_TYPE_RELEASE:
            return self.installed_version
        if self.ref_type == REF_TYPE_COMMIT:
            return _sha7(self.installed_sha) or self.installed_version
        base = self.ref or self.installed_version
        sha = _sha7(self.installed_sha)
        return f"{base}@{sha}" if base and sha else base

    @property
    def can_rollback(self) -> bool:
        """True if the version before the last install can be restored."""
        return bool(self.previous_version or self.previous_sha)

    @property
    def previous_label(self) -> str | None:
        """Human readable version that a rollback would restore."""
        if not self.can_rollback:
            return None
        if self.ref_type == REF_TYPE_RELEASE:
            return self.previous_version
        if self.ref_type == REF_TYPE_COMMIT:
            return _sha7(self.previous_sha) or self.previous_version
        base = self.ref or self.previous_version
        sha = _sha7(self.previous_sha)
        return f"{base}@{sha}" if base and sha else base

    @property
    def latest_label(self) -> str | None:
        """Human readable version found by the last check, or None if unknown."""
        if self.ref_type == REF_TYPE_RELEASE:
            return self.latest_version
        if self.ref_type == REF_TYPE_COMMIT:
            return self.installed_label
        sha = _sha7(self.latest_sha)
        return f"{self.ref}@{sha}" if self.ref and sha else None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Repository:
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in allowed})
