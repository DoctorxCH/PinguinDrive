"""Native GTK4 + Libadwaita desktop UI for PinguinDrive on Linux."""

from __future__ import annotations

import threading
import webbrowser
from pathlib import Path
from typing import List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import APP_ID, APP_NAME, AUTHOR_NAME, DONATE_URL, ISSUES_URL, REPO_URL, __version__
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
from .dialogs import BugReportDialog, SupportDialog
from .suite_dialog import PinguinAppsDialog, add_suite_about_links

CSS = """
.distro-card {
    border-radius: 14px;
    padding: 14px 16px;
    background: alpha(@card_bg_color, 0.92);
    border: 1px solid alpha(@borders, 0.7);
}
.distro-badge {
    font-size: 0.82em;
    font-weight: 700;
    padding: 2px 9px;
    border-radius: 999px;
    background: alpha(@accent_bg_color, 0.16);
    color: @accent_color;
}
.step-pill {
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 0.86em;
    font-weight: 600;
    background: alpha(@card_bg_color, 0.7);
    opacity: 0.65;
}
.step-pill-active {
    background: @accent_bg_color;
    color: @accent_fg_color;
    opacity: 1.0;
}
.step-pill-done {
    background: alpha(@success_bg_color, 0.2);
    color: @success_color;
    opacity: 0.95;
}
.warning-card {
    border-radius: 12px;
    padding: 12px 14px;
    background: alpha(@warning_bg_color, 0.18);
    border: 1px solid alpha(@warning_bg_color, 0.55);
}
.success-card {
    border-radius: 12px;
    padding: 12px 14px;
    background: alpha(@success_bg_color, 0.16);
    border: 1px solid alpha(@success_bg_color, 0.5);
}
.info-card {
    border-radius: 12px;
    padding: 12px 14px;
    background: alpha(@accent_bg_color, 0.12);
    border: 1px solid alpha(@accent_bg_color, 0.4);
}
.qr-container {
    background: #ffffff;
    border-radius: 14px;
    padding: 10px;
}
.lang-pill {
    font-weight: 600;
    padding-left: 8px;
    padding-right: 8px;
}
.subtle-donate {
    opacity: 0.72;
    font-size: 0.88em;
}
.subtle-donate:hover {
    opacity: 1.0;
}
.mono-box {
    font-family: monospace;
    font-size: 0.85em;
}
"""


def _qr_asset_path() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "buymeacoffee_qr.png"


