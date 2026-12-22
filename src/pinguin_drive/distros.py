"""Curated beginner-friendly Linux distribution catalog, ISO helpers, and boot-key guide."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Callable, List, Optional

from .models import BootKeyEntry, DistroInfo, IsoFileInfo

DISTRO_CATALOG: tuple[DistroInfo, ...] = (
    DistroInfo(
        id="linux-mint",
        name="Linux Mint",
        edition="Cinnamon",
        badge_key="distro.mint.badge",
        summary_key="distro.mint.summary",
        best_for_key="distro.mint.best_for",
        download_url="https://linuxmint.com/download.php",
        min_usb_gb=4,
        approx_iso_gb="~2.9 GB",
        accent_color="#69b53f",
        iso_hints=("linuxmint", "mint"),
    ),
    DistroInfo(
        id="fedora-workstation",
        name="Fedora Workstation",
        edition="GNOME",
        badge_key="distro.fedora.badge",
        summary_key="distro.fedora.summary",
        best_for_key="distro.fedora.best_for",
        download_url="https://fedoraproject.org/workstation/download",
        min_usb_gb=4,
        approx_iso_gb="~2.4 GB",
        accent_color="#3c6eb4",
        iso_hints=("fedora",),
    ),
    DistroInfo(
        id="ubuntu-lts",
        name="Ubuntu Desktop",
        edition="LTS",
        badge_key="distro.ubuntu.badge",
        summary_key="distro.ubuntu.summary",
        best_for_key="distro.ubuntu.best_for",
        download_url="https://ubuntu.com/download/desktop",
        min_usb_gb=8,
        approx_iso_gb="~5.8 GB",
        accent_color="#e95420",
        iso_hints=("ubuntu",),
    ),
    DistroInfo(
        id="zorin-os",
        name="Zorin OS",
        edition="Core",
        badge_key="distro.zorin.badge",
        summary_key="distro.zorin.summary",
        best_for_key="distro.zorin.best_for",
        download_url="https://zorin.com/os/download/",
        min_usb_gb=8,
        approx_iso_gb="~3.6 GB",
        accent_color="#15a6f0",
        iso_hints=("zorin",),
    ),
    DistroInfo(
        id="bazzite",
        name="Bazzite",
        edition="Gaming",
        badge_key="distro.bazzite.badge",
        summary_key="distro.bazzite.summary",
        best_for_key="distro.bazzite.best_for",
        download_url="https://bazzite.gg/",
        min_usb_gb=8,
        approx_iso_gb="~6.5 GB",
        accent_color="#7b5cf0",
        iso_hints=("bazzite",),
    ),
    DistroInfo(
        id="linux-mint-xfce",
        name="Linux Mint XFCE",
        edition="Lightweight",
        badge_key="distro.mint_xfce.badge",
        summary_key="distro.mint_xfce.summary",
        best_for_key="distro.mint_xfce.best_for",
        download_url="https://linuxmint.com/download.php",
        min_usb_gb=4,
        approx_iso_gb="~2.8 GB",
        accent_color="#3d9970",
        iso_hints=("xfce", "mx-"),
    ),
    DistroInfo(
        id="custom-iso",
        name="Custom ISO",
        edition="Local File",
        badge_key="distro.custom.badge",
        summary_key="distro.custom.summary",
        best_for_key="distro.custom.best_for",
        download_url="",
        min_usb_gb=4,
        approx_iso_gb="—",
        accent_color="#6c757d",
        iso_hints=(),
        is_custom_iso=True,
    ),
)

BOOT_KEY_GUIDE: tuple[BootKeyEntry, ...] = (
    BootKeyEntry("Lenovo", "F12 (or Novo button)", "F2 / Fn+F2"),
    BootKeyEntry("HP", "F9 / Esc", "F10"),
    BootKeyEntry("Dell", "F12", "F2"),
    BootKeyEntry("ASUS", "F8 / Esc", "F2 / Del"),
    BootKeyEntry("Acer", "F12", "F2"),
    BootKeyEntry("MSI", "F11", "Del"),
    BootKeyEntry("Gigabyte", "F12", "Del"),
    BootKeyEntry("Apple (Intel Mac)", "Option (Alt)", "—"),
)

SUPPORTED_IMAGE_SUFFIXES = (".iso", ".img")


def get_distro_by_id(distro_id: str) -> Optional[DistroInfo]:
    """Look up a curated distro by its identifier."""
    for distro in DISTRO_CATALOG:
        if distro.id == distro_id:
            return distro
    return None


def guess_distro_from_filename(filename: str) -> Optional[str]:
    """Guess a curated distro ID from an ISO filename."""
    low = filename.lower()
    if "xfce" in low and "mint" in low:
        return "linux-mint-xfce"
    for distro in DISTRO_CATALOG:
        if distro.is_custom_iso:
            continue
        for hint in distro.iso_hints:
            if hint in low:
                return distro.id
    return None


def inspect_iso_file(path: Path) -> IsoFileInfo:
    """Inspect a local ISO/IMG file and return basic metadata."""
    resolved = path.expanduser().resolve()
    size = resolved.stat().st_size if resolved.is_file() else 0
    return IsoFileInfo(
        path=resolved,
        name=resolved.name,
        size_bytes=size,
        matched_distro_id=guess_distro_from_filename(resolved.name),
    )


def find_recent_isos(
    search_dirs: Optional[List[Path]] = None,
    limit: int = 8,
) -> List[IsoFileInfo]:
    """Scan common Downloads folders for recently downloaded .iso/.img files."""
    if search_dirs is None:
        home = Path.home()
        search_dirs = [
            home / "Downloads",
            home / "Desktop",
            home / "Schreibtisch",
        ]
    found: List[tuple[float, Path]] = []
    seen: set[Path] = set()
    for folder in search_dirs:
        if not folder.is_dir():
            continue
        try:
            for entry in folder.iterdir():
                if not entry.is_file():
                    continue
                if entry.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
                    continue
                resolved = entry.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                try:
                    stat = resolved.stat()
                    if stat.st_size > 10 * 1024 * 1024:  # ignore tiny dummy files (< 10 MB)
                        found.append((stat.st_mtime, resolved))
                except OSError:
                    continue
        except OSError:
            continue

    found.sort(key=lambda item: item[0], reverse=True)
    return [inspect_iso_file(path) for _, path in found[:limit]]


def compute_sha256(
    path: Path,
    progress_cb: Optional[Callable[[float], None]] = None,
    chunk_size: int = 4 * 1024 * 1024,
) -> str:
    """Compute SHA-256 hex digest of a file with optional progress callback."""
    total = max(path.stat().st_size, 1)
    done = 0
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
            done += len(chunk)
            if progress_cb is not None:
                progress_cb(min(done / total, 1.0))
    return digest.hexdigest()


_SHA256_TOKEN_RE = re.compile(r"\b([a-fA-F0-9]{64})\b")


def extract_sha256_token(raw_input: str) -> str:
    """Extract a 64-char SHA-256 hex digest from pasted text (supports sha256sum lines)."""
    cleaned = (raw_input or "").strip()
    if not cleaned:
        return ""
    match = _SHA256_TOKEN_RE.search(cleaned)
    if match:
        return match.group(1).lower()
    return cleaned.lower()


def compare_sha256(computed_digest: str, expected_input: str) -> Optional[bool]:
    """Compare computed SHA-256 against user-pasted checksum. Returns None if input is empty."""
    expected = extract_sha256_token(expected_input)
    if not expected:
        return None
    return computed_digest.strip().lower() == expected

