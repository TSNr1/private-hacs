"""Tests for the tarball installer (pure Python, no Home Assistant needed)."""
from __future__ import annotations

import io
import tarfile
import tempfile
import unittest
from pathlib import Path

import helpers

installer = helpers.load("installer")
InstallerError = installer.InstallerError

TOP = "owner-repo-abc123"


def make_tarball(files: dict[str, bytes | None], symlinks: dict[str, str] | None = None) -> bytes:
    """Build a GitHub-style tarball. `None` as content creates a directory."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        top = tarfile.TarInfo(TOP)
        top.type = tarfile.DIRTYPE
        tf.addfile(top)
        for name, content in files.items():
            info = tarfile.TarInfo(f"{TOP}/{name}")
            if content is None:
                info.type = tarfile.DIRTYPE
                tf.addfile(info)
            else:
                info.size = len(content)
                tf.addfile(info, io.BytesIO(content))
        for name, target in (symlinks or {}).items():
            info = tarfile.TarInfo(f"{TOP}/{name}")
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tf.addfile(info)
    return buf.getvalue()


class InstallerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = Path(self._tmp.name)
        self.dest_root = self.config / "custom_components"
        self.dest_root.mkdir()

    def staging_leftovers(self) -> list[str]:
        return [
            p.name
            for p in self.config.iterdir()
            if p.name.startswith(".private_hacs_") and p.name != ".private_hacs_backups"
        ]


class InstallTests(InstallerTestCase):
    def test_install_single_integration(self) -> None:
        tarball = make_tarball(
            {
                "README.md": b"readme",
                "custom_components/": None,
                "custom_components/foo": None,
                "custom_components/foo/__init__.py": b"x = 1",
                "custom_components/foo/manifest.json": b"{}",
            }
        )
        name, path = installer.install_from_tarball(tarball, self.dest_root, None)
        self.assertEqual(name, "foo")
        self.assertEqual(path, self.dest_root / "foo")
        self.assertEqual((path / "__init__.py").read_bytes(), b"x = 1")
        self.assertFalse((path / ".." / "README.md").resolve().exists())
        self.assertEqual(self.staging_leftovers(), [])

    def test_update_replaces_old_files(self) -> None:
        old = make_tarball({"custom_components/foo/old.py": b"old", "custom_components/foo/keep.py": b"v1"})
        new = make_tarball({"custom_components/foo/keep.py": b"v2"})
        installer.install_from_tarball(old, self.dest_root, "foo")
        installer.install_from_tarball(new, self.dest_root, "foo")
        self.assertFalse((self.dest_root / "foo" / "old.py").exists())
        self.assertEqual((self.dest_root / "foo" / "keep.py").read_bytes(), b"v2")
        self.assertEqual(self.staging_leftovers(), [])

    def test_loose_files_are_not_integrations(self) -> None:
        tarball = make_tarball(
            {
                "custom_components/README.md": b"hi",
                "custom_components/foo/__init__.py": b"",
            }
        )
        self.assertEqual(installer.list_integrations(tarball), ["foo"])
        name, _ = installer.install_from_tarball(tarball, self.dest_root, None)
        self.assertEqual(name, "foo")

    def test_multiple_integrations_need_a_name(self) -> None:
        tarball = make_tarball(
            {"custom_components/a/__init__.py": b"", "custom_components/b/__init__.py": b""}
        )
        with self.assertRaises(InstallerError):
            installer.install_from_tarball(tarball, self.dest_root, None)
        name, _ = installer.install_from_tarball(tarball, self.dest_root, "b")
        self.assertEqual(name, "b")
        self.assertFalse((self.dest_root / "a").exists())

    def test_symlinks_are_skipped(self) -> None:
        tarball = make_tarball(
            {"custom_components/foo/__init__.py": b""},
            symlinks={"custom_components/foo/link": "/etc/passwd"},
        )
        _, path = installer.install_from_tarball(tarball, self.dest_root, "foo")
        self.assertFalse((path / "link").exists())
        self.assertFalse((path / "link").is_symlink())

    def test_unreadable_tarball(self) -> None:
        with self.assertRaises(InstallerError):
            installer.install_from_tarball(b"not a tarball", self.dest_root, None)

    def test_missing_custom_components(self) -> None:
        with self.assertRaises(InstallerError):
            installer.install_from_tarball(make_tarball({"README.md": b""}), self.dest_root, None)


class SafetyTests(InstallerTestCase):
    def test_invalid_integration_names_are_refused(self) -> None:
        tarball = make_tarball({"custom_components/foo/__init__.py": b""})
        for bad in (".", "..", "a/b", "../x", "Foo", "foo-bar", "foo bar"):
            with self.subTest(name=bad), self.assertRaises(InstallerError):
                installer.install_from_tarball(tarball, self.dest_root, bad)
            with self.subTest(name=bad, op="remove"), self.assertRaises(InstallerError):
                installer.remove_integration(self.dest_root, bad)

    def test_remove_with_dot_keeps_custom_components(self) -> None:
        (self.dest_root / "other").mkdir()
        with self.assertRaises(InstallerError):
            installer.remove_integration(self.dest_root, ".")
        self.assertTrue((self.dest_root / "other").is_dir())

    def test_remove_integration(self) -> None:
        installer.install_from_tarball(
            make_tarball({"custom_components/foo/__init__.py": b""}), self.dest_root, "foo"
        )
        self.assertTrue(installer.remove_integration(self.dest_root, "foo"))
        self.assertFalse((self.dest_root / "foo").exists())
        self.assertFalse(installer.remove_integration(self.dest_root, "foo"))

    def test_failed_update_keeps_installed_version(self) -> None:
        installer.install_from_tarball(
            make_tarball({"custom_components/foo/__init__.py": b"working"}), self.dest_root, "foo"
        )
        evil = make_tarball(
            {
                "custom_components/foo/__init__.py": b"new",
                "custom_components/foo/../../evil.py": b"boom",
            }
        )
        with self.assertRaises(InstallerError):
            installer.install_from_tarball(evil, self.dest_root, "foo")
        self.assertEqual((self.dest_root / "foo" / "__init__.py").read_bytes(), b"working")
        self.assertFalse((self.config / "evil.py").exists())
        self.assertEqual(self.staging_leftovers(), [])

    def test_oversized_integration_is_refused(self) -> None:
        installer.install_from_tarball(
            make_tarball({"custom_components/foo/__init__.py": b"working"}), self.dest_root, "foo"
        )
        big = make_tarball({"custom_components/foo/big.bin": b"x" * 2048})
        original = installer.MAX_EXTRACTED_BYTES
        installer.MAX_EXTRACTED_BYTES = 1024
        self.addCleanup(setattr, installer, "MAX_EXTRACTED_BYTES", original)
        with self.assertRaises(InstallerError):
            installer.install_from_tarball(big, self.dest_root, "foo")
        self.assertEqual((self.dest_root / "foo" / "__init__.py").read_bytes(), b"working")
        self.assertEqual(self.staging_leftovers(), [])


if __name__ == "__main__":
    unittest.main()


class BackupTests(InstallerTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.backup_root = self.config / ".private_hacs_backups"

    def install(self, content: bytes, **kwargs) -> None:
        tarball = make_tarball({"custom_components/foo/code.py": content})
        installer.install_from_tarball(
            tarball, self.dest_root, "foo", self.backup_root, **kwargs
        )

    def test_update_keeps_the_replaced_version(self) -> None:
        self.install(b"v1")
        self.assertFalse(installer.has_backup(self.backup_root, "foo"))
        self.install(b"v2")
        self.assertEqual((self.dest_root / "foo" / "code.py").read_bytes(), b"v2")
        self.assertEqual((self.backup_root / "foo" / "code.py").read_bytes(), b"v1")
        self.assertTrue(installer.has_backup(self.backup_root, "foo"))
        self.assertEqual(self.staging_leftovers(), [])

    def test_only_one_backup_is_kept(self) -> None:
        self.install(b"v1")
        self.install(b"v2")
        self.install(b"v3")
        self.assertEqual((self.backup_root / "foo" / "code.py").read_bytes(), b"v2")

    def test_keep_backup_false_leaves_the_backup_alone(self) -> None:
        self.install(b"v1")
        self.install(b"v2")
        self.install(b"v2", keep_backup=False)
        self.assertEqual((self.backup_root / "foo" / "code.py").read_bytes(), b"v1")

    def test_first_install_drops_a_stale_backup(self) -> None:
        (self.backup_root / "foo").mkdir(parents=True)
        (self.backup_root / "foo" / "code.py").write_bytes(b"stale")
        self.install(b"v1")
        self.assertFalse(installer.has_backup(self.backup_root, "foo"))

    def test_unwritable_backup_location_does_not_fail_the_install(self) -> None:
        self.install(b"v1")
        self.backup_root.write_bytes(b"i am a file, not a folder")
        self.install(b"v2")
        self.assertEqual((self.dest_root / "foo" / "code.py").read_bytes(), b"v2")
        self.assertEqual(self.staging_leftovers(), [])

    def test_restore_swaps_and_goes_forward_again(self) -> None:
        self.install(b"v1")
        self.install(b"v2")
        installer.restore_backup(self.dest_root, self.backup_root, "foo")
        self.assertEqual((self.dest_root / "foo" / "code.py").read_bytes(), b"v1")
        self.assertEqual((self.backup_root / "foo" / "code.py").read_bytes(), b"v2")
        installer.restore_backup(self.dest_root, self.backup_root, "foo")
        self.assertEqual((self.dest_root / "foo" / "code.py").read_bytes(), b"v2")
        self.assertEqual((self.backup_root / "foo" / "code.py").read_bytes(), b"v1")
        self.assertEqual(self.staging_leftovers(), [])

    def test_restore_without_backup_changes_nothing(self) -> None:
        self.install(b"v1")
        with self.assertRaises(InstallerError):
            installer.restore_backup(self.dest_root, self.backup_root, "foo")
        self.assertEqual((self.dest_root / "foo" / "code.py").read_bytes(), b"v1")
        self.assertEqual(self.staging_leftovers(), [])

    def test_names_are_validated(self) -> None:
        for call in (
            lambda: installer.has_backup(self.backup_root, ".."),
            lambda: installer.remove_backup(self.backup_root, "a/b"),
            lambda: installer.restore_backup(self.dest_root, self.backup_root, "."),
            lambda: installer.describe_integration(self.dest_root, self.backup_root, ".."),
        ):
            with self.assertRaises(InstallerError):
                call()

    def test_has_brand_icon(self) -> None:
        self.assertFalse(installer.has_brand_icon(self.dest_root, "foo"))
        self.install(b"v1")
        self.assertFalse(installer.has_brand_icon(self.dest_root, "foo"))
        (self.dest_root / "foo" / "brand").mkdir()
        (self.dest_root / "foo" / "brand" / "icon.png").write_bytes(b"x")
        self.assertTrue(installer.has_brand_icon(self.dest_root, "foo"))
        with self.assertRaises(InstallerError):
            installer.has_brand_icon(self.dest_root, "..")

    def test_remove_backup(self) -> None:
        self.install(b"v1")
        self.install(b"v2")
        installer.remove_backup(self.backup_root, "foo")
        self.assertFalse(installer.has_backup(self.backup_root, "foo"))
        installer.remove_backup(self.backup_root, "foo")

    def test_describe_integration(self) -> None:
        tarball = make_tarball(
            {
                "custom_components/foo/manifest.json": b'{"version": "1.0.0"}',
                "custom_components/foo/code.py": b"a",
            }
        )
        installer.install_from_tarball(tarball, self.dest_root, "foo", self.backup_root)
        newer = make_tarball({"custom_components/foo/manifest.json": b'{"version": "2.0.0"}'})
        installer.install_from_tarball(newer, self.dest_root, "foo", self.backup_root)
        info = installer.describe_integration(self.dest_root, self.backup_root, "foo")
        self.assertEqual(
            info,
            {
                "installed": True,
                "installed_manifest_version": "2.0.0",
                "installed_files": 1,
                "backup": True,
                "backup_manifest_version": "1.0.0",
                "backup_files": 2,
            },
        )
        gone = installer.describe_integration(self.dest_root, self.backup_root, "nothing")
        self.assertFalse(gone["installed"] or gone["backup"])
