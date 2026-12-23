"""Base backend interface and shared safety utilities for PinguinDrive."""

from __future__ import annotations

import re
import threading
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


def classify_usb_speed(speed_mbps: int) -> str:
    """Classify USB link speed in Mbit/s into a human-friendly generation label."""
    if speed_mbps <= 0:
        return ""
    if speed_mbps >= 20000:
        return "USB 3.2 (20 Gbit/s)"
    if speed_mbps >= 10000:
        return "USB 3.2"
    if speed_mbps >= 5000:
        return "USB 3.0"
    if speed_mbps >= 480:
        return "USB 2.0"
    return "USB 1.1"


def format_bytes_human(num_bytes: int) -> str:
    """Format byte count as GiB or MiB for live progress display."""
    if num_bytes <= 0:
        return "0 MB"
    gib = num_bytes / (1024 ** 3)
    if gib >= 1.0:
        return f"{gib:.2f} GB"
    mib = num_bytes / (1024 ** 2)
    return f"{mib:.0f} MB"


def format_eta_human(seconds: Optional[int], lang: str = "en") -> str:
    """Format remaining seconds into a clean beginner-friendly duration string."""
    if seconds is None or seconds < 0:
        return "…"
    mins, secs = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    if lang == "de":
        if hours > 0:
            return f"~{hours} Std. {mins} Min."
        if mins > 0:
            return f"~{mins} Min. {secs:02d} Sek."
        return f"~{secs} Sek."
    if hours > 0:
        return f"~{hours}h {mins}m"
    if mins > 0:
        return f"~{mins}m {secs:02d}s"
    return f"~{secs}s"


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
        cancel_event: Optional[threading.Event] = None,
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

    @abstractmethod
    def eject_drive(self, drive: UsbDrive) -> OperationResult:
        """Safely unmount and power off/eject a USB drive."""
