"""Tests for the repository model: update detection and version labels."""
from __future__ import annotations

import unittest

import helpers

Repository = helpers.load("repository").Repository

A = "a" * 40
B = "b" * 40


class UpdateDetectionTests(unittest.TestCase):
    def test_branch_new_commit(self) -> None:
        repo = Repository("o/r", "branch", "main", "foo", "main", A, latest_sha=B, last_checked="t")
        self.assertTrue(repo.update_available)
        self.assertEqual(repo.installed_label, "main@aaaaaaa")
        self.assertEqual(repo.latest_label, "main@bbbbbbb")

    def test_branch_same_commit(self) -> None:
        repo = Repository("o/r", "branch", "main", "foo", "main", A, latest_sha=A, last_checked="t")
        self.assertFalse(repo.update_available)

    def test_tag_moved(self) -> None:
        repo = Repository("o/r", "tag", "v1", "foo", "v1", A, latest_sha=B, last_checked="t")
        self.assertTrue(repo.update_available)

    def test_release_new_tag(self) -> None:
        repo = Repository("o/r", "release", None, "foo", "v1.0.0", A, latest_version="v1.1.0", last_checked="t")
        self.assertTrue(repo.update_available)
        self.assertEqual(repo.installed_label, "v1.0.0")
        self.assertEqual(repo.latest_label, "v1.1.0")

    def test_release_same_tag(self) -> None:
        repo = Repository("o/r", "release", None, "foo", "v1.0.0", A, latest_version="v1.0.0", last_checked="t")
        self.assertFalse(repo.update_available)

    def test_release_without_any_release(self) -> None:
        repo = Repository("o/r", "release", None, "foo", "v1.0.0", A, latest_version=None, last_checked="t")
        self.assertFalse(repo.update_available)

    def test_pinned_commit_has_no_update(self) -> None:
        repo = Repository("o/r", "commit", A, "foo", A[:7], A, latest_sha=B, last_checked="t")
        self.assertFalse(repo.update_available)
        self.assertEqual(repo.installed_label, "aaaaaaa")

    def test_unknown_sha_means_no_claim(self) -> None:
        repo = Repository("o/r", "branch", "main", "foo", "main", None, latest_sha=B, last_checked="t")
        self.assertFalse(repo.update_available)
        self.assertEqual(repo.installed_label, "main")

    def test_not_checked_or_not_installed(self) -> None:
        self.assertFalse(Repository("o/r", "branch", "main", "foo", "main", A, latest_sha=B).update_available)
        self.assertFalse(Repository("o/r", "branch", "main", latest_sha=B, last_checked="t").update_available)
        self.assertIsNone(Repository("o/r", "branch", "main").installed_label)

    def test_old_stored_data_still_loads(self) -> None:
        repo = Repository.from_dict(
            {"full_name": "o/r", "ref_type": "branch", "ref": "main", "installed_sha": A, "unknown_key": 1}
        )
        self.assertIsNone(repo.latest_sha)
        self.assertFalse(repo.checked)


class RollbackLabelTests(unittest.TestCase):
    def test_no_previous_version(self) -> None:
        repo = Repository("o/r", "release", None, "foo", "v2.0.0", A)
        self.assertFalse(repo.can_rollback)
        self.assertIsNone(repo.previous_label)

    def test_labels_follow_the_ref_type(self) -> None:
        release = Repository("o/r", "release", None, "foo", "v2", A, previous_version="v1", previous_sha=B)
        self.assertTrue(release.can_rollback)
        self.assertEqual(release.previous_label, "v1")
        branch = Repository("o/r", "branch", "main", "foo", "main", A, previous_version="main", previous_sha=B)
        self.assertEqual(branch.previous_label, "main@bbbbbbb")
        commit = Repository("o/r", "commit", A, "foo", A[:7], A, previous_version="bbbbbbb", previous_sha=B)
        self.assertEqual(commit.previous_label, "bbbbbbb")

    def test_sha_alone_is_enough(self) -> None:
        repo = Repository("o/r", "branch", "main", "foo", "main", A, previous_sha=B)
        self.assertTrue(repo.can_rollback)
        self.assertEqual(repo.previous_label, "main@bbbbbbb")

    def test_old_stored_data_has_no_previous_version(self) -> None:
        repo = Repository.from_dict({"full_name": "o/r", "installed_version": "v1"})
        self.assertFalse(repo.can_rollback)
        self.assertIn("previous_version", repo.to_dict())


if __name__ == "__main__":
    unittest.main()
