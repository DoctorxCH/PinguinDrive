"""Tests for the Linux distro catalog, ISO discovery, and SHA-256 helper."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from pinguin_drive.distros import (
    BOOT_KEY_GUIDE,
    DISTRO_CATALOG,
    compare_sha256,
    compute_sha256,
    extract_sha256_token,
    find_recent_isos,
    get_distro_by_id,
    guess_distro_from_filename,
)
from pinguin_drive.i18n import t


class TestDistros(unittest.TestCase):
    def test_catalog_integrity_and_https_urls(self) -> None:
        ids = set()
        for distro in DISTRO_CATALOG:
            self.assertNotIn(distro.id, ids)
            ids.add(distro.id)
            self.assertNotEqual(t(distro.badge_key), distro.badge_key)
            self.assertNotEqual(t(distro.summary_key), distro.summary_key)
            self.assertNotEqual(t(distro.best_for_key), distro.best_for_key)
            if not distro.is_custom_iso:
                self.assertTrue(
                    distro.download_url.startswith("https://"),
                    f"Distro {distro.id} must use https download URL",
                )
        self.assertIsNotNone(get_distro_by_id("linux-mint"))
        self.assertIsNotNone(get_distro_by_id("fedora-workstation"))
        self.assertGreaterEqual(len(BOOT_KEY_GUIDE), 6)

    def test_guess_distro_from_filename(self) -> None:
        self.assertEqual(
            guess_distro_from_filename("linuxmint-22.1-cinnamon-64bit.iso"), "linux-mint"
        )
        self.assertEqual(
            guess_distro_from_filename("linuxmint-22.1-xfce-64bit.iso"), "linux-mint-xfce"
        )
        self.assertEqual(
            guess_distro_from_filename("Fedora-Workstation-Live-x86_64-42.iso"),
            "fedora-workstation",
        )
        self.assertEqual(
            guess_distro_from_filename("ubuntu-24.04.2-desktop-amd64.iso"), "ubuntu-lts"
        )
        self.assertIsNone(guess_distro_from_filename("random-file.iso"))

    def test_sha256_and_recent_iso_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            small_iso = tmp_dir / "tiny.iso"
            small_iso.write_bytes(b"hello world")
            # Tiny dummy files (< 10 MB) should be ignored by find_recent_isos
            self.assertEqual(find_recent_isos(search_dirs=[tmp_dir]), [])

            expected = hashlib.sha256(b"hello world").hexdigest()
            self.assertEqual(compute_sha256(small_iso), expected)

    def test_compare_sha256_with_full_sha256sum_line(self) -> None:
        digest = "a" * 64
        self.assertIsNone(compare_sha256(digest, "   "))
        self.assertTrue(compare_sha256(digest, digest.upper()))
        self.assertTrue(compare_sha256(digest, f"{digest}  linuxmint-22.1-cinnamon-64bit.iso"))
        self.assertEqual(extract_sha256_token(f"SHA256: {digest}"), digest)
        self.assertFalse(compare_sha256(digest, "b" * 64))


if __name__ == "__main__":
    unittest.main()
