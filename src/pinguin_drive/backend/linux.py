"""Linux USB detection, pkexec ISO flashing, and drive formatting backend."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

from ..models import FormatFilesystem, OperationResult, ProgressUpdate, UsbDrive
from .base import (
    CRITICAL_LINUX_MOUNTPOINTS,
    DriveBackend,
    ProgressCallback,
    classify_usb_speed,
    sanitize_volume_label,
    validate_iso_path,
)

CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB


def _collect_mountpoints(node: Dict[str, Any]) -> List[str]:
    """Collect all non-empty mountpoints from a disk node and its children."""
    mounts: List[str] = []
    for key in ("mountpoints", "mountpoint"):
        val = node.get(key)
        if isinstance(val, list):
            for item in val:
                if item and str(item).strip():
                    mounts.append(str(item).strip())
        elif isinstance(val, str) and val.strip():
            mounts.append(val.strip())
    for child in node.get("children") or []:
        if isinstance(child, dict):
            mounts.extend(_collect_mountpoints(child))
    return mounts


def _collect_first_meta(node: Dict[str, Any], field: str) -> str:
    val = node.get(field)
    if val:
        return str(val).strip()
    for child in node.get("children") or []:
        if isinstance(child, dict):
            child_val = child.get(field)
            if child_val:
                return str(child_val).strip()
    return ""


def _is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return False


def _detect_linux_usb_speed_mbps(block_name: str) -> int:
    """Walk sysfs parent chain for /sys/block/<name>/device to read USB speed in Mbit/s."""
    if not block_name:
        return 0
    sys_dev = Path("/sys/block") / block_name / "device"
    if not sys_dev.exists():
        return 0
    try:
        cur = sys_dev.resolve()
        for _ in range(8):
            speed_file = cur / "speed"
            if speed_file.is_file():
                raw = speed_file.read_text(encoding="utf-8", errors="ignore").strip()
                if raw.isdigit():
                    return int(raw)
            if cur.parent == cur:
                break
            cur = cur.parent
    except OSError:
        return 0
    return 0


def parse_lsblk_usb_drives(
    lsblk_json: Dict[str, Any],
    speed_lookup: Optional[Any] = None,
) -> List[UsbDrive]:
    """Parse `lsblk -J -b` JSON output and return ONLY safe removable USB disks."""
    drives: List[UsbDrive] = []
    for dev in lsblk_json.get("blockdevices") or []:
        if not isinstance(dev, dict):
            continue
        if str(dev.get("type", "")).lower() != "disk":
            continue

        dev_name = str(dev.get("name") or "").strip()
        path = str(dev.get("path") or f"/dev/{dev_name}").strip()
        if not path.startswith("/dev/") or any(
            path.startswith(prefix) for prefix in ("/dev/loop", "/dev/zram", "/dev/ram")
        ):
            continue

        tran = str(dev.get("tran") or "").strip().lower()
        rm = _is_truthy(dev.get("rm"))
        hotplug = _is_truthy(dev.get("hotplug"))
        if tran != "usb" and not (rm and hotplug):
            continue

        mounts = _collect_mountpoints(dev)
        if any(m in CRITICAL_LINUX_MOUNTPOINTS for m in mounts):
            continue

        try:
            size_bytes = int(dev.get("size") or 0)
        except (TypeError, ValueError):
            size_bytes = 0
        if size_bytes <= 0:
            continue

        vendor = str(dev.get("vendor") or "").strip()
        model = str(dev.get("model") or "").strip()
        display_name = " ".join(part for part in (vendor, model) if part) or "USB Drive"
        speed_mbps = (
            int(speed_lookup(dev_name))
            if callable(speed_lookup)
            else _detect_linux_usb_speed_mbps(dev_name)
        )
        is_ro = _is_truthy(dev.get("ro"))

        drives.append(
            UsbDrive(
                device_id=path,
                display_path=path,
                name=display_name,
                size_bytes=size_bytes,
                mountpoints=mounts,
                filesystem=_collect_first_meta(dev, "fstype"),
                label=_collect_first_meta(dev, "label"),
                bus_type=tran.upper() or "USB",
                is_removable=True,
                usb_speed_mbps=speed_mbps,
                usb_generation=classify_usb_speed(speed_mbps),
                is_read_only=is_ro,
            )
        )
    return drives


def list_linux_usb_drives() -> List[UsbDrive]:
    """Query lsblk for safe removable USB drives."""
    cmd = [
        "lsblk",
        "-J",
        "-b",
        "-o",
        "NAME,PATH,SIZE,MODEL,VENDOR,TRAN,RM,RO,TYPE,HOTPLUG,MOUNTPOINTS,FSTYPE,LABEL",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10)
        data = json.loads(proc.stdout)
        return parse_lsblk_usb_drives(data)
    except Exception:
        return []


def _emit_json_progress(update: ProgressUpdate) -> None:
    payload = {
        "phase": update.phase,
        "fraction": round(update.fraction, 4),
        "bytes_done": update.bytes_done,
        "bytes_total": update.bytes_total,
        "speed_mb_s": round(update.speed_mb_s, 2),
        "eta_seconds": update.eta_seconds,
        "message": update.message,
    }
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def _unmount_linux_device_partitions(device_path: str) -> None:
    """Unmount all mounted partitions belonging to `device_path`."""
    try:
        proc = subprocess.run(
            ["lsblk", "-ln", "-o", "PATH,MOUNTPOINT", device_path],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        for line in proc.stdout.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and parts[1]:
                subprocess.run(["umount", "-f", parts[0]], check=False, capture_output=True)
    except Exception:
        pass


def _verify_linux_device_is_safe_usb(device_path: str) -> Optional[UsbDrive]:
    """Re-verify right before privileged write that `device_path` is a safe USB disk."""
    if not re.match(r"^/dev/[a-zA-Z0-9_-]+$", device_path):
        return None
    for drive in list_linux_usb_drives():
        if drive.device_id == device_path:
            return drive
    return None


def run_linux_flash_helper(iso_path: Path, device_path: str, verify: bool = True) -> int:
    """Privileged helper executed via pkexec to write an ISO to a Linux USB drive."""
    err = validate_iso_path(iso_path)
    if err:
        _emit_json_progress(ProgressUpdate(phase="error", message=err))
        return 1

    target = _verify_linux_device_is_safe_usb(device_path)
    if target is None:
        _emit_json_progress(
            ProgressUpdate(
                phase="error",
                message=f"Safety lock: {device_path} is not a removable USB drive.",
            )
        )
        return 2

    iso_size = iso_path.stat().st_size
    if iso_size > target.size_bytes:
        _emit_json_progress(
            ProgressUpdate(
                phase="error",
                message="USB drive is smaller than the selected ISO file.",
            )
        )
        return 3

    try:
        _emit_json_progress(ProgressUpdate(phase="prepare", fraction=0.0))
        _unmount_linux_device_partitions(device_path)

        write_hash = hashlib.sha256()
        written = 0
        start_ts = time.monotonic()
        last_emit = 0.0
        samples: Deque[Tuple[float, int]] = deque([(start_ts, 0)], maxlen=16)

        # Use O_DSYNC so progress and MB/s reflect real physical USB writes rather
        # than filling the Linux RAM page cache and stalling for minutes at fsync().
        open_flags = os.O_WRONLY | getattr(os, "O_DSYNC", getattr(os, "O_SYNC", 0))
        dst_fd = os.open(device_path, open_flags)
        try:
            with iso_path.open("rb") as src, os.fdopen(dst_fd, "wb", buffering=0) as dst:
                while True:
                    chunk = src.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    dst.write(chunk)
                    write_hash.update(chunk)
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
                        _emit_json_progress(
                            ProgressUpdate(
                                phase="writing",
                                fraction=frac * (0.8 if verify else 0.95),
                                bytes_done=written,
                                bytes_total=iso_size,
                                speed_mb_s=speed,
                                eta_seconds=eta,
                            )
                        )
                        last_emit = now

                _emit_json_progress(
                    ProgressUpdate(
                        phase="syncing",
                        fraction=0.82 if verify else 0.97,
                        bytes_done=iso_size,
                        bytes_total=iso_size,
                    )
                )
                os.fsync(dst.fileno())
        except Exception:
            try:
                os.close(dst_fd)
            except OSError:
                pass
            raise

        subprocess.run(["sync"], check=False)

        expected_sha = write_hash.hexdigest()

        if verify:
            read_hash = hashlib.sha256()
            read_done = 0
            last_emit = 0.0
            with open(device_path, "rb", buffering=0) as check_fd:
                while read_done < iso_size:
                    to_read = min(CHUNK_SIZE, iso_size - read_done)
                    block = check_fd.read(to_read)
                    if not block:
                        break
                    read_hash.update(block)
                    read_done += len(block)
                    now = time.monotonic()
                    if now - last_emit >= 0.2 or read_done >= iso_size:
                        vfrac = min(read_done / iso_size, 1.0)
                        _emit_json_progress(
                            ProgressUpdate(
                                phase="verifying",
                                fraction=0.82 + (vfrac * 0.17),
                                bytes_done=read_done,
                                bytes_total=iso_size,
                            )
                        )
                        last_emit = now

            if read_hash.hexdigest() != expected_sha:
                _emit_json_progress(
                    ProgressUpdate(
                        phase="error",
                        message="Verification mismatch: written USB data does not match ISO.",
                    )
                )
                return 4

        _emit_json_progress(
            ProgressUpdate(
                phase="done",
                fraction=1.0,
                bytes_done=iso_size,
                bytes_total=iso_size,
                message=expected_sha,
            )
        )
        return 0
    except Exception as exc:
        _emit_json_progress(ProgressUpdate(phase="error", message=str(exc)))
        return 5


def _first_partition_path(device_path: str) -> str:
    if device_path[-1].isdigit():
        return f"{device_path}p1"
    return f"{device_path}1"


def run_linux_format_helper(device_path: str, filesystem: FormatFilesystem, label: str) -> int:
    """Privileged helper executed via pkexec to restore & format a Linux USB drive."""
    target = _verify_linux_device_is_safe_usb(device_path)
    if target is None:
        _emit_json_progress(
            ProgressUpdate(
                phase="error",
                message=f"Safety lock: {device_path} is not a removable USB drive.",
            )
        )
        return 2

    safe_label = sanitize_volume_label(label, filesystem)
    try:
        _emit_json_progress(ProgressUpdate(phase="prepare", fraction=0.1))
        _unmount_linux_device_partitions(device_path)

        if shutil.which("wipefs"):
            subprocess.run(["wipefs", "-a", device_path], check=False, capture_output=True)

        _emit_json_progress(ProgressUpdate(phase="formatting", fraction=0.35))

        if filesystem == FormatFilesystem.FAT32:
            sfdisk_type = "c"
            parted_fs = "fat32"
        elif filesystem == FormatFilesystem.EXFAT:
            sfdisk_type = "7"
            parted_fs = "fat32"
        else:
            sfdisk_type = "83"
            parted_fs = "ext4"

        if shutil.which("sfdisk"):
            script = f"label: dos\n,,{sfdisk_type}\n"
            proc = subprocess.run(
                ["sfdisk", "--wipe", "always", device_path],
                input=script,
                text=True,
                capture_output=True,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.strip() or "sfdisk failed")
        elif shutil.which("parted"):
            subprocess.run(
                ["parted", "-s", device_path, "mklabel", "msdos"],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["parted", "-s", device_path, "mkpart", "primary", parted_fs, "1MiB", "100%"],
                check=True,
                capture_output=True,
                text=True,
            )
        else:
            raise RuntimeError("Neither sfdisk nor parted is installed.")

        if shutil.which("partprobe"):
            subprocess.run(["partprobe", device_path], check=False, capture_output=True)
        if shutil.which("udevadm"):
            subprocess.run(["udevadm", "settle", "--timeout=5"], check=False, capture_output=True)
        time.sleep(0.5)

        part_path = _first_partition_path(device_path)
        _emit_json_progress(ProgressUpdate(phase="formatting", fraction=0.65))

        if filesystem == FormatFilesystem.EXFAT:
            mkfs = shutil.which("mkfs.exfat")
            if not mkfs:
                raise RuntimeError(
                    "mkfs.exfat is not installed (install exfatprogs via your package manager)."
                )
            cmd = [mkfs, "-n", safe_label, part_path]
        elif filesystem == FormatFilesystem.FAT32:
            mkfs = shutil.which("mkfs.vfat") or shutil.which("mkfs.fat")
            if not mkfs:
                raise RuntimeError("mkfs.vfat is not installed (install dosfstools).")
            cmd = [mkfs, "-F", "32", "-n", safe_label, part_path]
        elif filesystem == FormatFilesystem.EXT4:
            mkfs = shutil.which("mkfs.ext4")
            if not mkfs:
                raise RuntimeError("mkfs.ext4 is not installed (install e2fsprogs).")
            cmd = [mkfs, "-F", "-L", safe_label, part_path]
        else:
            raise RuntimeError(f"Unsupported filesystem on Linux: {filesystem.value}")

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "mkfs failed")

        subprocess.run(["sync"], check=False)
        _emit_json_progress(ProgressUpdate(phase="done", fraction=1.0, message="OK"))
        return 0
    except Exception as exc:
        _emit_json_progress(ProgressUpdate(phase="error", message=str(exc)))
        return 5


class LinuxDriveBackend(DriveBackend):
    """Linux implementation using lsblk + pkexec privileged helper."""

    platform_name = "linux"

    def list_usb_drives(self) -> List[UsbDrive]:
        return list_linux_usb_drives()

    def supported_filesystems(self) -> List[FormatFilesystem]:
        return [FormatFilesystem.EXFAT, FormatFilesystem.FAT32, FormatFilesystem.EXT4]

    def _build_helper_cmd(self, extra_args: List[str]) -> List[str]:
        main_script = str(Path(__file__).resolve().parent.parent / "__main__.py")
        python_bin = sys.executable or "/usr/bin/python3"
        base_cmd = [python_bin, main_script, *extra_args]
        if os.geteuid() == 0:
            return base_cmd
        pkexec = shutil.which("pkexec")
        if not pkexec:
            raise RuntimeError("pkexec is not installed.")
        return [pkexec, *base_cmd]

    def _run_helper(
        self,
        extra_args: List[str],
        progress_cb: Optional[ProgressCallback],
        cancel_event: Optional[threading.Event] = None,
    ) -> OperationResult:
        try:
            cmd = self._build_helper_cmd(extra_args)
        except Exception as exc:
            return OperationResult(success=False, message=str(exc))

        last_error = ""
        final_sha: Optional[str] = None
        done_seen = False
        cancelled = False

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )

            def _watch_cancel() -> None:
                nonlocal cancelled
                while proc.poll() is None:
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        try:
                            proc.terminate()
                        except Exception:
                            pass
                        return
                    time.sleep(0.2)

            if cancel_event is not None:
                threading.Thread(target=_watch_cancel, daemon=True).start()

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                eta_raw = data.get("eta_seconds")
                update = ProgressUpdate(
                    phase=str(data.get("phase", "")),
                    fraction=float(data.get("fraction", 0.0)),
                    bytes_done=int(data.get("bytes_done", 0)),
                    bytes_total=int(data.get("bytes_total", 0)),
                    speed_mb_s=float(data.get("speed_mb_s", 0.0)),
                    eta_seconds=int(eta_raw) if eta_raw is not None else None,
                    message=str(data.get("message", "")),
                )
                if update.phase == "error":
                    last_error = update.message
                elif update.phase == "done":
                    done_seen = True
                    if update.message and update.message != "OK":
                        final_sha = update.message
                if progress_cb is not None:
                    progress_cb(update)

            stderr_text = proc.stderr.read().strip() if proc.stderr else ""
            rc = proc.wait()

            if cancelled or (cancel_event is not None and cancel_event.is_set()):
                return OperationResult(success=False, message="CANCELLED")
            if rc == 0 and done_seen:
                return OperationResult(success=True, message="OK", sha256=final_sha)
            if rc in (126, 127):
                return OperationResult(
                    success=False,
                    message="Administrator permission was cancelled or denied.",
                    details=stderr_text,
                )
            return OperationResult(
                success=False,
                message=last_error or stderr_text or f"Helper exited with code {rc}.",
                details=stderr_text,
            )
        except Exception as exc:
            return OperationResult(success=False, message=str(exc))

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
        return self._run_helper(args, progress_cb, cancel_event=cancel_event)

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
        return self._run_helper(args, progress_cb)

    def eject_drive(self, drive: UsbDrive) -> OperationResult:
        """Safely unmount all partitions and power off a USB drive via udisksctl."""
        try:
            udisks = shutil.which("udisksctl")
            if udisks:
                # Unmount mounted partitions cleanly without needing root
                ls_proc = subprocess.run(
                    ["lsblk", "-ln", "-o", "PATH,MOUNTPOINT", drive.device_id],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=8,
                )
                for line in ls_proc.stdout.splitlines():
                    parts = line.strip().split(None, 1)
                    if len(parts) == 2 and parts[1]:
                        subprocess.run(
                            [udisks, "unmount", "-b", parts[0]],
                            capture_output=True,
                            text=True,
                            check=False,
                            timeout=15,
                        )
                po = subprocess.run(
                    [udisks, "power-off", "-b", drive.device_id],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if po.returncode == 0:
                    return OperationResult(success=True, message="OK")
                return OperationResult(
                    success=False,
                    message=po.stderr.strip() or po.stdout.strip() or "udisksctl power-off failed",
                )
            if shutil.which("eject"):
                ej = subprocess.run(
                    ["eject", drive.device_id],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=15,
                )
                if ej.returncode == 0:
                    return OperationResult(success=True, message="OK")
            return OperationResult(success=False, message="udisksctl / eject not available.")
        except Exception as exc:
            return OperationResult(success=False, message=str(exc))
