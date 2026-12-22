"""Base backend interface and shared safety utilities for PinguinDrive."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, List, Optional

from ..models import FormatFilesystem, OperationResult, ProgressUpdate, UsbDrive

ProgressCallback = Callable[[ProgressUpdate], None]

CRITICAL_LINUX_MOUNTPOINTS = frozenset(
    {"/", "/boot", "/boot/efi", "/home", "/var", "/usr", "/etc", "/opt", "[SWAP]"}
)


def sanitize_volume_label(label: str, fs: FormatFilesystem) -> str:
    """Return a filesystem-safe volume label."""
    cleaned = re.sub(r"[^A-Za-z0-9 _-]", "", (label or "").strip())
    if not cleaned:
        cleaned = "USB-STICK"
    if fs == FormatFilesystem.FAT32:
        cleaned = cleaned.upper().replace(" ", "_")[:11]
    elif fs == FormatFilesystem.EXFAT:
        cleaned = cleaned[:11]
    elif fs == FormatFilesystem.EXT4:
        cleaned = cleaned[:16]
    elif fs == FormatFilesystem.NTFS:
        cleaned = cleaned[:32]
    return cleaned or "USB-STICK"


def validate_iso_path(iso_path: Path) -> Optional[str]:
    """Validate that an ISO/IMG file exists and is non-empty. Returns error or None."""
    if not iso_path or not iso_path.is_file():
        return "ISO file does not exist."
    try:
        size = iso_path.stat().st_size
    except OSError as exc:
        return f"Cannot read ISO file: {exc}"
    if size <= 0:
        return "ISO file is empty."
    return None


class DriveBackend(ABC):
    """Abstract platform backend for USB detection, ISO flashing, and formatting."""

    platform_name: str = "unknown"

    @abstractmethod
    def list_usb_drives(self) -> List[UsbDrive]:
        """Return all removable USB drives safe to flash or format."""

    @abstractmethod
    def supported_filesystems(self) -> List[FormatFilesystem]:
        """Return filesystems supported for USB restoration on this OS."""

    @abstractmethod
    def flash_iso(
        self,
        iso_path: Path,
        drive: UsbDrive,
        verify: bool = True,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> OperationResult:
        """Write an ISO image to a removable USB drive."""

    @abstractmethod
    def format_drive(
        self,
        drive: UsbDrive,
        filesystem: FormatFilesystem,
        label: str,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> OperationResult:
        """Restore a USB drive to a single clean full-size partition."""
