"""CLI, privileged helper, and GUI entrypoint for PinguinDrive (Linux + Windows)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

# Ensure package imports work even when launched directly by pkexec (which strips PYTHONPATH).
_SRC_ROOT = str(Path(__file__).resolve().parent.parent)
if _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)

from pinguin_drive import APP_NAME, __version__  # noqa: E402
from pinguin_drive.backend import get_backend  # noqa: E402
from pinguin_drive.i18n import set_language  # noqa: E402
from pinguin_drive.models import FormatFilesystem  # noqa: E402
from pinguin_drive.settings import load_saved_language  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pinguin-drive",
        description="Beginner-friendly Linux bootable USB stick creator & USB formatter.",
    )
    parser.add_argument(
        "iso",
        nargs="?",
        help="Optional .iso or .img file to pre-select.",
    )
    parser.add_argument(
        "--lang",
        help="Override UI language code (e.g. 'de' or 'en').",
    )
    parser.add_argument(
        "--ui",
        choices=("auto", "gtk", "win"),
        default="auto",
        help="Force a specific UI backend (defaults to GTK4 on Linux, CustomTkinter on Windows).",
    )
    parser.add_argument(
        "--list-drives",
        action="store_true",
        help="List detected removable USB drives as JSON and exit.",
    )
    parser.add_argument(
        "--helper-flash",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--helper-format",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--iso", dest="helper_iso", help=argparse.SUPPRESS)
    parser.add_argument("--device", dest="helper_device", help=argparse.SUPPRESS)
    parser.add_argument("--verify", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--fs", dest="helper_fs", help=argparse.SUPPRESS)
    parser.add_argument("--label", dest="helper_label", default="USB-STICK", help=argparse.SUPPRESS)
    parser.add_argument("--status-file", dest="status_file", help=argparse.SUPPRESS)
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.lang:
        set_language(args.lang)
    else:
        saved_lang = load_saved_language()
        if saved_lang:
            set_language(saved_lang)

    # Privileged helper modes (invoked via pkexec on Linux or UAC runas on Windows)
    if args.helper_flash:
        if not args.helper_iso or not args.helper_device:
            print("Missing --iso or --device", file=sys.stderr)
            return 1
        if sys.platform.startswith("win"):
            from pinguin_drive.backend.windows import run_windows_flash_helper

            return run_windows_flash_helper(
                Path(args.helper_iso),
                args.helper_device,
                verify=bool(args.verify),
                status_file=Path(args.status_file) if args.status_file else None,
            )
        from pinguin_drive.backend.linux import run_linux_flash_helper

        return run_linux_flash_helper(
            Path(args.helper_iso),
            args.helper_device,
            verify=bool(args.verify),
        )

    if args.helper_format:
        if not args.helper_device or not args.helper_fs:
            print("Missing --device or --fs", file=sys.stderr)
            return 1
        fs = FormatFilesystem(args.helper_fs.lower())
        if sys.platform.startswith("win"):
            from pinguin_drive.backend.windows import run_windows_format_helper

            return run_windows_format_helper(
                args.helper_device,
                fs,
                args.helper_label,
                status_file=Path(args.status_file) if args.status_file else None,
            )
        from pinguin_drive.backend.linux import run_linux_format_helper

        return run_linux_format_helper(args.helper_device, fs, args.helper_label)

    if args.list_drives:
        backend = get_backend()
        drives = backend.list_usb_drives()
        payload = [
            {
                "device_id": d.device_id,
                "display_path": d.display_path,
                "name": d.name,
                "size_bytes": d.size_bytes,
                "size_human": d.size_human,
                "filesystem": d.filesystem,
                "label": d.label,
                "mountpoints": d.mountpoints,
            }
            for d in drives
        ]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    initial_iso = Path(args.iso).expanduser().resolve() if args.iso else None
    use_win = args.ui == "win" or (args.ui == "auto" and sys.platform.startswith("win"))
    if use_win:
        from pinguin_drive.ui.win_app import run_windows_app

        return run_windows_app(initial_iso=initial_iso)

    from pinguin_drive.ui.gtk_app import run_gtk_app

    return run_gtk_app(initial_iso=initial_iso)


if __name__ == "__main__":
    raise SystemExit(main())
