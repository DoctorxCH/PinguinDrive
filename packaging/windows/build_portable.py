"""Build a standalone portable Windows .exe for PinguinDrive using PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
LOCALES = SRC / "pinguin_drive" / "locales"
ASSETS = SRC / "pinguin_drive" / "assets"
ENTRY = SRC / "pinguin_drive" / "__main__.py"


def main() -> int:
    sep = ";" if sys.platform.startswith("win") else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "PinguinDrive-Windows-Portable",
        "--paths",
        str(SRC),
        "--add-data",
        f"{LOCALES}{sep}pinguin_drive/locales",
        "--add-data",
        f"{ASSETS}{sep}pinguin_drive/assets",
        "--collect-all",
        "customtkinter",
        str(ENTRY),
    ]
    print("Running:", " ".join(cmd))
    return subprocess.call(cmd, cwd=str(ROOT))


if __name__ == "__main__":
    raise SystemExit(main())
