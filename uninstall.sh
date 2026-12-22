#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.doctorxch.PinguinDrive"
APP_DIR="${HOME}/.local/share/pinguin-drive"
LOCAL_BIN="${HOME}/.local/bin/pinguin-drive"
LOCAL_DESKTOP="${HOME}/.local/share/applications/${APP_ID}.desktop"
LOCAL_ICON="${HOME}/.local/share/icons/hicolor/scalable/apps/${APP_ID}.svg"

printf '[PinguinDrive] Entferne lokale Benutzerinstallation...\n'
rm -rf "${APP_DIR}"
rm -f "${LOCAL_BIN}" "${LOCAL_DESKTOP}" "${LOCAL_ICON}"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

printf '[PinguinDrive] Deinstallation abgeschlossen.\n'
