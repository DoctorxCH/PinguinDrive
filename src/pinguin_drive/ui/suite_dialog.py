"""Showcase dialog & About links for the full DoctorxCH Pinguin app suite."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .. import APP_ID, APP_NAME  # noqa: E402
from ..i18n import t  # noqa: E402

PINGUIN_SUITE: Tuple[Tuple[str, str, str, str, str], ...] = (
    (
        "PinguinDrive",
        "io.github.doctorxch.PinguinDrive",
        "pinguin-drive",
        "suite.desc_drive",
        "https://github.com/DoctorxCH/PinguinDrive",
    ),
    (
        "PinguinInstaller",
        "io.github.doctorxch.PinguinInstaller",
        "pinguin-installer",
        "suite.desc_installer",
        "https://github.com/DoctorxCH/PinguinInstaller",
    ),
    (
        "PinguinManager",
        "io.github.doctorxch.PinguinManager",
        "pinguin-manager",
        "suite.desc_manager",
        "https://github.com/DoctorxCH/PinguinManager",
    ),
    (
        "PinguinTerminal",
        "io.github.doctorxch.PinguinTerminal",
        "pinguin-terminal",
        "suite.desc_terminal",
        "https://github.com/DoctorxCH/PinguinTerminal",
    ),
    (
        "PinguinShot",
        "io.github.doctorxch.PinguinShot",
        "pinguin-shot",
        "suite.desc_shot",
        "https://github.com/DoctorxCH/PinguinShot",
    ),
    (
        "PinguinClip",
        "io.github.doctorxch.PinguinClip",
        "pinguin-clip",
        "suite.desc_clip",
        "https://github.com/DoctorxCH/PinguinClip",
    ),
    (
        "PinguinPhone",
        "io.github.doctorxch.PinguinPhone",
        "pinguin-phone",
        "suite.desc_phone",
        "https://github.com/DoctorxCH/PinguinPhone",
    ),
    (
        "PinguinPilot",
        "io.github.doctorxch.PinguinPilot",
        "pinguin-pilot",
        "suite.desc_pilot",
        "https://github.com/DoctorxCH/PinguinPilot",
    ),
)


def _open_uri(window: Gtk.Window, uri: str) -> None:
    try:
        Gtk.UriLauncher(uri=uri).launch(window, None, None)
    except Exception:
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except Exception:
            pass


def _find_cli(cli_name: str) -> str:
    local_bin = Path.home() / ".local" / "bin" / cli_name
    if local_bin.is_file():
        return str(local_bin)
    return shutil.which(cli_name) or ""


def add_suite_about_links(dlg: Adw.AboutDialog) -> None:
    """Add all sibling Pinguin apps to Adw.AboutDialog."""
    for name, _app_id, _cli, desc_key, url in PINGUIN_SUITE:
        if name != APP_NAME:
            label = f"{name} — {t(desc_key)}"
            dlg.add_link(GLib.markup_escape_text(label), url)
    dlg.add_link(
        GLib.markup_escape_text(t("suite.all_repos")),
        "https://github.com/DoctorxCH?tab=repositories",
    )


class PinguinAppsDialog(Adw.Dialog):
    """Visual launcher & discovery dialog showing all Pinguin apps."""

    def __init__(self, parent_window: Adw.ApplicationWindow) -> None:
        super().__init__(title=t("suite.title"), content_width=580, content_height=560)
        self._parent = parent_window

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        clamp = Adw.Clamp(
            maximum_size=540, margin_top=14, margin_bottom=20, margin_start=18, margin_end=18
        )
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        sub = Gtk.Label(label=t("suite.subtitle"), xalign=0, wrap=True)
        sub.add_css_class("dim-label")
        vbox.append(sub)

        group = Adw.PreferencesGroup()
        for name, app_id, cli_name, desc_key, url in PINGUIN_SUITE:
            row = Adw.ActionRow()
            row.set_use_markup(False)
            row.set_title(name)
            row.set_subtitle(t(desc_key))

            img = Gtk.Image.new_from_icon_name(app_id)
            img.set_pixel_size(40)
            row.add_prefix(img)

            if app_id == APP_ID:
                badge = Gtk.Label(label=t("suite.current"), valign=Gtk.Align.CENTER)
                badge.add_css_class("distro-badge")
                row.add_suffix(badge)
            else:
                exe = _find_cli(cli_name)
                if exe:
                    open_btn = Gtk.Button(label=t("suite.open"), valign=Gtk.Align.CENTER)
                    open_btn.add_css_class("pill")
                    open_btn.add_css_class("suggested-action")
                    open_btn.connect("clicked", lambda _b, e=exe: self._launch_app(e))
                    row.add_suffix(open_btn)
                else:
                    gh_btn = Gtk.Button(label="GitHub", valign=Gtk.Align.CENTER)
                    gh_btn.add_css_class("pill")
                    gh_btn.connect("clicked", lambda _b, u=url: _open_uri(self._parent, u))
                    row.add_suffix(gh_btn)

            group.add(row)

        vbox.append(group)
        clamp.set_child(vbox)
        scroll.set_child(clamp)
        toolbar.set_content(scroll)
        self.set_child(toolbar)

    def _launch_app(self, exe: str) -> None:
        try:
            subprocess.Popen([exe], start_new_session=True)
            self.close()
        except Exception:
            pass
