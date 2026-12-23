"""Shared data models for PinguinDrive (Linux + Windows)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Optional


class FormatFilesystem(str, Enum):
    """Supported beginner-friendly filesystems for USB drive restoration/formatting."""

    EXFAT = "exfat"
    FAT32 = "fat32"
    EXT4 = "ext4"
    NTFS = "ntfs"


@dataclass(frozen=True)
class DistroInfo:
    """Metadata for a beginner-friendly Linux distribution."""

    id: str
    name: str
    edition: str
    badge_key: str
    summary_key: str
    best_for_key: str
    download_url: str
    min_usb_gb: int
    approx_iso_gb: str
    accent_color: str
    iso_hints: tuple[str, ...] = ()
    is_custom_iso: bool = False


@dataclass(frozen=True)
class BootKeyEntry:
    """Common PC/laptop vendor boot menu and BIOS keys."""

    vendor: str
    boot_menu_key: str
    bios_key: str


@dataclass
class UsbDrive:
    """Represents a removable USB storage device safe to target."""

    device_id: str  # Linux: "/dev/sdb", Windows: "1" (disk number)
    display_path: str  # Linux: "/dev/sdb", Windows: "Disk 1 (E:)"
    name: str  # Human-readable model/vendor
    size_bytes: int
    mountpoints: List[str] = field(default_factory=list)
    filesystem: str = ""
    label: str = ""
    bus_type: str = "USB"
    is_removable: bool = True
    usb_speed_mbps: int = 0  # e.g. 480 (USB 2.0), 5000 (USB 3.0), 10000 (USB 3.2)
    usb_generation: str = ""  # e.g. "USB 2.0", "USB 3.0", "USB 3.2"
    is_read_only: bool = False

    @property
    def is_usb2_or_slower(self) -> bool:
        return 0 < self.usb_speed_mbps <= 480

    @property
    def size_gb(self) -> float:
        return self.size_bytes / (1000 ** 3)

    @property
    def size_gib(self) -> float:
        return self.size_bytes / (1024 ** 3)

    @property
    def size_human(self) -> str:
        if self.size_bytes <= 0:
            return "0 B"
        gb = self.size_bytes / (1000 ** 3)
        if gb >= 1000:
            return f"{gb / 1000:.2f} TB"
        if gb >= 1:
            return f"{gb:.1f} GB"
        mb = self.size_bytes / (1000 ** 2)
        return f"{mb:.0f} MB"

    @property
    def summary_title(self) -> str:
        clean_name = self.name.strip() or "USB Drive"
        return f"{clean_name} ({self.size_human})"


@dataclass
class ProgressUpdate:
    """Progress payload emitted during flashing or formatting."""

    phase: str  # "prepare", "writing", "verifying", "syncing", "formatting", "done", "error"
    fraction: float = 0.0  # 0.0 .. 1.0
    bytes_done: int = 0
    bytes_total: int = 0
    speed_mb_s: float = 0.0
    eta_seconds: Optional[int] = None
    message: str = ""


@dataclass
class OperationResult:
    """Outcome of a flash or format operation."""

    success: bool
    message: str
    sha256: Optional[str] = None
    details: str = ""


@dataclass
class IsoFileInfo:
    """Inspected local ISO/IMG file metadata."""

    path: Path
    name: str
    size_bytes: int
    matched_distro_id: Optional[str] = None

    @property
    def size_human(self) -> str:
        gb = self.size_bytes / (1024 ** 3)
        if gb >= 1:
            return f"{gb:.2f} GiB"
        mb = self.size_bytes / (1024 ** 2)
        return f"{mb:.1f} MiB"
