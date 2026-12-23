"""Modern Portable Windows UI for PinguinDrive (CustomTkinter with Tkinter fallback)."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import List, Optional

try:
    import customtkinter as ctk

    HAS_CTK = True
except Exception:
    ctk = None  # type: ignore[assignment]
    HAS_CTK = False

from .. import APP_NAME, AUTHOR_NAME, DONATE_URL, ISSUES_URL, REPO_URL, __version__
from ..backend import get_backend
from ..backend.base import format_bytes_human, format_eta_human
from ..distros import (
    BOOT_KEY_GUIDE,
    DISTRO_CATALOG,
    compare_sha256,
    compute_sha256,
    find_recent_isos,
    get_distro_by_id,
    inspect_iso_file,
)
from ..i18n import available_languages_detailed, get_language, get_language_flag, set_language, t
from ..models import DistroInfo, FormatFilesystem, IsoFileInfo, OperationResult, ProgressUpdate, UsbDrive
from ..settings import save_language


def _qr_asset_path() -> Path:
    base = Path(__file__).resolve().parent.parent / "assets" / "buymeacoffee_qr.png"
    if base.is_file():
        return base
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "pinguin_drive" / "assets" / "buymeacoffee_qr.png"
        if bundled.is_file():
            return bundled
    return base


class PinguinDriveWindowsApp:
    """Beginner-friendly portable Windows desktop application for PinguinDrive."""

    def __init__(self, initial_iso: Optional[Path] = None) -> None:
        if HAS_CTK:
            ctk.set_appearance_mode("System")
            ctk.set_default_color_theme("blue")
            self.root = ctk.CTk()
        else:
            self.root = tk.Tk()

        self.root.title(f"{APP_NAME} — {t('app.subtitle')}")
        self.root.geometry("940x740")
        self.root.minsize(780, 620)

        self.backend = get_backend()

        self.active_tab: str = "boot"
        self.current_step: int = 1
        self.selected_distro: Optional[DistroInfo] = None
        self.opened_distro_name: Optional[str] = None
        self.selected_iso: Optional[IsoFileInfo] = None
        self.iso_sha256: Optional[str] = None
        self.sha_expected_input: str = ""
        self.sha_expanded: bool = False
        self.recent_isos: List[IsoFileInfo] = find_recent_isos()
        self.usb_drives: List[UsbDrive] = self.backend.list_usb_drives()
        self.selected_drive_id: Optional[str] = (
            self.usb_drives[0].device_id if self.usb_drives else None
        )
        self.verify_after_flash: bool = True
        self.is_busy: bool = False
        self.last_flashed_drive: Optional[UsbDrive] = None

        self.format_drive_id: Optional[str] = self.selected_drive_id
        self.format_fs: FormatFilesystem = FormatFilesystem.EXFAT
        self.format_label: str = "USB-STICK"

        if initial_iso and initial_iso.is_file():
            self.selected_iso = inspect_iso_file(initial_iso)
            if self.selected_iso.matched_distro_id:
                self.selected_distro = get_distro_by_id(self.selected_iso.matched_distro_id)
            self.current_step = 2

        self._build_ui()
        self.root.after(3000, self._auto_poll_drives)

    def _clear_root(self) -> None:
        for child in self.root.winfo_children():
            child.destroy()

    def _build_ui(self) -> None:
        self._clear_root()
        self.root.title(f"{APP_NAME} — {t('app.subtitle')}")

        if HAS_CTK:
            self._build_ctk_ui()
        else:
            self._build_tk_fallback_ui()

    # ------------------------------------------------------------------
    # CustomTkinter Modern UI (used in Windows Portable .exe)
    # ------------------------------------------------------------------
    def _build_ctk_ui(self) -> None:
        assert ctk is not None
        header = ctk.CTkFrame(self.root, height=56, corner_radius=0)
        header.pack(fill="x", side="top")

        # Left: Language toggle button
        lang_btn = ctk.CTkButton(
            header,
            text=f"{get_language_flag()} {get_language().upper()}",
            width=72,
            fg_color="transparent",
            border_width=1,
            command=self._cycle_language,
        )
        lang_btn.pack(side="left", padx=12, pady=10)

        # Center: Mode switcher
        mode_frame = ctk.CTkFrame(header, fg_color="transparent")
        mode_frame.pack(side="left", expand=True)
        boot_btn = ctk.CTkButton(
            mode_frame,
            text=t("nav.boot_stick"),
            fg_color=("#1f6aa5", "#1f6aa5") if self.active_tab == "boot" else "transparent",
            border_width=0 if self.active_tab == "boot" else 1,
            command=lambda: self._switch_tab("boot"),
        )
        boot_btn.pack(side="left", padx=4, pady=10)

        fmt_btn = ctk.CTkButton(
            mode_frame,
            text=t("nav.format_stick"),
            fg_color=("#1f6aa5", "#1f6aa5") if self.active_tab == "format" else "transparent",
            border_width=0 if self.active_tab == "format" else 1,
            command=lambda: self._switch_tab("format"),
        )
        fmt_btn.pack(side="left", padx=4, pady=10)

        # Right: Contact + Support + About
        about_btn = ctk.CTkButton(
            header, text="ⓘ", width=36, fg_color="transparent", command=self._show_about_dialog
        )
        about_btn.pack(side="right", padx=(2, 12), pady=10)

        support_btn = ctk.CTkButton(
            header, text="☕", width=36, fg_color="transparent", command=self._show_support_dialog
        )
        support_btn.pack(side="right", padx=2, pady=10)

        issue_btn = ctk.CTkButton(
            header, text="✉", width=36, fg_color="transparent", command=self._show_contact_dialog
        )
        issue_btn.pack(side="right", padx=2, pady=10)

        if self.active_tab == "boot":
            self._build_ctk_boot_tab()
        else:
            self._build_ctk_format_tab()

    def _build_ctk_boot_tab(self) -> None:
        assert ctk is not None
        step_bar = ctk.CTkFrame(self.root, fg_color="transparent")
        step_bar.pack(fill="x", padx=20, pady=(12, 4))
        for idx, key in enumerate(("step.1", "step.2", "step.3", "step.4"), start=1):
            is_cur = idx == self.current_step
            is_done = idx < self.current_step
            fg = "#1f6aa5" if is_cur else ("#2d7d46" if is_done else ("#d8dde6", "#2b2f38"))
            txt_col = "white" if (is_cur or is_done) else ("#333333", "#cccccc")
            pill = ctk.CTkLabel(
                step_bar,
                text=f"  {t(key)}  ",
                fg_color=fg,
                text_color=txt_col,
                corner_radius=12,
                height=28,
            )
            pill.pack(side="left", padx=4)

        scroll = ctk.CTkScrollableFrame(self.root, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=16, pady=8)

        if self.current_step == 1:
            self._ctk_step1(scroll)
        elif self.current_step == 2:
            self._ctk_step2(scroll)
        elif self.current_step == 3:
            self._ctk_step3(scroll)
        else:
            self._ctk_step4(scroll)

    def _ctk_step1(self, parent: object) -> None:
        assert ctk is not None
        top_row = ctk.CTkFrame(parent, fg_color="transparent")
        top_row.pack(fill="x", padx=6, pady=(4, 12))
        title_col = ctk.CTkFrame(top_row, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_col, text=t("step1.title"), font=ctk.CTkFont(size=22, weight="bold"), anchor="w"
        ).pack(fill="x")
        ctk.CTkLabel(
            title_col,
            text=t("step1.subtitle"),
            text_color=("gray35", "gray70"),
            anchor="w",
            justify="left",
            wraplength=580,
        ).pack(fill="x", pady=(2, 0))
        ctk.CTkButton(
            top_row,
            text=t("step1.already_have_iso"),
            command=lambda: self._go_step(2),
        ).pack(side="right", padx=(12, 0), pady=6)

        if self.opened_distro_name:
            banner = ctk.CTkFrame(parent, fg_color=("#dbeafe", "#1e3a5f"), corner_radius=12)
            banner.pack(fill="x", padx=6, pady=(0, 12))
            ctk.CTkLabel(
                banner,
                text=t("step1.opened_hint", name=self.opened_distro_name),
                justify="left",
                wraplength=580,
            ).pack(side="left", padx=14, pady=12, fill="x", expand=True)
            ctk.CTkButton(
                banner, text=t("step1.next_to_iso"), command=lambda: self._go_step(2)
            ).pack(side="right", padx=14, pady=12)

        for distro in DISTRO_CATALOG:
            card = ctk.CTkFrame(parent, corner_radius=12)
            card.pack(fill="x", padx=6, pady=5)

            left = ctk.CTkFrame(card, fg_color="transparent")
            left.pack(side="left", fill="both", expand=True, padx=14, pady=12)

            top = ctk.CTkFrame(left, fg_color="transparent")
            top.pack(fill="x")
            ctk.CTkLabel(
                top,
                text=f"{distro.name} ({distro.edition})",
                font=ctk.CTkFont(size=16, weight="bold"),
            ).pack(side="left")
            ctk.CTkLabel(
                top,
                text=f"  {t(distro.badge_key)}  ",
                fg_color=("#dbeafe", "#1e3a5f"),
                text_color=("#1d4ed8", "#93c5fd"),
                corner_radius=10,
                font=ctk.CTkFont(size=12, weight="bold"),
            ).pack(side="left", padx=10)

            ctk.CTkLabel(
                left, text=t(distro.summary_key), anchor="w", justify="left", wraplength=600
            ).pack(fill="x", pady=(4, 2))

            meta = t(distro.best_for_key)
            if not distro.is_custom_iso:
                meta += (
                    f"  ·  {t('step1.min_usb', gb=distro.min_usb_gb)}"
                    f"  ·  {t('step1.iso_size', size=distro.approx_iso_gb)}"
                )
            ctk.CTkLabel(
                left,
                text=meta,
                text_color=("gray40", "gray65"),
                font=ctk.CTkFont(size=12),
                anchor="w",
                justify="left",
                wraplength=600,
            ).pack(fill="x")

            btn_txt = (
                t("step1.already_have_iso") if distro.is_custom_iso else t("step1.open_download")
            )
            ctk.CTkButton(
                card,
                text=btn_txt,
                width=190,
                command=lambda d=distro: self._on_distro_clicked(d),
            ).pack(side="right", padx=14, pady=12)

        footer = ctk.CTkFrame(parent, fg_color="transparent")
        footer.pack(fill="x", padx=6, pady=(12, 6))
        ctk.CTkButton(
            footer,
            text=t("support.subtle_link"),
            fg_color="transparent",
            text_color=("gray40", "gray65"),
            command=self._show_support_dialog,
        ).pack(side="right")

    def _ctk_step2(self, parent: object) -> None:
        assert ctk is not None
        ctk.CTkLabel(
            parent, text=t("step2.title"), font=ctk.CTkFont(size=22, weight="bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(4, 2))
        ctk.CTkLabel(
            parent,
            text=t("step2.subtitle"),
            text_color=("gray35", "gray70"),
            anchor="w",
            wraplength=820,
        ).pack(fill="x", padx=6, pady=(0, 12))

        if self.selected_distro and not self.selected_distro.is_custom_iso:
            bar = ctk.CTkFrame(parent, fg_color=("#dbeafe", "#1e3a5f"), corner_radius=12)
            bar.pack(fill="x", padx=6, pady=(0, 10))
            ctk.CTkLabel(
                bar,
                text=t(
                    "step2.selected_distro",
                    name=f"{self.selected_distro.name} ({self.selected_distro.edition})",
                ),
            ).pack(side="left", padx=14, pady=10)
            ctk.CTkButton(
                bar,
                text=t("step2.reopen_download"),
                command=lambda: webbrowser.open(self.selected_distro.download_url),  # type: ignore[union-attr]
            ).pack(side="right", padx=14, pady=10)

        act = ctk.CTkFrame(parent, fg_color="transparent")
        act.pack(fill="x", padx=6, pady=6)
        ctk.CTkButton(act, text=t("step2.choose_file"), command=self._browse_iso).pack(
            side="left", padx=(0, 8)
        )
        ctk.CTkButton(
            act,
            text=t("step2.refresh_downloads"),
            fg_color="transparent",
            border_width=1,
            command=self._refresh_recent_isos,
        ).pack(side="left")

        sel_card = ctk.CTkFrame(parent, corner_radius=12)
        sel_card.pack(fill="x", padx=6, pady=8)
        if self.selected_iso:
            ctk.CTkLabel(
                sel_card,
                text=t(
                    "step2.selected_file",
                    name=self.selected_iso.name,
                    size=self.selected_iso.size_human,
                ),
                font=ctk.CTkFont(size=15, weight="bold"),
                anchor="w",
            ).pack(fill="x", padx=14, pady=(12, 2))
            ctk.CTkLabel(
                sel_card,
                text=str(self.selected_iso.path),
                text_color=("gray40", "gray65"),
                font=ctk.CTkFont(size=12),
                anchor="w",
            ).pack(fill="x", padx=14, pady=(0, 12))
        else:
            ctk.CTkLabel(
                sel_card, text=t("step2.no_file"), text_color=("gray40", "gray65"), anchor="w"
            ).pack(fill="x", padx=14, pady=14)

        if self.selected_iso:
            sha_wrap = ctk.CTkFrame(parent, corner_radius=12)
            sha_wrap.pack(fill="x", padx=6, pady=6)
            arrow = "▾" if self.sha_expanded else "▸"
            ctk.CTkButton(
                sha_wrap,
                text=f"{arrow}  {t('step2.sha_expander_title')}",
                anchor="w",
                fg_color="transparent",
                text_color=("gray10", "gray90"),
                font=ctk.CTkFont(size=14, weight="bold"),
                command=self._toggle_sha_panel,
            ).pack(fill="x", padx=10, pady=(8, 4))

            if self.sha_expanded:
                ctk.CTkLabel(
                    sha_wrap,
                    text=t("step2.sha_explain"),
                    text_color=("gray35", "gray70"),
                    anchor="w",
                    justify="left",
                    wraplength=780,
                ).pack(fill="x", padx=14, pady=(2, 8))

                self.win_sha_expected_var = tk.StringVar(value=self.sha_expected_input)
                self.win_sha_expected_var.trace_add("write", lambda *_: self._on_win_sha_input())
                ctk.CTkEntry(
                    sha_wrap,
                    textvariable=self.win_sha_expected_var,
                    placeholder_text=t("step2.sha_expected_label"),
                ).pack(fill="x", padx=14, pady=(0, 8))

                self.sha_btn = ctk.CTkButton(
                    sha_wrap, text=t("step2.verify_sha"), command=self._start_sha256
                )
                self.sha_btn.pack(anchor="w", padx=14, pady=(0, 8))

                self.sha_status_lbl = ctk.CTkLabel(
                    sha_wrap, text="", anchor="w", justify="left", wraplength=780
                )
                self.sha_status_lbl.pack(fill="x", padx=14, pady=(0, 4))

                self.sha_lbl = ctk.CTkLabel(
                    sha_wrap,
                    text="",
                    font=ctk.CTkFont(family="Consolas", size=11),
                    text_color=("gray40", "gray65"),
                    wraplength=780,
                    anchor="w",
                )
                self.sha_lbl.pack(fill="x", padx=14, pady=(0, 12))
                self._refresh_win_sha_ui()

        ctk.CTkLabel(
            parent, text=t("step2.recent_title"), font=ctk.CTkFont(size=15, weight="bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(10, 4))

        if self.recent_isos:
            for iso in self.recent_isos:
                row = ctk.CTkFrame(parent, corner_radius=10)
                row.pack(fill="x", padx=6, pady=3)
                ctk.CTkLabel(
                    row, text=f"{iso.name}  ({iso.size_human})", anchor="w"
                ).pack(side="left", padx=12, pady=10, fill="x", expand=True)
                ctk.CTkButton(
                    row,
                    text="✓" if self.selected_iso and self.selected_iso.path == iso.path else t("step2.choose_file").replace("…", ""),
                    width=120,
                    command=lambda i=iso: self._pick_iso(i),
                ).pack(side="right", padx=12, pady=8)
        else:
            ctk.CTkLabel(
                parent,
                text=t("step2.no_recent"),
                text_color=("gray40", "gray65"),
                anchor="w",
                wraplength=800,
            ).pack(fill="x", padx=6, pady=4)

        nav = ctk.CTkFrame(parent, fg_color="transparent")
        nav.pack(fill="x", padx=6, pady=14)
        ctk.CTkButton(
            nav, text=t("step2.back"), fg_color="transparent", border_width=1, command=lambda: self._go_step(1)
        ).pack(side="left")
        ctk.CTkButton(
            nav,
            text=t("step2.next"),
            state="normal" if self.selected_iso else "disabled",
            command=lambda: self._go_step(3),
        ).pack(side="right")

    def _ctk_step3(self, parent: object) -> None:
        assert ctk is not None
        ctk.CTkLabel(
            parent, text=t("step3.title"), font=ctk.CTkFont(size=22, weight="bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(4, 2))
        ctk.CTkLabel(
            parent,
            text=t("step3.subtitle"),
            text_color=("gray35", "gray70"),
            anchor="w",
            wraplength=820,
        ).pack(fill="x", padx=6, pady=(0, 10))

        ctk.CTkButton(
            parent,
            text=t("step3.refresh_drives"),
            state="disabled" if self.is_busy else "normal",
            command=self._refresh_drives,
        ).pack(anchor="w", padx=6, pady=(0, 8))

        selected_drive = self._get_drive(self.selected_drive_id)
        if self.usb_drives:
            self._drive_var = tk.StringVar(value=self.selected_drive_id or "")
            for drv in self.usb_drives:
                row = ctk.CTkFrame(parent, corner_radius=10)
                row.pack(fill="x", padx=6, pady=3)
                rb = ctk.CTkRadioButton(
                    row,
                    text=f"{drv.summary_title}  ·  {drv.display_path}",
                    variable=self._drive_var,
                    value=drv.device_id,
                    state="disabled" if self.is_busy else "normal",
                    command=lambda d=drv.device_id: self._select_flash_drive(d),
                )
                rb.pack(side="left", padx=12, pady=10)
        else:
            warn = ctk.CTkFrame(parent, fg_color=("#fef3c7", "#451a03"), corner_radius=10)
            warn.pack(fill="x", padx=6, pady=6)
            ctk.CTkLabel(warn, text=t("step3.no_drives"), wraplength=780, justify="left").pack(
                padx=12, pady=10
            )

        too_small = (
            selected_drive is not None
            and self.selected_iso is not None
            and selected_drive.size_bytes < self.selected_iso.size_bytes
        )
        if too_small and selected_drive and self.selected_iso:
            sw = ctk.CTkFrame(parent, fg_color=("#fee2e2", "#450a0a"), corner_radius=10)
            sw.pack(fill="x", padx=6, pady=6)
            ctk.CTkLabel(
                sw,
                text=t(
                    "step3.too_small",
                    drive_size=selected_drive.size_human,
                    iso_size=self.selected_iso.size_human,
                ),
                wraplength=780,
            ).pack(padx=12, pady=10)

        self._verify_var = tk.BooleanVar(value=self.verify_after_flash)
        ctk.CTkSwitch(
            parent,
            text=t("step3.verify_after"),
            variable=self._verify_var,
            state="disabled" if self.is_busy else "normal",
            command=lambda: setattr(self, "verify_after_flash", bool(self._verify_var.get())),
        ).pack(anchor="w", padx=8, pady=8)

        wbox = ctk.CTkFrame(parent, fg_color=("#fef3c7", "#451a03"), corner_radius=10)
        wbox.pack(fill="x", padx=6, pady=6)
        ctk.CTkLabel(
            wbox, text=t("step3.warning_box"), wraplength=780, justify="left", anchor="w"
        ).pack(fill="x", padx=12, pady=10)

        self.win_flash_bar = ctk.CTkProgressBar(parent)
        self.win_flash_bar.set(0)
        self.win_flash_status = ctk.CTkLabel(parent, text="", anchor="w")
        if self.is_busy:
            self.win_flash_bar.pack(fill="x", padx=6, pady=(10, 4))
            self.win_flash_status.pack(fill="x", padx=6, pady=(0, 8))

        nav = ctk.CTkFrame(parent, fg_color="transparent")
        nav.pack(fill="x", padx=6, pady=12)
        ctk.CTkButton(
            nav,
            text=t("step2.back"),
            fg_color="transparent",
            border_width=1,
            state="disabled" if self.is_busy else "normal",
            command=lambda: self._go_step(2),
        ).pack(side="left")

        can_flash = (
            not self.is_busy
            and selected_drive is not None
            and self.selected_iso is not None
            and not too_small
        )
        ctk.CTkButton(
            nav,
            text=t("step3.start_flash"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            state="normal" if can_flash else "disabled",
            command=self._request_flash,
        ).pack(side="right")

    def _ctk_step4(self, parent: object) -> None:
        assert ctk is not None
        ctk.CTkLabel(
            parent,
            text=f"✅  {t('step4.title')}",
            font=ctk.CTkFont(size=22, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=6, pady=(4, 2))
        ctk.CTkLabel(
            parent, text=t("step4.subtitle"), text_color=("gray35", "gray70"), anchor="w"
        ).pack(fill="x", padx=6, pady=(0, 10))

        ok_box = ctk.CTkFrame(parent, fg_color=("#dcfce7", "#14532d"), corner_radius=12)
        ok_box.pack(fill="x", padx=6, pady=6)
        ctk.CTkLabel(ok_box, text=t("step4.reassure"), wraplength=780, justify="left").pack(
            padx=14, pady=12
        )

        guide = ctk.CTkFrame(parent, corner_radius=12)
        guide.pack(fill="x", padx=6, pady=8)
        ctk.CTkLabel(
            guide, text=t("step4.steps_title"), font=ctk.CTkFont(size=15, weight="bold"), anchor="w"
        ).pack(fill="x", padx=14, pady=(12, 6))
        for k in ("step4.step_a", "step4.step_b", "step4.step_c", "step4.step_d"):
            ctk.CTkLabel(guide, text=t(k), anchor="w", justify="left", wraplength=780).pack(
                fill="x", padx=14, pady=2
            )
        ctk.CTkLabel(guide, text="").pack(pady=2)

        keys = ctk.CTkFrame(parent, corner_radius=12)
        keys.pack(fill="x", padx=6, pady=8)
        ctk.CTkLabel(
            keys,
            text=t("step4.boot_keys_title"),
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(12, 6))
        for entry in BOOT_KEY_GUIDE:
            ctk.CTkLabel(
                keys,
                text=f"{entry.vendor:<18}  Boot: {entry.boot_menu_key:<22}  BIOS: {entry.bios_key}",
                font=ctk.CTkFont(family="Consolas", size=12),
                anchor="w",
            ).pack(fill="x", padx=14, pady=2)
        ctk.CTkLabel(keys, text="").pack(pady=2)

        actions = ctk.CTkFrame(parent, fg_color="transparent")
        actions.pack(fill="x", padx=6, pady=12)
        ctk.CTkButton(actions, text=t("step4.create_another"), command=lambda: self._go_step(1)).pack(
            side="left", padx=(0, 8)
        )
        ctk.CTkButton(
            actions,
            text=t("step4.go_format"),
            fg_color="transparent",
            border_width=1,
            command=lambda: self._switch_tab("format"),
        ).pack(side="left")
        ctk.CTkButton(
            actions,
            text=t("support.subtle_link"),
            fg_color="transparent",
            text_color=("gray40", "gray65"),
            command=self._show_support_dialog,
        ).pack(side="right")

    def _build_ctk_format_tab(self) -> None:
        assert ctk is not None
        scroll = ctk.CTkScrollableFrame(self.root, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=16, pady=12)

        ctk.CTkLabel(
            scroll, text=t("format.title"), font=ctk.CTkFont(size=22, weight="bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(4, 2))
        ctk.CTkLabel(
            scroll,
            text=t("format.subtitle"),
            text_color=("gray35", "gray70"),
            anchor="w",
            wraplength=820,
        ).pack(fill="x", padx=6, pady=(0, 10))

        ctk.CTkButton(
            scroll,
            text=t("step3.refresh_drives"),
            state="disabled" if self.is_busy else "normal",
            command=self._refresh_drives,
        ).pack(anchor="w", padx=6, pady=(0, 8))

        fmt_drive = self._get_drive(self.format_drive_id)
        if self.usb_drives:
            self._fmt_drive_var = tk.StringVar(value=self.format_drive_id or "")
            for drv in self.usb_drives:
                row = ctk.CTkFrame(scroll, corner_radius=10)
                row.pack(fill="x", padx=6, pady=3)
                ctk.CTkRadioButton(
                    row,
                    text=f"{drv.summary_title}  ·  {drv.display_path}",
                    variable=self._fmt_drive_var,
                    value=drv.device_id,
                    state="disabled" if self.is_busy else "normal",
                    command=lambda d=drv.device_id: setattr(self, "format_drive_id", d),
                ).pack(side="left", padx=12, pady=10)
        else:
            warn = ctk.CTkFrame(scroll, fg_color=("#fef3c7", "#451a03"), corner_radius=10)
            warn.pack(fill="x", padx=6, pady=6)
            ctk.CTkLabel(warn, text=t("step3.no_drives"), wraplength=780).pack(padx=12, pady=10)

        ctk.CTkLabel(
            scroll, text=t("format.fs_label"), font=ctk.CTkFont(size=15, weight="bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(12, 4))

        fs_map = {
            FormatFilesystem.EXFAT: "format.fs_exfat",
            FormatFilesystem.FAT32: "format.fs_fat32",
            FormatFilesystem.EXT4: "format.fs_ext4",
            FormatFilesystem.NTFS: "format.fs_ntfs",
        }
        self._fs_var = tk.StringVar(value=self.format_fs.value)
        for fs in self.backend.supported_filesystems():
            ctk.CTkRadioButton(
                scroll,
                text=t(fs_map[fs]),
                variable=self._fs_var,
                value=fs.value,
                state="disabled" if self.is_busy else "normal",
                command=lambda f=fs: setattr(self, "format_fs", f),
            ).pack(anchor="w", padx=12, pady=4)

        ctk.CTkLabel(
            scroll, text=t("format.name_label"), font=ctk.CTkFont(size=14, weight="bold"), anchor="w"
        ).pack(fill="x", padx=6, pady=(12, 4))
        self.label_var = tk.StringVar(value=self.format_label)
        ctk.CTkEntry(
            scroll,
            textvariable=self.label_var,
            width=280,
            state="disabled" if self.is_busy else "normal",
        ).pack(anchor="w", padx=6, pady=(0, 10))

        wbox = ctk.CTkFrame(scroll, fg_color=("#fef3c7", "#451a03"), corner_radius=10)
        wbox.pack(fill="x", padx=6, pady=6)
        ctk.CTkLabel(wbox, text=t("format.warning"), wraplength=780, anchor="w").pack(
            fill="x", padx=12, pady=10
        )

        self.win_fmt_bar = ctk.CTkProgressBar(scroll)
        self.win_fmt_bar.set(0)
        if self.is_busy:
            self.win_fmt_bar.pack(fill="x", padx=6, pady=8)

        ctk.CTkButton(
            scroll,
            text=t("format.start_button"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            state="normal" if (not self.is_busy and fmt_drive is not None) else "disabled",
            command=self._request_format,
        ).pack(anchor="e", padx=6, pady=12)

    # ------------------------------------------------------------------
    # Minimal Standard Tkinter Fallback (if customtkinter isn't installed)
    # ------------------------------------------------------------------
    def _build_tk_fallback_ui(self) -> None:
        frame = tk.Frame(self.root, padx=20, pady=20)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=f"{APP_NAME} ({__version__})", font=("Segoe UI", 16, "bold")).pack(
            anchor="w"
        )
        tk.Label(
            frame,
            text="Install customtkinter (`pip install customtkinter`) for the full modern Windows UI.",
            pady=10,
        ).pack(anchor="w")

    # ------------------------------------------------------------------
    # Shared Actions
    # ------------------------------------------------------------------
    def _cycle_language(self) -> None:
        langs = [code for code, _, _ in available_languages_detailed()]
        if not langs:
            return
        cur = get_language()
        idx = (langs.index(cur) + 1) % len(langs) if cur in langs else 0
        set_language(langs[idx])
        save_language(langs[idx])
        self._build_ui()

    def _switch_tab(self, tab: str) -> None:
        self.active_tab = tab
        self.usb_drives = self.backend.list_usb_drives()
        self._build_ui()

    def _go_step(self, step: int) -> None:
        self.current_step = step
        if step == 2:
            self.recent_isos = find_recent_isos()
        elif step == 3:
            self._refresh_drives(rebuild=False)
        self._build_ui()

    def _on_distro_clicked(self, distro: DistroInfo) -> None:
        self.selected_distro = distro
        if distro.is_custom_iso:
            self._go_step(2)
            return
        webbrowser.open(distro.download_url)
        self.opened_distro_name = f"{distro.name} ({distro.edition})"
        self._build_ui()

    def _browse_iso(self) -> None:
        chosen = filedialog.askopenfilename(
            title=t("step2.choose_file"),
            filetypes=[("Linux Images", "*.iso *.img"), ("All Files", "*.*")],
        )
        if chosen:
            self.selected_iso = inspect_iso_file(Path(chosen))
            self.iso_sha256 = None
            self.recent_isos = find_recent_isos()
            self._build_ui()

    def _pick_iso(self, iso: IsoFileInfo) -> None:
        self.selected_iso = iso
        self.iso_sha256 = None
        self._build_ui()

    def _refresh_recent_isos(self) -> None:
        self.recent_isos = find_recent_isos()
        self._build_ui()

    def _toggle_sha_panel(self) -> None:
        self.sha_expanded = not self.sha_expanded
        self._build_ui()

    def _on_win_sha_input(self) -> None:
        if hasattr(self, "win_sha_expected_var"):
            self.sha_expected_input = self.win_sha_expected_var.get()
            self._refresh_win_sha_ui()

    def _refresh_win_sha_ui(self) -> None:
        if not hasattr(self, "sha_status_lbl") or not hasattr(self, "sha_lbl"):
            return
        if not self.iso_sha256:
            self.sha_status_lbl.configure(text="")
            self.sha_lbl.configure(text="")
            return
        self.sha_lbl.configure(text=t("step2.sha_result", digest=self.iso_sha256))
        match = compare_sha256(self.iso_sha256, self.sha_expected_input)
        if match is True:
            self.sha_status_lbl.configure(text=t("step2.sha_match"), text_color=("#15803d", "#4ade80"))
        elif match is False:
            self.sha_status_lbl.configure(text=t("step2.sha_mismatch"), text_color=("#dc2626", "#f87171"))
        else:
            self.sha_status_lbl.configure(
                text=t("step2.sha_no_expected"), text_color=("gray30", "gray75")
            )

    def _start_sha256(self) -> None:
        if not self.selected_iso:
            return
        target = self.selected_iso.path
        if hasattr(self, "sha_status_lbl"):
            self.sha_status_lbl.configure(text=t("step2.sha_computing"))

        def worker() -> None:
            digest = compute_sha256(target)
            self.iso_sha256 = digest
            self.root.after(0, self._refresh_win_sha_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_drives(self, rebuild: bool = True) -> None:
        self.usb_drives = self.backend.list_usb_drives()
        valid = {d.device_id for d in self.usb_drives}
        if self.selected_drive_id not in valid:
            self.selected_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
        if self.format_drive_id not in valid:
            self.format_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
        if rebuild:
            self._build_ui()

    def _select_flash_drive(self, device_id: str) -> None:
        self.selected_drive_id = device_id
        self._build_ui()

    def _get_drive(self, device_id: Optional[str]) -> Optional[UsbDrive]:
        for d in self.usb_drives:
            if d.device_id == device_id:
                return d
        return None

    def _request_flash(self) -> None:
        drive = self._get_drive(self.selected_drive_id)
        if not drive or not self.selected_iso:
            return
        ok = messagebox.askyesno(
            t("step3.confirm_title"),
            t(
                "step3.confirm_body",
                drive_name=drive.summary_title,
                drive_path=drive.display_path,
                iso_name=self.selected_iso.name,
            ),
        )
        if not ok:
            return

        self.is_busy = True
        self._build_ui()
        iso_path = self.selected_iso.path
        verify = self.verify_after_flash

        def on_progress(update: ProgressUpdate) -> None:
            self.root.after(0, lambda u=update: self._apply_win_flash_progress(u))

        def worker() -> None:
            result = self.backend.flash_iso(iso_path, drive, verify=verify, progress_cb=on_progress)
            self.root.after(0, lambda r=result: self._on_win_flash_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_win_flash_progress(self, update: ProgressUpdate) -> None:
        if hasattr(self, "win_flash_bar"):
            self.win_flash_bar.set(max(0.0, min(1.0, update.fraction)))
        if hasattr(self, "win_flash_status"):
            pct = int(round(update.fraction * 100))
            done_str = format_bytes_human(update.bytes_done)
            total_str = format_bytes_human(update.bytes_total)
            eta_str = format_eta_human(update.eta_seconds, lang=get_language())
            if update.phase == "prepare":
                txt = t("step3.progress_prepare")
            elif update.phase == "writing":
                txt = t(
                    "step3.progress_writing",
                    done=done_str,
                    total=total_str,
                    percent=pct,
                    speed=update.speed_mb_s,
                    eta=eta_str,
                )
            elif update.phase == "syncing":
                txt = t("step3.progress_syncing")
            elif update.phase == "verifying":
                txt = t("step3.progress_verifying", done=done_str, total=total_str, percent=pct)
            else:
                txt = update.message
            self.win_flash_status.configure(text=txt)

    def _auto_poll_drives(self) -> None:
        if not self.is_busy and (
            (self.active_tab == "boot" and self.current_step == 3) or self.active_tab == "format"
        ):
            latest = self.backend.list_usb_drives()
            old_sig = [(d.device_id, d.size_bytes, d.is_read_only) for d in self.usb_drives]
            new_sig = [(d.device_id, d.size_bytes, d.is_read_only) for d in latest]
            if old_sig != new_sig:
                self.usb_drives = latest
                valid = {d.device_id for d in self.usb_drives}
                if self.selected_drive_id not in valid:
                    self.selected_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
                if self.format_drive_id not in valid:
                    self.format_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
                self._build_ui()

    def _on_win_flash_done(self, result: OperationResult) -> None:
        self.is_busy = False
        if result.success:
            self.current_step = 4
            self._build_ui()
        else:
            self._build_ui()
            messagebox.showerror(t("step3.error_title"), result.message)

    def _request_format(self) -> None:
        drive = self._get_drive(self.format_drive_id)
        if not drive:
            return
        self.format_label = (self.label_var.get() or "USB-STICK").strip() or "USB-STICK"
        ok = messagebox.askyesno(
            t("format.confirm_title"),
            t(
                "format.confirm_body",
                drive_name=drive.summary_title,
                drive_path=drive.display_path,
                fs=self.format_fs.value.upper(),
                label=self.format_label,
            ),
        )
        if not ok:
            return
        self.is_busy = True
        self._build_ui()
        fs = self.format_fs
        label = self.format_label

        def on_progress(update: ProgressUpdate) -> None:
            self.root.after(
                0, lambda u=update: self.win_fmt_bar.set(max(0.0, min(1.0, u.fraction)))
            )

        def worker() -> None:
            result = self.backend.format_drive(drive, fs, label, progress_cb=on_progress)
            self.root.after(0, lambda r=result: self._on_win_format_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _on_win_format_done(self, result: OperationResult) -> None:
        self.is_busy = False
        self._refresh_drives(rebuild=True)
        if result.success:
            messagebox.showinfo(t("format.success_title"), t("format.success_body"))
        else:
            messagebox.showerror(t("format.error_title"), result.message)

    def _show_support_dialog(self) -> None:
        if not HAS_CTK:
            webbrowser.open(DONATE_URL)
            return
        assert ctk is not None
        win = ctk.CTkToplevel(self.root)
        win.title(t("support.title"))
        win.geometry("360x400")
        win.transient(self.root)

        ctk.CTkLabel(
            win, text=t("support.body"), wraplength=310, justify="center"
        ).pack(padx=20, pady=(18, 12))

        qr_path = _qr_asset_path()
        if qr_path.is_file():
            try:
                from PIL import Image

                qr_wrap = ctk.CTkFrame(win, fg_color="#ffffff", corner_radius=14)
                qr_wrap.pack(pady=6)
                img = ctk.CTkImage(Image.open(qr_path), size=(170, 170))
                ctk.CTkLabel(qr_wrap, image=img, text="").pack(padx=10, pady=10)
            except Exception:
                pass

        ctk.CTkButton(
            win, text=t("support.open_link"), command=lambda: webbrowser.open(DONATE_URL)
        ).pack(pady=(14, 8))

    def _show_contact_dialog(self) -> None:
        if messagebox.askyesno(
            t("contact.title"), f"{t('contact.body')}\n\n{ISSUES_URL}\n\n{t('contact.open_issues')}?"
        ):
            webbrowser.open(ISSUES_URL)

    def _show_about_dialog(self) -> None:
        messagebox.showinfo(
            t("menu.about"),
            f"{APP_NAME} {__version__}\n"
            f"{t('about.tagline')}\n\n"
            f"Author: {AUTHOR_NAME}\n"
            f"GitHub: {REPO_URL}\n"
            f"Donate: {DONATE_URL}",
        )

    def run(self) -> int:
        self.root.mainloop()
        return 0


def run_windows_app(initial_iso: Optional[Path] = None) -> int:
    """Launch the portable Windows UI."""
    app = PinguinDriveWindowsApp(initial_iso=initial_iso)
    return app.run()
