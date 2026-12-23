"""Windows USB detection, UAC on-demand raw ISO flashing, and diskpart formatting backend."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

from ..models import FormatFilesystem, OperationResult, ProgressUpdate, UsbDrive
from .base import (
    DriveBackend,
    ProgressCallback,
    classify_usb_speed,
    sanitize_volume_label,
    validate_iso_path,
)

WIN_CHUNK_SIZE = 1024 * 1024  # 1 MiB (sector-aligned)
SECTOR_SIZE = 512

_POWERSHELL_LIST_USB = r"""
$disks = Get-Disk | Where-Object {
    $_.BusType -eq 'USB' -and (-not $_.IsSystem) -and (-not $_.IsBoot) -and ($_.Size -gt 0)
}
$result = @()
foreach ($d in $disks) {
    $parts = Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue
    $letters = @()
    $fs = ''
    $label = ''
    foreach ($p in $parts) {
        if ($p.DriveLetter) {
            $letters += ($p.DriveLetter + ':')
            $vol = Get-Volume -DriveLetter $p.DriveLetter -ErrorAction SilentlyContinue
            if ($vol) {
                if (-not $fs -and $vol.FileSystem) { $fs = [string]$vol.FileSystem }
                if (-not $label -and $vol.FileSystemLabel) { $label = [string]$vol.FileSystemLabel }
            }
        }
    }
    $result += [PSCustomObject]@{
        Number = [int]$d.Number
        FriendlyName = [string]$d.FriendlyName
        Size = [int64]$d.Size
        BusType = [string]$d.BusType
        IsSystem = [bool]$d.IsSystem
        IsBoot = [bool]$d.IsBoot
        IsReadOnly = [bool]$d.IsReadOnly
        DriveLetters = $letters
        FileSystem = $fs
        Label = $label
    }
}
$result | ConvertTo-Json -Depth 4 -Compress
"""


def parse_windows_usb_drives(
    raw_data: Any,
    system_drive_letter: str = "C:",
) -> List[UsbDrive]:
    """Parse PowerShell Get-Disk JSON output and return ONLY safe USB drives."""
    if not raw_data:
        return []
    items = [raw_data] if isinstance(raw_data, dict) else list(raw_data)
    sys_letter = (system_drive_letter or "C:").upper().rstrip("\\")
    drives: List[UsbDrive] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        bus = str(item.get("BusType") or "").strip().upper()
        if bus != "USB":
            continue
        if bool(item.get("IsSystem")) or bool(item.get("IsBoot")):
            continue

        try:
            disk_num = int(item.get("Number"))
            size_bytes = int(item.get("Size") or 0)
        except (TypeError, ValueError):
            continue
        if disk_num < 0 or size_bytes <= 0:
            continue

        raw_letters = item.get("DriveLetters") or []
        if isinstance(raw_letters, str):
            raw_letters = [raw_letters]
        letters = [str(l).strip().upper() for l in raw_letters if str(l).strip()]
        if any(l == sys_letter for l in letters):
            continue

        name = str(item.get("FriendlyName") or "USB Drive").strip()
        letter_suffix = f" ({', '.join(letters)})" if letters else ""
        display_path = f"Disk {disk_num}{letter_suffix}"

        drives.append(
            UsbDrive(
                device_id=str(disk_num),
                display_path=display_path,
                name=name,
                size_bytes=size_bytes,
                mountpoints=letters,
                filesystem=str(item.get("FileSystem") or "").strip(),
                label=str(item.get("Label") or "").strip(),
                bus_type="USB",
                is_removable=True,
                usb_speed_mbps=int(item.get("UsbSpeedMbps") or 0),
                usb_generation=classify_usb_speed(int(item.get("UsbSpeedMbps") or 0)),
                is_read_only=bool(item.get("IsReadOnly")),
            )
        )
    return drives


def _creation_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def list_windows_usb_drives() -> List[UsbDrive]:
    """Query Windows PowerShell for safe removable USB drives."""
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _POWERSHELL_LIST_USB],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
            creationflags=_creation_flags(),
        )
        out = proc.stdout.strip()
        if not out:
            return []
        data = json.loads(out)
        sys_drive = os.environ.get("SystemDrive", "C:")
        return parse_windows_usb_drives(data, system_drive_letter=sys_drive)
    except Exception:
        return []


def _write_status_file(status_file: Optional[Path], update: ProgressUpdate) -> None:
    payload = {
        "phase": update.phase,
        "fraction": round(update.fraction, 4),
        "bytes_done": update.bytes_done,
        "bytes_total": update.bytes_total,
        "speed_mb_s": round(update.speed_mb_s, 2),
        "eta_seconds": update.eta_seconds,
        "message": update.message,
    }
    if status_file is None:
        print(json.dumps(payload, ensure_ascii=False), flush=True)
        return
    tmp = status_file.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(status_file)
    except Exception:
        pass


def _run_diskpart_script(lines: List[str]) -> subprocess.CompletedProcess[str]:
    with tempfile.NamedTemporaryFile(
        "w", suffix=".txt", delete=False, encoding="ascii"
    ) as handle:
        handle.write("\n".join(lines) + "\n")
        script_path = Path(handle.name)
    try:
        return subprocess.run(
            ["diskpart", "/s", str(script_path)],
            capture_output=True,
            text=True,
            check=False,
            creationflags=_creation_flags(),
        )
    finally:
        try:
            script_path.unlink(missing_ok=True)
        except OSError:
            pass


def _verify_windows_disk_is_safe_usb(disk_id: str) -> Optional[UsbDrive]:
    if not re.match(r"^\d+$", disk_id.strip()):
        return None
    for drive in list_windows_usb_drives():
        if drive.device_id == disk_id.strip():
            return drive
    return None


def run_windows_flash_helper(
    iso_path: Path,
    disk_id: str,
    verify: bool = True,
    status_file: Optional[Path] = None,
) -> int:
    """Elevated Windows helper that writes an ISO directly to \\\\.\\PhysicalDriveN."""
    err = validate_iso_path(iso_path)
    if err:
        _write_status_file(status_file, ProgressUpdate(phase="error", message=err))
        return 1

    target = _verify_windows_disk_is_safe_usb(disk_id)
    if target is None:
        _write_status_file(
            status_file,
            ProgressUpdate(
                phase="error",
                message=f"Safety lock: Disk {disk_id} is not a safe removable USB drive.",
            ),
        )
        return 2

    iso_size = iso_path.stat().st_size
    if iso_size > target.size_bytes:
        _write_status_file(
            status_file,
            ProgressUpdate(
                phase="error",
                message="USB drive is smaller than the selected ISO file.",
            ),
        )
        return 3

    try:
        _write_status_file(status_file, ProgressUpdate(phase="prepare", fraction=0.0))

        # Clean existing partitions so Windows releases all volume handles on this USB disk.
        dp = _run_diskpart_script([f"select disk {target.device_id}", "clean", "exit"])
        if dp.returncode != 0:
            raise RuntimeError(dp.stderr.strip() or dp.stdout.strip() or "diskpart clean failed")
        time.sleep(0.8)

        raw_path = f"\\\\.\\PhysicalDrive{target.device_id}"
        write_hash = hashlib.sha256()
        written = 0
        start_ts = time.monotonic()
        last_emit = 0.0
        samples: Deque[Tuple[float, int]] = deque([(start_ts, 0)], maxlen=16)

        with iso_path.open("rb") as src, open(raw_path, "r+b", buffering=0) as dst:
            while True:
                chunk = src.read(WIN_CHUNK_SIZE)
                if not chunk:
                    break
                write_hash.update(chunk)
                # Pad final partial sector to 512-byte boundary required by raw disk writes.
                rem = len(chunk) % SECTOR_SIZE
                out_chunk = chunk if rem == 0 else chunk + b"\x00" * (SECTOR_SIZE - rem)
                dst.write(out_chunk)
                written += len(chunk)

                now = time.monotonic()
                samples.append((now, written))
                if now - last_emit >= 0.25 or written >= iso_size:
                    win_t0, win_b0 = samples[0]
                    win_dt = max(now - win_t0, 0.001)
                    speed_bps = max((written - win_b0) / win_dt, 1.0)
                    speed = speed_bps / (1024 * 1024)
                    remaining = max(iso_size - written, 0)
                    eta = int(round(remaining / speed_bps)) if remaining > 0 else 0
                    frac = min(written / iso_size, 1.0)
                    _write_status_file(
                        status_file,
                        ProgressUpdate(
                            phase="writing",
                            fraction=frac * (0.8 if verify else 0.95),
                            bytes_done=written,
                            bytes_total=iso_size,
                            speed_mb_s=speed,
                            eta_seconds=eta,
                        ),
                    )
                    last_emit = now

            _write_status_file(
                status_file,
                ProgressUpdate(
                    phase="syncing",
                    fraction=0.82 if verify else 0.97,
                    bytes_done=iso_size,
                    bytes_total=iso_size,
                ),
            )
            dst.flush()

        expected_sha = write_hash.hexdigest()

        if verify:
            read_hash = hashlib.sha256()
            read_done = 0
            last_emit = 0.0
            with open(raw_path, "rb", buffering=0) as check_fd:
                while read_done < iso_size:
                    remaining = iso_size - read_done
                    to_read = min(WIN_CHUNK_SIZE, remaining)
                    aligned_read = (
                        to_read
                        if to_read % SECTOR_SIZE == 0
                        else to_read + (SECTOR_SIZE - (to_read % SECTOR_SIZE))
                    )
                    block = check_fd.read(aligned_read)
                    if not block:
                        break
                    useful = block[:to_read]
                    read_hash.update(useful)
                    read_done += len(useful)
                    now = time.monotonic()
                    if now - last_emit >= 0.25 or read_done >= iso_size:
                        vfrac = min(read_done / iso_size, 1.0)
                        _write_status_file(
                            status_file,
                            ProgressUpdate(
                                phase="verifying",
                                fraction=0.82 + (vfrac * 0.17),
                                bytes_done=read_done,
                                bytes_total=iso_size,
                            ),
                        )
                        last_emit = now

            if read_hash.hexdigest() != expected_sha:
                _write_status_file(
                    status_file,
                    ProgressUpdate(
                        phase="error",
                        message="Verification mismatch: written USB data does not match ISO.",
                    ),
                )
                return 4

        _write_status_file(
            status_file,
            ProgressUpdate(
                phase="done",
                fraction=1.0,
                bytes_done=iso_size,
                bytes_total=iso_size,
                message=expected_sha,
            ),
        )
        return 0
    except Exception as exc:
        _write_status_file(status_file, ProgressUpdate(phase="error", message=str(exc)))
        return 5


def run_windows_format_helper(
    disk_id: str,
    filesystem: FormatFilesystem,
    label: str,
    status_file: Optional[Path] = None,
) -> int:
    """Elevated Windows helper that restores & formats a USB drive via diskpart."""
    target = _verify_windows_disk_is_safe_usb(disk_id)
    if target is None:
        _write_status_file(
            status_file,
            ProgressUpdate(
                phase="error",
                message=f"Safety lock: Disk {disk_id} is not a safe removable USB drive.",
            ),
        )
        return 2

    if filesystem not in (FormatFilesystem.EXFAT, FormatFilesystem.FAT32, FormatFilesystem.NTFS):
        _write_status_file(
            status_file,
            ProgressUpdate(
                phase="error",
                message=f"Unsupported filesystem on Windows: {filesystem.value}",
            ),
        )
        return 3

    safe_label = sanitize_volume_label(label, filesystem)
    try:
        _write_status_file(status_file, ProgressUpdate(phase="formatting", fraction=0.25))
        dp = _run_diskpart_script(
            [
                f"select disk {target.device_id}",
                "clean",
                "create partition primary",
                f'format fs={filesystem.value} quick label="{safe_label}"',
                "assign",
                "exit",
            ]
        )
        if dp.returncode != 0:
            raise RuntimeError(dp.stderr.strip() or dp.stdout.strip() or "diskpart format failed")
        _write_status_file(status_file, ProgressUpdate(phase="done", fraction=1.0, message="OK"))
        return 0
    except Exception as exc:
        _write_status_file(status_file, ProgressUpdate(phase="error", message=str(exc)))
        return 5


def _is_windows_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except Exception:
        return False


class WindowsDriveBackend(DriveBackend):
    """Windows implementation using PowerShell USB detection + on-demand UAC helper."""

    platform_name = "windows"

    def list_usb_drives(self) -> List[UsbDrive]:
        return list_windows_usb_drives()

    def supported_filesystems(self) -> List[FormatFilesystem]:
        return [FormatFilesystem.EXFAT, FormatFilesystem.FAT32, FormatFilesystem.NTFS]

    def _launch_elevated_and_wait(
        self,
        helper_args: List[str],
        progress_cb: Optional[ProgressCallback],
    ) -> OperationResult:
        with tempfile.TemporaryDirectory(prefix="pinguin-drive-") as tmp_dir:
            status_file = Path(tmp_dir) / "status.json"
            full_args = [*helper_args, "--status-file", str(status_file)]

            if getattr(sys, "frozen", False):
                exe = sys.executable
                params = subprocess.list2cmdline(full_args)
            else:
                exe = sys.executable
                main_script = str(Path(__file__).resolve().parent.parent / "__main__.py")
                params = subprocess.list2cmdline([main_script, *full_args])

            if _is_windows_admin():
                cmd = [exe, *full_args] if getattr(sys, "frozen", False) else [
                    exe,
                    str(Path(__file__).resolve().parent.parent / "__main__.py"),
                    *full_args,
                ]
                proc = subprocess.Popen(cmd, creationflags=_creation_flags())
                while proc.poll() is None:
                    self._poll_status(status_file, progress_cb)
                    time.sleep(0.2)
                return self._finalize_status(status_file, progress_cb)

            # On-demand UAC elevation (SW_HIDE = 0)
            rc = ctypes.windll.shell32.ShellExecuteW(  # type: ignore[attr-defined]
                None, "runas", exe, params, None, 0
            )
            if rc <= 32:
                return OperationResult(
                    success=False,
                    message="Administrator permission (UAC) was cancelled or denied.",
                )

            # Wait for elevated helper to start writing status and reach terminal state.
            start_wait = time.monotonic()
            while True:
                data = self._poll_status(status_file, progress_cb)
                if data and data.get("phase") in ("done", "error"):
                    break
                if not data and (time.monotonic() - start_wait) > 25.0:
                    return OperationResult(
                        success=False,
                        message="Timed out waiting for elevated helper process.",
                    )
                time.sleep(0.25)

            return self._finalize_status(status_file, progress_cb)

    @staticmethod
    def _poll_status(
        status_file: Path,
        progress_cb: Optional[ProgressCallback],
    ) -> Optional[Dict[str, Any]]:
        if not status_file.is_file():
            return None
        try:
            data = json.loads(status_file.read_text(encoding="utf-8"))
        except Exception:
            return None
        if progress_cb is not None:
            eta_raw = data.get("eta_seconds")
            progress_cb(
                ProgressUpdate(
                    phase=str(data.get("phase", "")),
                    fraction=float(data.get("fraction", 0.0)),
                    bytes_done=int(data.get("bytes_done", 0)),
                    bytes_total=int(data.get("bytes_total", 0)),
                    speed_mb_s=float(data.get("speed_mb_s", 0.0)),
                    eta_seconds=int(eta_raw) if eta_raw is not None else None,
                    message=str(data.get("message", "")),
                )
            )
        return data

    @staticmethod
    def _finalize_status(
        status_file: Path,
        progress_cb: Optional[ProgressCallback],
    ) -> OperationResult:
        data = WindowsDriveBackend._poll_status(status_file, progress_cb) or {}
        if data.get("phase") == "done":
            msg = str(data.get("message", ""))
            return OperationResult(
                success=True,
                message="OK",
                sha256=msg if msg and msg != "OK" else None,
            )
        return OperationResult(
            success=False,
            message=str(data.get("message") or "Operation failed."),
        )

    def flash_iso(
        self,
        iso_path: Path,
        drive: UsbDrive,
        verify: bool = True,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> OperationResult:
        args = ["--helper-flash", "--iso", str(iso_path), "--device", drive.device_id]
        if verify:
            args.append("--verify")
        return self._launch_elevated_and_wait(args, progress_cb)

    def format_drive(
        self,
        drive: UsbDrive,
        filesystem: FormatFilesystem,
        label: str,
        progress_cb: Optional[ProgressCallback] = None,
    ) -> OperationResult:
        safe_label = sanitize_volume_label(label, filesystem)
        args = [
            "--helper-format",
            "--device",
            drive.device_id,
            "--fs",
            filesystem.value,
            "--label",
            safe_label,
        ]
        return self._launch_elevated_and_wait(args, progress_cb)

    def eject_drive(self, drive: UsbDrive) -> OperationResult:
        """Safely eject a Windows USB drive via Shell.Application."""
        if not drive.mountpoints:
            return OperationResult(success=True, message="OK")
        try:
            letter = drive.mountpoints[0].rstrip("\\")
            ps = (
                f"$sh = New-Object -ComObject Shell.Application; "
                f"$sh.Namespace(17).ParseName('{letter}').InvokeVerb('Eject')"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
                creationflags=_creation_flags(),
            )
            return OperationResult(success=True, message="OK")
        except Exception as exc:
            return OperationResult(success=False, message=str(exc))
