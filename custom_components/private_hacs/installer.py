"""Tarball extraction into HA's custom_components/ folder."""
from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import tarfile
import tempfile
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

# Upper bound for the unpacked size of one integration (protects against
# decompression bombs; the download itself is limited separately).
MAX_EXTRACTED_BYTES = 100 * 1024 * 1024

# Integration folders are Home Assistant domains: lowercase letters, digits
# and underscores. Everything else (".", "..", "a/b", "My-Int") is refused.
_NAME_RE = re.compile(r"^[a-z0-9_]+$")


class InstallerError(Exception):
    """Raised on extraction problems."""


def validate_integration_name(name: str) -> str:
    """Return `name` if it is a valid integration folder name, else raise."""
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise InstallerError(f"Invalid integration name: {name!r}")
    return name


def _is_within(base: Path, target: Path) -> bool:
    """Reject paths that escape `base` after resolution."""
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _top_level(members: list[tarfile.TarInfo]) -> str:
    top_dirs = {m.name.split("/", 1)[0] for m in members if m.name}
    if len(top_dirs) != 1:
        raise InstallerError("Unexpected tarball structure")
    return next(iter(top_dirs))


def _integration_names(
    members: list[tarfile.TarInfo], cc_prefix: str
) -> set[str]:
    """Names of valid integration folders below custom_components/."""
    names: set[str] = set()
    for m in members:
        if not m.name.startswith(cc_prefix):
            continue
        rel = m.name[len(cc_prefix):]
        if not rel:
            continue
        first, sep, _ = rel.partition("/")
        # Only folders count; loose files (README.md, ...) are no integrations.
        if (sep or m.isdir()) and _NAME_RE.match(first):
            names.add(first)
    return names


def list_integrations(tarball_bytes: bytes) -> list[str]:
    """Return integration directory names found under custom_components/."""
    try:
        with tarfile.open(fileobj=io.BytesIO(tarball_bytes), mode="r:gz") as tf:
            members = tf.getmembers()
            top = _top_level(members)
            return sorted(_integration_names(members, f"{top}/custom_components/"))
    except tarfile.TarError as err:
        raise InstallerError(f"Unreadable tarball: {err}") from err


def install_from_tarball(
    tarball_bytes: bytes,
    dest_root: Path,
    integration_name: str | None,
    backup_root: Path | None = None,
    keep_backup: bool = True,
) -> tuple[str, Path]:
    """Extract `custom_components/<integration_name>/` into dest_root.

    If integration_name is None, the repo must contain exactly one integration.

    The new version is unpacked into a staging folder first and swapped in at
    the end. If anything fails, the installed version stays untouched.

    With `backup_root` the replaced version is kept there (one backup per
    integration, outside of custom_components/) so it can be restored later.
    `keep_backup=False` leaves an existing backup untouched. A first install
    has nothing to keep and drops a stale backup of an earlier installation.
    A backup that cannot be written never makes the install fail.

    Returns (integration_name, dest_path).
    """
    if integration_name:
        validate_integration_name(integration_name)

    stage: Path | None = None
    try:
        with tarfile.open(fileobj=io.BytesIO(tarball_bytes), mode="r:gz") as tf:
            members = tf.getmembers()
            top = _top_level(members)

            cc_prefix = f"{top}/custom_components/"
            if not any(m.name.startswith(cc_prefix) for m in members):
                raise InstallerError("Repo has no custom_components/ folder")

            names = _integration_names(members, cc_prefix)

            if integration_name and integration_name not in names:
                raise InstallerError(
                    f"Integration '{integration_name}' not found in repo "
                    f"(found: {sorted(names)})"
                )

            if not integration_name:
                if len(names) != 1:
                    raise InstallerError(
                        f"Repo has {len(names)} integrations: {sorted(names)}; "
                        "specify integration_name"
                    )
                integration_name = next(iter(names))

            target_prefix = f"{cc_prefix}{integration_name}/"
            selected = [m for m in members if m.name.startswith(target_prefix)]

            total = sum(m.size for m in selected if m.isfile())
            if total > MAX_EXTRACTED_BYTES:
                raise InstallerError(
                    f"Integration is too large ({total} bytes unpacked, "
                    f"limit {MAX_EXTRACTED_BYTES})"
                )

            dest_path = dest_root / integration_name
            if not _is_within(dest_root, dest_path):
                raise InstallerError("Refusing to install outside dest_root")

            # Staging next to custom_components/ (same file system, so the
            # final rename is atomic) but outside of it, so HA never sees
            # half-written integrations.
            stage = Path(
                tempfile.mkdtemp(prefix=".private_hacs_", dir=dest_root.parent)
            )
            new_path = stage / "new"
            new_path.mkdir()

            for m in selected:
                rel = m.name[len(target_prefix):]
                if not rel:
                    continue
                out = new_path / rel
                if not _is_within(new_path, out):
                    raise InstallerError(f"Path traversal blocked: {m.name}")
                if m.isdir():
                    out.mkdir(parents=True, exist_ok=True)
                elif m.isfile():
                    out.parent.mkdir(parents=True, exist_ok=True)
                    src = tf.extractfile(m)
                    if src is None:
                        continue
                    with src, open(out, "wb") as w:
                        shutil.copyfileobj(src, w)
                # Symlinks, hard links and special files are skipped.

            had_old = _swap_in(new_path, dest_path, stage / "old")
            if backup_root is not None:
                if had_old and keep_backup:
                    _store_backup(stage / "old", backup_root, integration_name)
                elif not had_old:
                    remove_backup(backup_root, integration_name)
            return integration_name, dest_path
    except tarfile.TarError as err:
        raise InstallerError(f"Unreadable tarball: {err}") from err
    except OSError as err:
        raise InstallerError(f"File operation failed: {err}") from err
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)


