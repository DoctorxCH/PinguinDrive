"""Tests for Windows USB drive detection and safety filters."""

from __future__ import annotations

import unittest

from pinguin_drive.backend.windows import parse_windows_usb_drives


class TestWindowsBackend(unittest.TestCase):
    def test_parse_windows_usb_drives_strict_safety(self) -> None:
        sample = [
            {
                "Number": 0,
                "FriendlyName": "WD Black SN850X",
                "Size": 1000204886016,
                "BusType": "NVMe",
                "IsSystem": True,
                "IsBoot": True,
                "DriveLetters": ["C:"],
                "FileSystem": "NTFS",
                "Label": "Windows",
            },
            {
                "Number": 1,
                "FriendlyName": "USB Boot System Disk",
                "Size": 128000000000,
                "BusType": "USB",
                "IsSystem": True,
                "IsBoot": False,
                "DriveLetters": ["D:"],
                "FileSystem": "NTFS",
                "Label": "WinToGo",
            },
            {
                "Number": 2,
                "FriendlyName": "SanDisk Cruzer Blade",
                "Size": 31000000000,
                "BusType": "USB",
                "IsSystem": False,
                "IsBoot": False,
                "DriveLetters": ["E:"],
                "FileSystem": "FAT32",
                "Label": "LINUX",
            },
            {
                "Number": 3,
                "FriendlyName": "Sneaky C Drive USB",
                "Size": 64000000000,
                "BusType": "USB",
                "IsSystem": False,
                "IsBoot": False,
                "DriveLetters": ["C:"],
                "FileSystem": "NTFS",
                "Label": "Sys",
            },
        ]

        drives = parse_windows_usb_drives(sample, system_drive_letter="C:")
        self.assertEqual(len(drives), 1)
        self.assertEqual(drives[0].device_id, "2")
        self.assertEqual(drives[0].display_path, "Disk 2 (E:)")
        self.assertEqual(drives[0].name, "SanDisk Cruzer Blade")
        self.assertEqual(drives[0].filesystem, "FAT32")

    def test_single_dict_powershell_json_output(self) -> None:
        single = {
            "Number": 1,
            "FriendlyName": "Kingston DataTraveler",
            "Size": 16000000000,
            "BusType": "USB",
            "IsSystem": False,
            "IsBoot": False,
            "DriveLetters": "F:",
            "FileSystem": "exFAT",
            "Label": "DATA",
        }
        drives = parse_windows_usb_drives(single)
        self.assertEqual(len(drives), 1)
        self.assertEqual(drives[0].device_id, "1")
        self.assertEqual(drives[0].display_path, "Disk 1 (F:)")


if __name__ == "__main__":
    unittest.main()
