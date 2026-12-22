"""SupportDialog and BugReportDialog matching the Pinguin app suite standards."""

from __future__ import annotations

import platform
import urllib.parse
from pathlib import Path
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

from .. import APP_NAME, DONATE_URL, ISSUES_URL, __version__  # noqa: E402
from ..i18n import t  # noqa: E402


def _open_uri(window: Gtk.Window, uri: str) -> None:
    try:
        Gtk.UriLauncher(uri=uri).launch(window, None, None)
    except Exception:
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except Exception:
            pass


def _collect_system_info() -> str:
    distro = ""
    os_release = Path("/etc/os-release")
    if os_release.is_file():
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                distro = line.split("=", 1)[1].strip().strip('"')
                break
    return (
        f"- App: {APP_NAME} {__version__}\n"
        f"- OS: {distro or platform.platform()}\n"
        f"- Python: {platform.python_version()}\n"
        f"- Architecture: {platform.machine()}"
    )


class SupportDialog(Adw.Dialog):
    """Compact, unobtrusive Buy Me a Coffee dialog with QR code in a white rounded frame."""

    def __init__(self, parent_window: Gtk.Window) -> None:
        super().__init__(title=t("support.title"), content_width=360)
        self._parent = parent_window

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            margin_top=16,
            margin_bottom=20,
            margin_start=20,
            margin_end=20,
            halign=Gtk.Align.CENTER,
        )

        body = Gtk.Label(label=t("support.body"), wrap=True, justify=Gtk.Justification.CENTER)
        box.append(body)

        qr_path = Path(__file__).resolve().parent.parent / "assets" / "buymeacoffee_qr.png"
        if qr_path.is_file():
            qr_wrap = Gtk.Box(halign=Gtk.Align.CENTER)
            qr_wrap.add_css_class("qr-container")
            pic = Gtk.Picture.new_for_filename(str(qr_path))
            pic.set_size_request(180, 180)
            pic.set_can_shrink(True)
            qr_wrap.append(pic)
            box.append(qr_wrap)

        open_btn = Gtk.Button(label=t("support.open_link"), halign=Gtk.Align.CENTER)
        open_btn.add_css_class("suggested-action")
        open_btn.add_css_class("pill")
        open_btn.connect("clicked", lambda *_: _open_uri(self._parent, DONATE_URL))
        box.append(open_btn)

        toolbar.set_content(box)
        self.set_child(toolbar)


class BugReportDialog(Adw.Dialog):
    """Structured Contact / Bug Report form opening a pre-filled GitHub Issue."""

    def __init__(
        self,
        parent_window: Gtk.Window,
        on_toast: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(title=t("contact.title"), content_width=520, content_height=500)
        self._parent = parent_window
        self._on_toast = on_toast

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        vbox = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=14,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )

        intro = Gtk.Label(label=t("contact.body"), xalign=0, wrap=True)
        intro.add_css_class("dim-label")
        vbox.append(intro)

        group = Adw.PreferencesGroup()
        self._cat_keys = ["bug", "feature", "question"]
        cat_model = Gtk.StringList.new(
            [t("contact.cat_bug"), t("contact.cat_feature"), t("contact.cat_question")]
        )
        self._cat_row = Adw.ComboRow(title=t("contact.category"), model=cat_model)
        group.add(self._cat_row)

        self._title_row = Adw.EntryRow(title=t("contact.subject"))
        group.add(self._title_row)

        self._sysinfo_row = Adw.SwitchRow(title=t("contact.include_sysinfo"))
        self._sysinfo_row.set_active(True)
        group.add(self._sysinfo_row)
        vbox.append(group)

        msg_lbl = Gtk.Label(label=t("contact.message"), xalign=0)
        msg_lbl.add_css_class("heading")
        vbox.append(msg_lbl)

        self._text_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._text_view.set_top_margin(8)
        self._text_view.set_bottom_margin(8)
        self._text_view.set_left_margin(10)
        self._text_view.set_right_margin(10)
        tv_scroll = Gtk.ScrolledWindow(min_content_height=130, vexpand=True)
        tv_scroll.add_css_class("card")
        tv_scroll.set_child(self._text_view)
        vbox.append(tv_scroll)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, margin_top=4)
        copy_btn = Gtk.Button(label=t("contact.copy_btn"))
        copy_btn.connect("clicked", self._on_copy)
        btn_row.append(copy_btn)

        spacer = Gtk.Box(hexpand=True)
        btn_row.append(spacer)

        send_btn = Gtk.Button(label=t("contact.open_issues"))
        send_btn.add_css_class("suggested-action")
        send_btn.connect("clicked", self._on_open_github)
        btn_row.append(send_btn)
        vbox.append(btn_row)

        scroll.set_child(vbox)
        toolbar.set_content(scroll)
        self.set_child(toolbar)

    def _compose_report(self) -> tuple[str, str, str]:
        idx = self._cat_row.get_selected()
        cat = self._cat_keys[idx] if 0 <= idx < len(self._cat_keys) else "bug"
        subject = self._title_row.get_text().strip() or f"[{cat.upper()}] {APP_NAME}"
        buf = self._text_view.get_buffer()
        body = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        if self._sysinfo_row.get_active():
            sysinfo = _collect_system_info()
            body = f"{body}\n\n### System Info\n{sysinfo}".strip()
        label = "bug" if cat == "bug" else ("enhancement" if cat == "feature" else "question")
        return subject, body, label

    def _on_copy(self, _btn: Gtk.Button) -> None:
        subject, body, _ = self._compose_report()
        full = f"{subject}\n\n{body}"
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(full)
        if self._on_toast:
            self._on_toast(t("contact.copied"))

    def _on_open_github(self, _btn: Gtk.Button) -> None:
        subject, body, label = self._compose_report()
        query = urllib.parse.urlencode({"title": subject, "body": body, "labels": label})
        _open_uri(self._parent, f"{ISSUES_URL}/new?{query}")
        self.close()