def _swap_in(new_path: Path, dest_path: Path, backup: Path) -> bool:
    """Replace `dest_path` by `new_path`; restore the old version on failure.

    Returns True if there was an old version (now at `backup`).
    """
    had_old = dest_path.exists() or dest_path.is_symlink()
    if had_old:
        os.replace(dest_path, backup)
    try:
        os.replace(new_path, dest_path)
    except OSError:
        if had_old:
            os.replace(backup, dest_path)
        raise
    return had_old


def _store_backup(old: Path, backup_root: Path, name: str) -> None:
    """Move the replaced version to `backup_root/<name>` (best effort)."""
    backup = backup_root / name
    try:
        backup_root.mkdir(parents=True, exist_ok=True)
        if backup.exists() or backup.is_symlink():
            shutil.rmtree(backup)
        os.replace(old, backup)
    except OSError as err:
        _LOGGER.warning("Could not keep a backup of %s: %s", name, err)


def has_backup(backup_root: Path, integration_name: str) -> bool:
    """True if a backup of the integration exists."""
    validate_integration_name(integration_name)
    return (backup_root / integration_name).is_dir()


def remove_backup(backup_root: Path, integration_name: str) -> None:
    """Delete the backup of the integration, if there is one."""
    validate_integration_name(integration_name)
    target = backup_root / integration_name
    if target.is_symlink():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target, ignore_errors=True)


def restore_backup(dest_root: Path, backup_root: Path, integration_name: str) -> None:
    """Swap the installed version with the backup.

    The version that was installed becomes the new backup, so running this a
    second time goes forward again. If anything fails, nothing changes.
    """
    validate_integration_name(integration_name)
    dest_path = dest_root / integration_name
    backup = backup_root / integration_name
    if not backup.is_dir():
        raise InstallerError(f"No backup of '{integration_name}' available")

    stage: Path | None = None
    try:
        stage = Path(tempfile.mkdtemp(prefix=".private_hacs_", dir=dest_root.parent))
        current = stage / "current"
        had_current = dest_path.exists() or dest_path.is_symlink()
        if had_current:
            os.replace(dest_path, current)
        try:
            os.replace(backup, dest_path)
        except OSError:
            if had_current:
                os.replace(current, dest_path)
            raise
        if had_current:
            try:
                os.replace(current, backup)
            except OSError as err:
                _LOGGER.warning(
                    "Could not keep the replaced version of %s: %s",
                    integration_name,
                    err,
                )
    except OSError as err:
        raise InstallerError(f"File operation failed: {err}") from err
    finally:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)


def has_brand_icon(dest_root: Path, integration_name: str) -> bool:
    """True if the installed integration ships its own icon (brand/icon.png)."""
    validate_integration_name(integration_name)
    return (dest_root / integration_name / "brand" / "icon.png").is_file()


def _manifest_version(folder: Path) -> str | None:
    try:
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) else None


def _count_files(folder: Path) -> int:
    return sum(1 for p in folder.rglob("*") if p.is_file())


def describe_integration(
    dest_root: Path, backup_root: Path, integration_name: str
) -> dict:
    """Facts about the installed and the backed-up folder (for diagnostics)."""
    validate_integration_name(integration_name)
    installed = dest_root / integration_name
    backup = backup_root / integration_name
    return {
        "installed": installed.is_dir(),
        "installed_manifest_version": _manifest_version(installed),
        "installed_files": _count_files(installed) if installed.is_dir() else 0,
        "backup": backup.is_dir(),
        "backup_manifest_version": _manifest_version(backup),
        "backup_files": _count_files(backup) if backup.is_dir() else 0,
    }


def remove_integration(dest_root: Path, integration_name: str) -> bool:
    validate_integration_name(integration_name)
    target = dest_root / integration_name
    if not _is_within(dest_root, target):
        raise InstallerError("Refusing to remove outside dest_root")
    if target.exists():
        shutil.rmtree(target)
        return True
    return False