class PinguinDriveWindow(Adw.ApplicationWindow):
    """Main GTK4 + Libadwaita window for PinguinDrive."""

    def __init__(self, app: Adw.Application, initial_iso: Optional[Path] = None) -> None:
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(940, 740)
        self.set_size_request(760, 600)
        self.set_icon_name(APP_ID)

        self.backend = get_backend()

        # Shared wizard & format state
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
        self.cancel_event: Optional[threading.Event] = None
        self.last_flashed_drive: Optional[UsbDrive] = None

        # Format tab state
        self.format_drive_id: Optional[str] = self.selected_drive_id
        self.format_fs: FormatFilesystem = FormatFilesystem.EXFAT
        self.format_label: str = "USB-STICK"

        if initial_iso and initial_iso.is_file():
            self.selected_iso = inspect_iso_file(initial_iso)
            if self.selected_iso.matched_distro_id:
                self.selected_distro = get_distro_by_id(self.selected_iso.matched_distro_id)
            self.current_step = 2

        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)
        self._setup_actions()
        self._build_ui()
        GLib.timeout_add_seconds(3, self._auto_poll_drives)

    def _setup_actions(self) -> None:
        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", lambda *_: self._show_about_dialog())
        self.add_action(about_action)

        support_action = Gio.SimpleAction.new("support", None)
        support_action.connect("activate", lambda *_: self._show_support_dialog())
        self.add_action(support_action)

        suite_action = Gio.SimpleAction.new("suite", None)
        suite_action.connect("activate", lambda *_: self._show_suite_dialog())
        self.add_action(suite_action)

        contact_action = Gio.SimpleAction.new("contact", None)
        contact_action.connect("activate", lambda *_: self._show_contact_dialog())
        self.add_action(contact_action)

    def _show_toast(self, message: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast(title=message))

    def _build_ui(self) -> None:
        toolbar_view = Adw.ToolbarView()

        # HeaderBar (exact DoctorxCH Pinguin suite layout)
        header = Adw.HeaderBar()

        self.view_stack = Adw.ViewStack()
        self.view_switcher = Adw.ViewSwitcher()
        self.view_switcher.set_stack(self.view_stack)
        self.view_switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(self.view_switcher)

        # Right cluster: [🇩🇪 DE] [All Pinguin Apps] [Bug/Contact] [Menu]
        menu = Gio.Menu()
        menu.append(t("suite.menu"), "win.suite")
        menu.append(t("contact.title"), "win.contact")
        support_sec = Gio.Menu()
        support_sec.append(t("menu.support"), "win.support")
        support_sec.append(t("menu.about"), "win.about")
        menu.append_section(None, support_sec)
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        menu_btn.set_tooltip_text(t("header.menu_tooltip"))
        header.pack_end(menu_btn)

        contact_btn = Gtk.Button(icon_name="mail-send-symbolic")
        contact_btn.add_css_class("flat")
        contact_btn.set_tooltip_text(t("header.contact_tooltip"))
        contact_btn.connect("clicked", lambda *_: self._show_contact_dialog())
        header.pack_end(contact_btn)

        suite_btn = Gtk.Button(icon_name="view-app-grid-symbolic")
        suite_btn.add_css_class("flat")
        suite_btn.set_tooltip_text(t("suite.menu"))
        suite_btn.connect("clicked", lambda *_: self._show_suite_dialog())
        header.pack_end(suite_btn)

        current_code = get_language()
        lang_btn = Gtk.MenuButton()
        lang_btn.add_css_class("flat")
        lang_btn.add_css_class("lang-pill")
        lang_btn.set_label(f"{get_language_flag(current_code)} {current_code.upper()}")
        lang_btn.set_tooltip_text(t("header.language_tooltip"))
        lang_popover = Gtk.Popover()
        lang_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lang_box.set_margin_top(6)
        lang_box.set_margin_bottom(6)
        lang_box.set_margin_start(6)
        lang_box.set_margin_end(6)
        for code, flag, native_name in available_languages_detailed():
            btn = Gtk.Button()
            btn.add_css_class("flat")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            inner.append(Gtk.Label(label=flag))
            inner.append(Gtk.Label(label=native_name, xalign=0, hexpand=True))
            if code == current_code:
                inner.append(Gtk.Image.new_from_icon_name("object-select-symbolic"))
            btn.set_child(inner)
            btn.connect("clicked", self._on_select_language, code, lang_popover)
            lang_box.append(btn)
        lang_popover.set_child(lang_box)
        lang_btn.set_popover(lang_popover)
        header.pack_end(lang_btn)

        toolbar_view.add_top_bar(header)

        # Tab 1: Boot-Stick Wizard
        boot_page = self._build_boot_wizard_page()
        page_boot = self.view_stack.add_titled_with_icon(
            boot_page, "boot", t("nav.boot_stick"), "drive-removable-media-symbolic"
        )
        page_boot.set_title(t("nav.boot_stick"))

        # Tab 2: Format / Restore USB Stick
        format_page = self._build_format_page()
        page_format = self.view_stack.add_titled_with_icon(
            format_page, "format", t("nav.format_stick"), "edit-clear-all-symbolic"
        )
        page_format.set_title(t("nav.format_stick"))

        self.view_stack.set_visible_child_name(self.active_tab)
        self.view_stack.connect("notify::visible-child-name", self._on_tab_changed)

        toolbar_view.set_content(self.view_stack)
        self._toast_overlay.set_child(toolbar_view)

    def _on_tab_changed(self, stack: Adw.ViewStack, _param: object) -> None:
        name = stack.get_visible_child_name()
        if name:
            self.active_tab = name

    def _on_select_language(self, _btn: Gtk.Button, code: str, popover: Gtk.Popover) -> None:
        popover.popdown()
        if code != get_language():
            set_language(code)
            save_language(code)
            self._build_ui()

    # ------------------------------------------------------------------
    # Tab 1: 4-Step Boot-Stick Wizard
    # ------------------------------------------------------------------
    def _build_boot_wizard_page(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Step indicator bar
        step_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        step_bar.set_halign(Gtk.Align.CENTER)
        step_bar.set_margin_top(14)
        step_bar.set_margin_bottom(10)
        for idx, key in enumerate(("step.1", "step.2", "step.3", "step.4"), start=1):
            pill = Gtk.Label(label=t(key))
            pill.add_css_class("step-pill")
            if idx == self.current_step:
                pill.add_css_class("step-pill-active")
            elif idx < self.current_step:
                pill.add_css_class("step-pill-done")
            step_bar.append(pill)
        outer.append(step_bar)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(860)
        clamp.set_tightening_threshold(620)

        if self.current_step == 1:
            clamp.set_child(self._build_step1_distro())
        elif self.current_step == 2:
            clamp.set_child(self._build_step2_iso())
        elif self.current_step == 3:
            clamp.set_child(self._build_step3_flash())
        else:
            clamp.set_child(self._build_step4_done())

        scrolled.set_child(clamp)
        outer.append(scrolled)
        return outer

    def _build_step1_distro(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(8)
        box.set_margin_bottom(24)
        box.set_margin_start(18)
        box.set_margin_end(18)

        top_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        title = Gtk.Label(label=t("step1.title"))
        title.add_css_class("title-2")
        title.set_xalign(0)
        title.set_wrap(True)
        title_col.append(title)

        subtitle = Gtk.Label(label=t("step1.subtitle"))
        subtitle.add_css_class("dim-label")
        subtitle.set_xalign(0)
        subtitle.set_wrap(True)
        title_col.append(subtitle)
        top_header.append(title_col)

        already_top_btn = Gtk.Button(label=t("step1.already_have_iso"))
        already_top_btn.add_css_class("suggested-action")
        already_top_btn.add_css_class("pill")
        already_top_btn.set_valign(Gtk.Align.CENTER)
        already_top_btn.connect("clicked", lambda *_: self._go_step(2))
        top_header.append(already_top_btn)
        box.append(top_header)

        if self.opened_distro_name:
            hint_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            hint_box.add_css_class("info-card")
            hint_lbl = Gtk.Label(label=t("step1.opened_hint", name=self.opened_distro_name))
            hint_lbl.set_wrap(True)
            hint_lbl.set_xalign(0)
            hint_lbl.set_hexpand(True)
            hint_box.append(hint_lbl)
            go_next = Gtk.Button(label=t("step1.next_to_iso"))
            go_next.add_css_class("suggested-action")
            go_next.set_valign(Gtk.Align.CENTER)
            go_next.connect("clicked", lambda *_: self._go_step(2))
            hint_box.append(go_next)
            box.append(hint_box)

        # Distro cards
        for distro in DISTRO_CATALOG:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            card.add_css_class("distro-card")

            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            left.set_hexpand(True)

            top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            name_lbl = Gtk.Label(label=f"{distro.name} ({distro.edition})")
            name_lbl.add_css_class("title-4")
            name_lbl.set_xalign(0)
            top_row.append(name_lbl)

            badge = Gtk.Label(label=t(distro.badge_key))
            badge.add_css_class("distro-badge")
            top_row.append(badge)
            left.append(top_row)

            summary = Gtk.Label(label=t(distro.summary_key))
            summary.set_xalign(0)
            summary.set_wrap(True)
            left.append(summary)

            meta_text = t(distro.best_for_key)
            if not distro.is_custom_iso:
                meta_text += (
                    f"  ·  {t('step1.min_usb', gb=distro.min_usb_gb)}"
                    f"  ·  {t('step1.iso_size', size=distro.approx_iso_gb)}"
                )
            meta = Gtk.Label(label=meta_text)
            meta.add_css_class("dim-label")
            meta.add_css_class("caption")
            meta.set_xalign(0)
            meta.set_wrap(True)
            left.append(meta)

            card.append(left)

            btn_label = (
                t("step1.already_have_iso") if distro.is_custom_iso else t("step1.open_download")
            )
            action_btn = Gtk.Button(label=btn_label)
            action_btn.set_valign(Gtk.Align.CENTER)
            action_btn.connect("clicked", self._on_distro_clicked, distro)
            card.append(action_btn)

            box.append(card)

        # Subtle discreet Buy Me a Coffee row at bottom
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.set_margin_top(6)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)

        donate_btn = Gtk.Button(label=t("support.subtle_link"))
        donate_btn.add_css_class("flat")
        donate_btn.add_css_class("subtle-donate")
        donate_btn.connect("clicked", lambda *_: self._show_support_dialog())
        footer.append(donate_btn)

        box.append(footer)
        return box

    def _on_distro_clicked(self, _btn: Gtk.Button, distro: DistroInfo) -> None:
        self.selected_distro = distro
        if distro.is_custom_iso:
            self._go_step(2)
            return
        webbrowser.open(distro.download_url)
        self.opened_distro_name = f"{distro.name} ({distro.edition})"
        self._build_ui()

    def _build_step2_iso(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(8)
        box.set_margin_bottom(24)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(label=t("step2.title"))
        title.add_css_class("title-2")
        title.set_xalign(0)
        box.append(title)

        subtitle = Gtk.Label(label=t("step2.subtitle"))
        subtitle.add_css_class("dim-label")
        subtitle.set_xalign(0)
        subtitle.set_wrap(True)
        box.append(subtitle)

        if self.selected_distro and not self.selected_distro.is_custom_iso:
            distro_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            distro_bar.add_css_class("info-card")
            lbl = Gtk.Label(
                label=t(
                    "step2.selected_distro",
                    name=f"{self.selected_distro.name} ({self.selected_distro.edition})",
                )
            )
            lbl.set_hexpand(True)
            lbl.set_xalign(0)
            distro_bar.append(lbl)
            reopen_btn = Gtk.Button(label=t("step2.reopen_download"))
            reopen_btn.connect(
                "clicked", lambda *_: webbrowser.open(self.selected_distro.download_url)  # type: ignore[union-attr]
            )
            distro_bar.append(reopen_btn)
            box.append(distro_bar)

        # File action bar
        action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        choose_btn = Gtk.Button(label=t("step2.choose_file"))
        choose_btn.add_css_class("suggested-action")
        choose_btn.connect("clicked", self._on_browse_iso)
        action_bar.append(choose_btn)

        refresh_btn = Gtk.Button(label=t("step2.refresh_downloads"))
        refresh_btn.connect("clicked", self._on_refresh_recent_isos)
        action_bar.append(refresh_btn)
        box.append(action_bar)

        # Selected ISO summary card
        sel_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sel_card.add_css_class("distro-card")
        if self.selected_iso:
            sel_lbl = Gtk.Label(
                label=t(
                    "step2.selected_file",
                    name=self.selected_iso.name,
                    size=self.selected_iso.size_human,
                )
            )
            sel_lbl.add_css_class("title-4")
            sel_lbl.set_xalign(0)
            sel_lbl.set_wrap(True)
            sel_card.append(sel_lbl)

            path_lbl = Gtk.Label(label=str(self.selected_iso.path))
            path_lbl.add_css_class("dim-label")
            path_lbl.add_css_class("caption")
            path_lbl.set_xalign(0)
            path_lbl.set_wrap(True)
            sel_card.append(path_lbl)
        else:
            empty_lbl = Gtk.Label(label=t("step2.no_file"))
            empty_lbl.add_css_class("dim-label")
            empty_lbl.set_xalign(0)
            sel_card.append(empty_lbl)
        box.append(sel_card)

        # Collapsible optional SHA256 authenticity check (beginner-friendly)
        if self.selected_iso:
            sha_list = Gtk.ListBox()
            sha_list.add_css_class("boxed-list")
            sha_list.set_selection_mode(Gtk.SelectionMode.NONE)

            sha_exp = Adw.ExpanderRow()
            sha_exp.set_use_markup(False)
            sha_exp.set_title(t("step2.sha_expander_title"))
            sha_exp.set_subtitle(t("step2.sha_expander_subtitle"))
            sha_exp.set_expanded(self.sha_expanded)
            sha_exp.connect(
                "notify::expanded", lambda e, *_: setattr(self, "sha_expanded", e.get_expanded())
            )

            explain_box = Gtk.Box(
                orientation=Gtk.Orientation.VERTICAL,
                spacing=10,
                margin_top=10,
                margin_bottom=12,
                margin_start=14,
                margin_end=14,
            )

            explain_lbl = Gtk.Label(label=t("step2.sha_explain"), xalign=0, wrap=True)
            explain_lbl.add_css_class("dim-label")
            explain_box.append(explain_lbl)

            expected_group = Gtk.ListBox()
            expected_group.add_css_class("boxed-list")
            self.sha_expected_entry = Adw.EntryRow()
            self.sha_expected_entry.set_use_markup(False)
            self.sha_expected_entry.set_title(t("step2.sha_expected_label"))
            self.sha_expected_entry.set_text(self.sha_expected_input)
            self.sha_expected_entry.connect("changed", self._on_sha_expected_changed)
            expected_group.append(self.sha_expected_entry)
            explain_box.append(expected_group)

            sha_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            self.sha_btn = Gtk.Button(label=t("step2.verify_sha"))
            self.sha_btn.connect("clicked", self._on_compute_sha256)
            sha_btn_row.append(self.sha_btn)
            explain_box.append(sha_btn_row)

            self.sha_status_banner = Gtk.Label(label="", xalign=0, wrap=True)
            self.sha_status_banner.set_visible(False)
            explain_box.append(self.sha_status_banner)

            self.sha_label = Gtk.Label(label="", xalign=0, wrap=True, selectable=True)
            self.sha_label.add_css_class("mono-box")
            self.sha_label.add_css_class("dim-label")
            self.sha_label.set_visible(False)
            explain_box.append(self.sha_label)

            self._refresh_sha_ui()

            sha_exp.add_row(explain_box)
            sha_list.append(sha_exp)
            box.append(sha_list)

        # Recent ISOs from Downloads
        recent_title = Gtk.Label(label=t("step2.recent_title"))
        recent_title.add_css_class("heading")
        recent_title.set_xalign(0)
        recent_title.set_margin_top(6)
        box.append(recent_title)

        if self.recent_isos:
            list_box = Gtk.ListBox()
            list_box.add_css_class("boxed-list")
            list_box.set_selection_mode(Gtk.SelectionMode.NONE)
            for iso in self.recent_isos:
                row = Adw.ActionRow()
                row.set_use_markup(False)
                row.set_title(iso.name)
                row.set_subtitle(f"{iso.size_human}  ·  {iso.path.parent}")
                pick_btn = Gtk.Button(label="✓" if self.selected_iso and self.selected_iso.path == iso.path else t("step2.choose_file").replace("…", ""))
                pick_btn.set_valign(Gtk.Align.CENTER)
                if self.selected_iso and self.selected_iso.path == iso.path:
                    pick_btn.add_css_class("suggested-action")
                pick_btn.connect("clicked", self._on_pick_recent_iso, iso)
                row.add_suffix(pick_btn)
                list_box.append(row)
            box.append(list_box)
        else:
            no_rec = Gtk.Label(label=t("step2.no_recent"))
            no_rec.add_css_class("dim-label")
            no_rec.set_xalign(0)
            no_rec.set_wrap(True)
            box.append(no_rec)

        # Navigation buttons
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        nav.set_margin_top(10)
        back_btn = Gtk.Button(label=t("step2.back"))
        back_btn.connect("clicked", lambda *_: self._go_step(1))
        nav.append(back_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        nav.append(spacer)

        next_btn = Gtk.Button(label=t("step2.next"))
        next_btn.add_css_class("suggested-action")
        next_btn.set_sensitive(self.selected_iso is not None)
        next_btn.connect("clicked", lambda *_: self._go_step(3))
        nav.append(next_btn)
        box.append(nav)
        return box

    def _on_browse_iso(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog()
        iso_filter = Gtk.FileFilter()
        iso_filter.set_name("Linux Images (*.iso, *.img)")
        iso_filter.add_pattern("*.iso")
        iso_filter.add_pattern("*.ISO")
        iso_filter.add_pattern("*.img")
        iso_filter.add_pattern("*.IMG")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(iso_filter)
        dialog.set_filters(filters)
        dialog.open(self, None, self._on_browse_iso_done)

    def _on_browse_iso_done(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(result)
        except Exception:
            return
        if gfile and gfile.get_path():
            self.selected_iso = inspect_iso_file(Path(gfile.get_path()))
            self.iso_sha256 = None
            self.recent_isos = find_recent_isos()
            self._build_ui()

    def _on_pick_recent_iso(self, _btn: Gtk.Button, iso: IsoFileInfo) -> None:
        self.selected_iso = iso
        self.iso_sha256 = None
        self._build_ui()

    def _on_refresh_recent_isos(self, _btn: Gtk.Button) -> None:
        self.recent_isos = find_recent_isos()
        self._build_ui()

    def _on_sha_expected_changed(self, entry: Adw.EntryRow) -> None:
        self.sha_expected_input = entry.get_text()
        self._refresh_sha_ui()

    def _refresh_sha_ui(self) -> None:
        if not hasattr(self, "sha_status_banner") or not hasattr(self, "sha_label"):
            return
        for cls in ("success-card", "warning-card", "info-card"):
            self.sha_status_banner.remove_css_class(cls)

        if not self.iso_sha256:
            self.sha_status_banner.set_visible(False)
            self.sha_label.set_visible(False)
            return

        self.sha_label.set_text(t("step2.sha_result", digest=self.iso_sha256))
        self.sha_label.set_visible(True)

        match = compare_sha256(self.iso_sha256, self.sha_expected_input)
        if match is True:
            self.sha_status_banner.set_text(t("step2.sha_match"))
            self.sha_status_banner.add_css_class("success-card")
            self.sha_status_banner.set_visible(True)
        elif match is False:
            self.sha_status_banner.set_text(t("step2.sha_mismatch"))
            self.sha_status_banner.add_css_class("warning-card")
            self.sha_status_banner.set_visible(True)
        else:
            self.sha_status_banner.set_text(t("step2.sha_no_expected"))
            self.sha_status_banner.add_css_class("info-card")
            self.sha_status_banner.set_visible(True)

    def _on_compute_sha256(self, _btn: Gtk.Button) -> None:
        if not self.selected_iso:
            return
        self.sha_expanded = True
        self.sha_btn.set_sensitive(False)
        self.sha_status_banner.set_text(t("step2.sha_computing"))
        for cls in ("success-card", "warning-card"):
            self.sha_status_banner.remove_css_class(cls)
        self.sha_status_banner.add_css_class("info-card")
        self.sha_status_banner.set_visible(True)
        target_path = self.selected_iso.path

        def worker() -> None:
            digest = compute_sha256(target_path)
            GLib.idle_add(self._on_sha256_finished, digest)

        threading.Thread(target=worker, daemon=True).start()

    def _on_sha256_finished(self, digest: str) -> bool:
        self.iso_sha256 = digest
        self._refresh_sha_ui()
        if hasattr(self, "sha_btn"):
            self.sha_btn.set_sensitive(True)
        return False

    def _build_step3_flash(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(8)
        box.set_margin_bottom(24)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(label=t("step3.title"))
        title.add_css_class("title-2")
        title.set_xalign(0)
        box.append(title)

        subtitle = Gtk.Label(label=t("step3.subtitle"))
        subtitle.add_css_class("dim-label")
        subtitle.set_xalign(0)
        subtitle.set_wrap(True)
        box.append(subtitle)

        # Selected ISO reminder
        if self.selected_iso:
            iso_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            iso_bar.add_css_class("info-card")
            lbl = Gtk.Label(
                label=t(
                    "step2.selected_file",
                    name=self.selected_iso.name,
                    size=self.selected_iso.size_human,
                )
            )
            lbl.set_xalign(0)
            lbl.set_wrap(True)
            iso_bar.append(lbl)
            box.append(iso_bar)

        refresh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        refresh_btn = Gtk.Button(label=t("step3.refresh_drives"))
        refresh_btn.set_sensitive(not self.is_busy)
        refresh_btn.connect("clicked", self._on_refresh_drives)
        refresh_row.append(refresh_btn)

        auto_hint = Gtk.Label(label=t("step3.auto_refresh_hint"))
        auto_hint.add_css_class("dim-label")
        auto_hint.add_css_class("caption")
        refresh_row.append(auto_hint)
        box.append(refresh_row)

        selected_drive = self._get_selected_drive(self.selected_drive_id)

        if self.usb_drives:
            list_box = Gtk.ListBox()
            list_box.add_css_class("boxed-list")
            list_box.set_selection_mode(Gtk.SelectionMode.NONE)
            first_check: Optional[Gtk.CheckButton] = None
            for drive in self.usb_drives:
                row = Adw.ActionRow()
                row.set_use_markup(False)
                row.set_title(drive.summary_title)
                details = drive.display_path
                if drive.label:
                    details += f"  ·  {drive.label}"
                if drive.filesystem:
                    details += f" ({drive.filesystem})"
                row.set_subtitle(details)

                if drive.usb_generation:
                    icon_prefix = "🐢 " if drive.is_usb2_or_slower else "⚡ "
                    speed_badge = Gtk.Label(
                        label=f"{icon_prefix}{drive.usb_generation}",
                        valign=Gtk.Align.CENTER,
                    )
                    speed_badge.add_css_class("distro-badge")
                    row.add_suffix(speed_badge)

                radio = Gtk.CheckButton()
                if first_check is None:
                    first_check = radio
                else:
                    radio.set_group(first_check)
                radio.set_active(drive.device_id == self.selected_drive_id)
                radio.set_sensitive(not self.is_busy)
                radio.connect("toggled", self._on_select_flash_drive, drive.device_id)
                row.add_prefix(radio)
                row.set_activatable_widget(radio)
                list_box.append(row)
            box.append(list_box)
        else:
            no_drv = Gtk.Label(label=t("step3.no_drives"))
            no_drv.add_css_class("warning-card")
            no_drv.set_xalign(0)
            no_drv.set_wrap(True)
            box.append(no_drv)

        # USB speed hint (USB 2.0 vs USB 3.0)
        if selected_drive and selected_drive.usb_speed_mbps > 0:
            if selected_drive.is_usb2_or_slower:
                sp_lbl = Gtk.Label(
                    label=t("step3.usb2_hint", speed=selected_drive.usb_speed_mbps),
                    xalign=0,
                    wrap=True,
                )
                sp_lbl.add_css_class("info-card")
                box.append(sp_lbl)
            else:
                sp_lbl = Gtk.Label(
                    label=t(
                        "step3.usb3_hint",
                        gen=selected_drive.usb_generation or "USB 3.0",
                        speed=selected_drive.usb_speed_mbps,
                    ),
                    xalign=0,
                    wrap=True,
                )
                sp_lbl.add_css_class("success-card")
                box.append(sp_lbl)

        # Read-only check
        is_read_only = selected_drive is not None and selected_drive.is_read_only
        if is_read_only:
            ro_lbl = Gtk.Label(label=t("step3.read_only"), xalign=0, wrap=True)
            ro_lbl.add_css_class("warning-card")
            box.append(ro_lbl)

        # Size warning check
        too_small = (
            selected_drive is not None
            and self.selected_iso is not None
            and selected_drive.size_bytes < self.selected_iso.size_bytes
        )
        if too_small and selected_drive and self.selected_iso:
            small_lbl = Gtk.Label(
                label=t(
                    "step3.too_small",
                    drive_size=selected_drive.size_human,
                    iso_size=self.selected_iso.size_human,
                )
            )
            small_lbl.add_css_class("warning-card")
            small_lbl.set_xalign(0)
            small_lbl.set_wrap(True)
            box.append(small_lbl)

        # Verify switch
        verify_list = Gtk.ListBox()
        verify_list.add_css_class("boxed-list")
        verify_row = Adw.SwitchRow()
        verify_row.set_title(t("step3.verify_after"))
        verify_row.set_active(self.verify_after_flash)
        verify_row.set_sensitive(not self.is_busy)
        verify_row.connect(
            "notify::active", lambda sw, *_: setattr(self, "verify_after_flash", sw.get_active())
        )
        verify_list.append(verify_row)
        box.append(verify_list)

        # Warning box
        warn_lbl = Gtk.Label(label=t("step3.warning_box"))
        warn_lbl.add_css_class("warning-card")
        warn_lbl.set_xalign(0)
        warn_lbl.set_wrap(True)
        box.append(warn_lbl)

        # Progress widgets
        self.flash_progress_bar = Gtk.ProgressBar()
        self.flash_progress_bar.set_show_text(True)
        self.flash_progress_bar.set_visible(self.is_busy)
        box.append(self.flash_progress_bar)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_row.set_visible(self.is_busy)
        self.flash_status_row = status_row
        self.flash_spinner = Gtk.Spinner()
        if self.is_busy:
            self.flash_spinner.start()
        status_row.append(self.flash_spinner)

        self.flash_status_label = Gtk.Label(label="")
        self.flash_status_label.add_css_class("dim-label")
        self.flash_status_label.set_xalign(0)
        self.flash_status_label.set_wrap(True)
        self.flash_status_label.set_hexpand(True)
        status_row.append(self.flash_status_label)
        box.append(status_row)

        # Navigation
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        nav.set_margin_top(6)
        back_btn = Gtk.Button(label=t("step2.back"))
        back_btn.set_sensitive(not self.is_busy)
        back_btn.connect("clicked", lambda *_: self._go_step(2))
        nav.append(back_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        nav.append(spacer)

        if self.is_busy:
            cancel_btn = Gtk.Button(label=t("step3.cancel_flash"))
            cancel_btn.connect("clicked", self._on_request_cancel_flash)
            nav.append(cancel_btn)

        self.start_flash_btn = Gtk.Button(label=t("step3.start_flash"))
        self.start_flash_btn.add_css_class("destructive-action")
        self.start_flash_btn.set_sensitive(
            not self.is_busy
            and selected_drive is not None
            and self.selected_iso is not None
            and not too_small
            and not is_read_only
        )
        self.start_flash_btn.connect("clicked", self._on_request_flash)
        nav.append(self.start_flash_btn)
        box.append(nav)
        return box

    def _on_select_flash_drive(self, radio: Gtk.CheckButton, device_id: str) -> None:
        if radio.get_active() and self.selected_drive_id != device_id:
            self.selected_drive_id = device_id
            self._build_ui()

    def _on_refresh_drives(self, _btn: Gtk.Button) -> None:
        self.usb_drives = self.backend.list_usb_drives()
        valid_ids = {d.device_id for d in self.usb_drives}
        if self.selected_drive_id not in valid_ids:
            self.selected_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
        if self.format_drive_id not in valid_ids:
            self.format_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
        self._build_ui()

    def _get_selected_drive(self, device_id: Optional[str]) -> Optional[UsbDrive]:
        if not device_id:
            return None
        for d in self.usb_drives:
            if d.device_id == device_id:
                return d
        return None

    def _on_request_flash(self, _btn: Gtk.Button) -> None:
        drive = self._get_selected_drive(self.selected_drive_id)
        if not drive or not self.selected_iso:
            return
        dialog = Adw.AlertDialog(
            heading=t("step3.confirm_title"),
            body=t(
                "step3.confirm_body",
                drive_name=drive.summary_title,
                drive_path=drive.display_path,
                iso_name=self.selected_iso.name,
            ),
        )
        dialog.add_response("cancel", t("step3.confirm_cancel"))
        dialog.add_response("proceed", t("step3.confirm_proceed"))
        dialog.set_response_appearance("proceed", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", self._on_confirm_flash_response, drive)
        dialog.present(self)

    def _auto_poll_drives(self) -> bool:
        """Auto-detect newly plugged-in or removed USB drives without UI flicker."""
        if not self.is_busy and (
            (self.active_tab == "boot" and self.current_step == 3) or self.active_tab == "format"
        ):
            latest = self.backend.list_usb_drives()
            old_sig = [(d.device_id, d.size_bytes, d.usb_speed_mbps, d.is_read_only) for d in self.usb_drives]
            new_sig = [(d.device_id, d.size_bytes, d.usb_speed_mbps, d.is_read_only) for d in latest]
            if old_sig != new_sig:
                self.usb_drives = latest
                valid_ids = {d.device_id for d in self.usb_drives}
                if self.selected_drive_id not in valid_ids:
                    self.selected_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
                if self.format_drive_id not in valid_ids:
                    self.format_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
                self._build_ui()
        return True

    def _on_request_cancel_flash(self, _btn: Gtk.Button) -> None:
        dlg = Adw.AlertDialog(
            heading=t("step3.cancel_confirm_title"),
            body=t("step3.cancel_confirm_body"),
        )
        dlg.add_response("keep", t("step3.confirm_cancel"))
        dlg.add_response("abort", t("step3.cancel_confirm_yes"))
        dlg.set_response_appearance("abort", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.connect("response", self._on_confirm_cancel_response)
        dlg.present(self)

    def _on_confirm_cancel_response(self, _dlg: Adw.AlertDialog, response: str) -> None:
        if response == "abort" and self.cancel_event is not None:
            self.cancel_event.set()

    def _on_confirm_flash_response(
        self, _dialog: Adw.AlertDialog, response: str, drive: UsbDrive
    ) -> None:
        if response != "proceed" or not self.selected_iso:
            return
        self.is_busy = True
        self.cancel_event = threading.Event()
        self.last_flashed_drive = drive
        self._build_ui()
        self.flash_progress_bar.set_visible(True)
        self.flash_status_row.set_visible(True)
        self.flash_status_label.set_text(t("step3.progress_prepare"))

        iso_path = self.selected_iso.path
        verify = self.verify_after_flash
        cancel_ev = self.cancel_event

        def on_progress(update: ProgressUpdate) -> None:
            GLib.idle_add(self._apply_flash_progress, update)

        def worker() -> None:
            result = self.backend.flash_iso(
                iso_path, drive, verify=verify, progress_cb=on_progress, cancel_event=cancel_ev
            )
            GLib.idle_add(self._on_flash_complete, result)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_flash_progress(self, update: ProgressUpdate) -> bool:
        if not hasattr(self, "flash_progress_bar"):
            return False
        self.flash_progress_bar.set_fraction(max(0.0, min(1.0, update.fraction)))
        pct = int(round(update.fraction * 100))
        done_str = format_bytes_human(update.bytes_done)
        total_str = format_bytes_human(update.bytes_total)
        eta_str = format_eta_human(update.eta_seconds, lang=get_language())
        if update.phase == "prepare":
            self.flash_status_label.set_text(t("step3.progress_prepare"))
        elif update.phase == "writing":
            self.flash_status_label.set_text(
                t(
                    "step3.progress_writing",
                    done=done_str,
                    total=total_str,
                    percent=pct,
                    speed=update.speed_mb_s,
                    eta=eta_str,
                )
            )
        elif update.phase == "syncing":
            self.flash_status_label.set_text(t("step3.progress_syncing"))
        elif update.phase == "verifying":
            self.flash_status_label.set_text(
                t("step3.progress_verifying", done=done_str, total=total_str, percent=pct)
            )
        return False

    def _send_done_notification(self) -> None:
        app = self.get_application()
        if app is None:
            return
        try:
            note = Gio.Notification.new(t("step4.notify_title"))
            note.set_body(t("step4.notify_body"))
            app.send_notification("flash-complete", note)
        except Exception:
            pass

    def _on_flash_complete(self, result: OperationResult) -> bool:
        self.is_busy = False
        self.cancel_event = None
        if result.success:
            self.current_step = 4
            self._build_ui()
            self._send_done_notification()
        elif result.message == "CANCELLED":
            self._build_ui()
            self._show_toast(t("step3.cancelled_notice"))
        else:
            self._build_ui()
            err_dlg = Adw.AlertDialog(heading=t("step3.error_title"), body=result.message)
            err_dlg.add_response("ok", "OK")
            err_dlg.present(self)
        return False

    def _build_step4_done(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(8)
        box.set_margin_bottom(24)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(label=f"✅  {t('step4.title')}")
        title.add_css_class("title-2")
        title.set_xalign(0)
        title.set_wrap(True)
        box.append(title)

        sub = Gtk.Label(label=t("step4.subtitle"))
        sub.add_css_class("dim-label")
        sub.set_xalign(0)
        sub.set_wrap(True)
        box.append(sub)

        reassure = Gtk.Label(label=t("step4.reassure"))
        reassure.add_css_class("success-card")
        reassure.set_xalign(0)
        reassure.set_wrap(True)
        box.append(reassure)

        steps_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        steps_card.add_css_class("distro-card")
        st_title = Gtk.Label(label=t("step4.steps_title"))
        st_title.add_css_class("heading")
        st_title.set_xalign(0)
        steps_card.append(st_title)
        for key in ("step4.step_a", "step4.step_b", "step4.step_c", "step4.step_d"):
            lbl = Gtk.Label(label=t(key))
            lbl.set_xalign(0)
            lbl.set_wrap(True)
            steps_card.append(lbl)
        box.append(steps_card)

        # Boot key table
        keys_title = Gtk.Label(label=t("step4.boot_keys_title"))
        keys_title.add_css_class("heading")
        keys_title.set_xalign(0)
        keys_title.set_margin_top(4)
        box.append(keys_title)

        grid = Gtk.Grid()
        grid.set_column_spacing(24)
        grid.set_row_spacing(6)
        grid.add_css_class("distro-card")
        for col, hkey in enumerate(("step4.col_vendor", "step4.col_boot", "step4.col_bios")):
            hdr = Gtk.Label(label=t(hkey))
            hdr.add_css_class("heading")
            hdr.set_xalign(0)
            grid.attach(hdr, col, 0, 1, 1)
        for row_idx, entry in enumerate(BOOT_KEY_GUIDE, start=1):
            for col, val in enumerate((entry.vendor, entry.boot_menu_key, entry.bios_key)):
                lbl = Gtk.Label(label=val)
                lbl.set_xalign(0)
                grid.attach(lbl, col, row_idx, 1, 1)
        box.append(grid)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        actions.set_margin_top(6)
        if self.last_flashed_drive is not None:
            eject_btn = Gtk.Button(label=f"⏏  {t('step4.eject_button')}")
            eject_btn.add_css_class("suggested-action")
            eject_btn.connect("clicked", self._on_eject_flashed_drive)
            actions.append(eject_btn)

        again_btn = Gtk.Button(label=t("step4.create_another"))
        again_btn.connect("clicked", lambda *_: self._go_step(1))
        actions.append(again_btn)

        fmt_btn = Gtk.Button(label=t("step4.go_format"))
        fmt_btn.connect("clicked", lambda *_: self._switch_to_tab("format"))
        actions.append(fmt_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions.append(spacer)

        donate_btn = Gtk.Button(label=t("support.subtle_link"))
        donate_btn.add_css_class("flat")
        donate_btn.add_css_class("subtle-donate")
        donate_btn.connect("clicked", lambda *_: self._show_support_dialog())
        actions.append(donate_btn)

        box.append(actions)
        return box

    def _on_eject_flashed_drive(self, btn: Gtk.Button) -> None:
        if not self.last_flashed_drive:
            return
        btn.set_sensitive(False)
        res = self.backend.eject_drive(self.last_flashed_drive)
        if res.success:
            self.last_flashed_drive = None
            self._show_toast(t("step4.ejected_toast"))
        else:
            btn.set_sensitive(True)
            self._show_toast(t("step4.eject_error", error=res.message))

    # ------------------------------------------------------------------
    # Tab 2: Restore / Format USB Stick
    # ------------------------------------------------------------------
    def _build_format_page(self) -> Gtk.Widget:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(820)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(18)
        box.set_margin_bottom(24)
        box.set_margin_start(18)
        box.set_margin_end(18)

        title = Gtk.Label(label=t("format.title"))
        title.add_css_class("title-2")
        title.set_xalign(0)
        title.set_wrap(True)
        box.append(title)

        sub = Gtk.Label(label=t("format.subtitle"))
        sub.add_css_class("dim-label")
        sub.set_xalign(0)
        sub.set_wrap(True)
        box.append(sub)

        refresh_btn = Gtk.Button(label=t("step3.refresh_drives"))
        refresh_btn.set_halign(Gtk.Align.START)
        refresh_btn.set_sensitive(not self.is_busy)
        refresh_btn.connect("clicked", self._on_refresh_drives)
        box.append(refresh_btn)

        fmt_drive = self._get_selected_drive(self.format_drive_id)

        if self.usb_drives:
            list_box = Gtk.ListBox()
            list_box.add_css_class("boxed-list")
            list_box.set_selection_mode(Gtk.SelectionMode.NONE)
            first_radio: Optional[Gtk.CheckButton] = None
            for drive in self.usb_drives:
                row = Adw.ActionRow()
                row.set_use_markup(False)
                row.set_title(drive.summary_title)
                row.set_subtitle(drive.display_path)
                radio = Gtk.CheckButton()
                if first_radio is None:
                    first_radio = radio
                else:
                    radio.set_group(first_radio)
                radio.set_active(drive.device_id == self.format_drive_id)
                radio.set_sensitive(not self.is_busy)
                radio.connect("toggled", self._on_select_format_drive, drive.device_id)
                row.add_prefix(radio)
                row.set_activatable_widget(radio)
                list_box.append(row)
            box.append(list_box)
        else:
            no_drv = Gtk.Label(label=t("step3.no_drives"))
            no_drv.add_css_class("warning-card")
            no_drv.set_xalign(0)
            no_drv.set_wrap(True)
            box.append(no_drv)

        # Filesystem selector
        fs_heading = Gtk.Label(label=t("format.fs_label"))
        fs_heading.add_css_class("heading")
        fs_heading.set_xalign(0)
        box.append(fs_heading)

        fs_list = Gtk.ListBox()
        fs_list.add_css_class("boxed-list")
        fs_list.set_selection_mode(Gtk.SelectionMode.NONE)
        fs_map = {
            FormatFilesystem.EXFAT: "format.fs_exfat",
            FormatFilesystem.FAT32: "format.fs_fat32",
            FormatFilesystem.EXT4: "format.fs_ext4",
            FormatFilesystem.NTFS: "format.fs_ntfs",
        }
        first_fs_radio: Optional[Gtk.CheckButton] = None
        for fs in self.backend.supported_filesystems():
            row = Adw.ActionRow()
            row.set_use_markup(False)
            row.set_title(t(fs_map[fs]))
            radio = Gtk.CheckButton()
            if first_fs_radio is None:
                first_fs_radio = radio
            else:
                radio.set_group(first_fs_radio)
            radio.set_active(fs == self.format_fs)
            radio.set_sensitive(not self.is_busy)
            radio.connect("toggled", self._on_select_fs, fs)
            row.add_prefix(radio)
            row.set_activatable_widget(radio)
            fs_list.append(row)
        box.append(fs_list)

        # Volume label entry
        label_group = Gtk.ListBox()
        label_group.add_css_class("boxed-list")
        self.label_entry = Adw.EntryRow()
        self.label_entry.set_title(t("format.name_label"))
        self.label_entry.set_text(self.format_label)
        self.label_entry.set_sensitive(not self.is_busy)
        self.label_entry.connect(
            "changed", lambda e: setattr(self, "format_label", e.get_text())
        )
        label_group.append(self.label_entry)
        box.append(label_group)

        warn = Gtk.Label(label=t("format.warning"))
        warn.add_css_class("warning-card")
        warn.set_xalign(0)
        warn.set_wrap(True)
        box.append(warn)

        self.format_progress_bar = Gtk.ProgressBar()
        self.format_progress_bar.set_visible(self.is_busy)
        box.append(self.format_progress_bar)

        self.format_status_label = Gtk.Label(label="")
        self.format_status_label.add_css_class("dim-label")
        self.format_status_label.set_xalign(0)
        self.format_status_label.set_visible(self.is_busy)
        box.append(self.format_status_label)

        fmt_btn = Gtk.Button(label=t("format.start_button"))
        fmt_btn.add_css_class("destructive-action")
        fmt_btn.set_halign(Gtk.Align.END)
        fmt_btn.set_sensitive(not self.is_busy and fmt_drive is not None)
        fmt_btn.connect("clicked", self._on_request_format)
        box.append(fmt_btn)

        clamp.set_child(box)
        scrolled.set_child(clamp)
        return scrolled

    def _on_select_format_drive(self, radio: Gtk.CheckButton, device_id: str) -> None:
        if radio.get_active() and self.format_drive_id != device_id:
            self.format_drive_id = device_id
            self._build_ui()

    def _on_select_fs(self, radio: Gtk.CheckButton, fs: FormatFilesystem) -> None:
        if radio.get_active():
            self.format_fs = fs

    def _on_request_format(self, _btn: Gtk.Button) -> None:
        drive = self._get_selected_drive(self.format_drive_id)
        if not drive:
            return
        label = (self.format_label or "USB-STICK").strip() or "USB-STICK"
        dialog = Adw.AlertDialog(
            heading=t("format.confirm_title"),
            body=t(
                "format.confirm_body",
                drive_name=drive.summary_title,
                drive_path=drive.display_path,
                fs=self.format_fs.value.upper(),
                label=label,
            ),
        )
        dialog.add_response("cancel", t("step3.confirm_cancel"))
        dialog.add_response("proceed", t("format.confirm_proceed"))
        dialog.set_response_appearance("proceed", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", self._on_confirm_format_response, drive, label)
        dialog.present(self)

    def _on_confirm_format_response(
        self, _dialog: Adw.AlertDialog, response: str, drive: UsbDrive, label: str
    ) -> None:
        if response != "proceed":
            return
        self.is_busy = True
        self._build_ui()
        self.format_progress_bar.set_visible(True)
        self.format_status_label.set_visible(True)
        self.format_status_label.set_text(t("format.working"))

        fs = self.format_fs

        def on_progress(update: ProgressUpdate) -> None:
            GLib.idle_add(self._apply_format_progress, update)

        def worker() -> None:
            result = self.backend.format_drive(drive, fs, label, progress_cb=on_progress)
            GLib.idle_add(self._on_format_complete, result)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_format_progress(self, update: ProgressUpdate) -> bool:
        if hasattr(self, "format_progress_bar"):
            self.format_progress_bar.set_fraction(max(0.0, min(1.0, update.fraction)))
        return False

    def _on_format_complete(self, result: OperationResult) -> bool:
        self.is_busy = False
        self.usb_drives = self.backend.list_usb_drives()
        self._build_ui()
        if result.success:
            dlg = Adw.AlertDialog(
                heading=t("format.success_title"),
                body=t("format.success_body"),
            )
        else:
            dlg = Adw.AlertDialog(
                heading=t("format.error_title"),
                body=result.message,
            )
        dlg.add_response("ok", "OK")
        dlg.present(self)
        return False

    # ------------------------------------------------------------------
    # Navigation & Dialogs
    # ------------------------------------------------------------------
    def _go_step(self, step: int) -> None:
        self.current_step = step
        if step == 2:
            self.recent_isos = find_recent_isos()
        elif step == 3:
            self.usb_drives = self.backend.list_usb_drives()
            valid_ids = {d.device_id for d in self.usb_drives}
            if self.selected_drive_id not in valid_ids:
                self.selected_drive_id = self.usb_drives[0].device_id if self.usb_drives else None
        self._build_ui()

    def _switch_to_tab(self, tab_name: str) -> None:
        self.active_tab = tab_name
        self.usb_drives = self.backend.list_usb_drives()
        self._build_ui()

    def _show_about_dialog(self) -> None:
        dlg = Adw.AboutDialog()
        dlg.set_application_name(APP_NAME)
        dlg.set_application_icon(APP_ID)
        dlg.set_version(__version__)
        dlg.set_developer_name(AUTHOR_NAME)
        dlg.set_comments(t("about.tagline"))
        dlg.set_website(REPO_URL)
        dlg.set_issue_url(ISSUES_URL)
        dlg.set_license_type(Gtk.License.MIT_X11)
        dlg.add_link(GLib.markup_escape_text(t("about.donate_link")), DONATE_URL)
        add_suite_about_links(dlg)
        dlg.present(self)

    def _show_support_dialog(self) -> None:
        SupportDialog(self).present(self)

    def _show_suite_dialog(self) -> None:
        PinguinAppsDialog(self).present(self)

    def _show_contact_dialog(self) -> None:
        BugReportDialog(self, on_toast=self._show_toast).present(self)


class PinguinDriveGtkApp(Adw.Application):
    """GTK4 + Libadwaita Application wrapper."""

    def __init__(self, initial_iso: Optional[Path] = None) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.initial_iso = initial_iso

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = PinguinDriveWindow(self, initial_iso=self.initial_iso)
        win.present()


def run_gtk_app(initial_iso: Optional[Path] = None) -> int:
    """Launch the native Linux GTK4 + Libadwaita application."""
    if GLib.get_prgname() != APP_ID:
        GLib.set_prgname(APP_ID)
    if GLib.get_application_name() != APP_NAME:
        GLib.set_application_name(APP_NAME)
    app = PinguinDriveGtkApp(initial_iso=initial_iso)
    return app.run([APP_ID])
