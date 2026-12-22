"""Platform dispatcher for PinguinDrive USB backends."""

from __future__ import annotations

import sys

from .base import DriveBackend


def get_backend() -> DriveBackend:
    """Return the appropriate USB backend for the current operating system."""
    if sys.platform.startswith("win"):
        from .windows import WindowsDriveBackend

        return WindowsDriveBackend()
    from .linux import LinuxDriveBackend

    return LinuxDriveBackend()


__all__ = ["DriveBackend", "get_backend"]
