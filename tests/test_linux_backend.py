"""Tests for Linux USB drive detection and safety filters."""

from __future__ import annotations

import unittest

from pinguin_drive.backend.base import sanitize_volume_label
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


if __name__ == "__main__":
    unittest.main()
