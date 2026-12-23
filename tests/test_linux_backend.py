"""Tests for Linux USB drive detection and safety filters."""

from __future__ import annotations

import unittest

from pinguin_drive.backend.base import (
    classify_usb_speed,
    format_bytes_human,
    format_eta_human,
    sanitize_volume_label,
)
from pinguin_drive.backend.linux import _first_partition_path, parse_lsblk_usb_drives
from pinguin_drive.models import FormatFilesystem


class TestLinuxBackend(unittest.TestCase):
    def test_parse_lsblk_filters_system_and_non_usb_disks(self) -> None:
        sample = {
            "blockdevices": [
                {
                    "name": "nvme0n1",
                    "path": "/dev/nvme0n1",
                    "size": 1000204886016,
                    "model": "Samsung SSD 980",
                    "vendor": None,
                    "tran": "nvme",
                    "rm": False,
                    "type": "disk",
                    "hotplug": False,
                    "children": [{"name": "nvme0n1p2", "mountpoints": ["/"]}],
                },
                {
                    "name": "sda",
                    "path": "/dev/sda",
                    "size": 500107862016,
                    "model": "Internal SATA",
                    "tran": "sata",
                    "rm": False,
                    "type": "disk",
                    "hotplug": False,
                    "children": [{"name": "sda1", "mountpoints": ["/home"]}],
                },
                {
                    "name": "sdb",
                    "path": "/dev/sdb",
                    "size": 31000000000,
                    "model": "Ultra Fit",
                    "vendor": "SanDisk",
                    "tran": "usb",
                    "rm": True,
                    "type": "disk",
                    "hotplug": True,
                    "children": [
                        {
                            "name": "sdb1",
                            "mountpoints": ["/run/media/user/STICK"],
                            "fstype": "exfat",
                            "label": "STICK",
                        }
                    ],
                },
                {
                    "name": "sdc",
                    "path": "/dev/sdc",
                    "size": 64000000000,
                    "model": "Live Root USB",
                    "vendor": "Kingston",
                    "tran": "usb",
                    "rm": True,
                    "type": "disk",
                    "hotplug": True,
                    "children": [{"name": "sdc1", "mountpoints": ["/"]}],
                },
                {
                    "name": "loop0",
                    "path": "/dev/loop0",
                    "size": 104857600,
                    "tran": "usb",
                    "rm": True,
                    "type": "disk",
                    "hotplug": True,
                },
            ]
        }

        drives = parse_lsblk_usb_drives(sample)
        self.assertEqual(len(drives), 1)
        self.assertEqual(drives[0].device_id, "/dev/sdb")
        self.assertEqual(drives[0].name, "SanDisk Ultra Fit")
        self.assertEqual(drives[0].filesystem, "exfat")
        self.assertEqual(drives[0].label, "STICK")

    def test_sanitize_volume_label(self) -> None:
        self.assertEqual(
            sanitize_volume_label("My Linux Stick!!", FormatFilesystem.FAT32), "MY_LINUX_ST"
        )
        self.assertEqual(sanitize_volume_label("   ", FormatFilesystem.EXFAT), "USB-STICK")
        self.assertEqual(
            sanitize_volume_label("Fedora 42 Data", FormatFilesystem.EXT4), "Fedora 42 Data"
        )

    def test_first_partition_path(self) -> None:
        self.assertEqual(_first_partition_path("/dev/sdb"), "/dev/sdb1")
        self.assertEqual(_first_partition_path("/dev/mmcblk0"), "/dev/mmcblk0p1")

    def test_usb_speed_classification_and_eta_formatting(self) -> None:
        self.assertEqual(classify_usb_speed(480), "USB 2.0")
        self.assertEqual(classify_usb_speed(5000), "USB 3.0")
        self.assertEqual(classify_usb_speed(10000), "USB 3.2")
        self.assertEqual(classify_usb_speed(0), "")

        self.assertEqual(format_bytes_human(512 * 1024 * 1024), "512 MB")
        self.assertEqual(format_bytes_human(2 * 1024 ** 3), "2.00 GB")

        self.assertEqual(format_eta_human(125, lang="de"), "~2 Min. 05 Sek.")
        self.assertEqual(format_eta_human(45, lang="en"), "~45s")
        self.assertEqual(format_eta_human(None, lang="de"), "…")

    def test_usb_speed_and_readonly_parsed_from_lsblk(self) -> None:
        sample = {
            "blockdevices": [
                {
                    "name": "sdb",
                    "path": "/dev/sdb",
                    "size": 16000000000,
                    "model": "DataTraveler 2.0",
                    "vendor": "Kingston",
                    "tran": "usb",
                    "rm": True,
                    "ro": True,
                    "type": "disk",
                    "hotplug": True,
                }
            ]
        }
        drives = parse_lsblk_usb_drives(sample, speed_lookup=lambda _name: 480)
        self.assertEqual(len(drives), 1)
        self.assertTrue(drives[0].is_usb2_or_slower)
        self.assertEqual(drives[0].usb_generation, "USB 2.0")
        self.assertTrue(drives[0].is_read_only)


if __name__ == "__main__":
    unittest.main()
