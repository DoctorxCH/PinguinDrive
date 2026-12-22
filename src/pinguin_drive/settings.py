"""Lightweight persistent user settings (language preference) for Linux & Windows."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional


def get_config_dir() -> Path:
    """Return platform-appropriate config directory for PinguinDrive."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / "PinguinDrive"
        return Path.home() / "AppData" / "Roaming" / "PinguinDrive"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "pinguin-drive"
    return Path.home() / ".config" / "pinguin-drive"


def get_settings_path() -> Path:
    return get_config_dir() / "settings.json"


def load_settings() -> Dict[str, Any]:
    path = get_settings_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings(updates: Dict[str, Any]) -> None:
    path = get_settings_path()
    current = load_settings()
    current.update(updates)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def load_saved_language() -> Optional[str]:
    val = load_settings().get("language")
    return str(val).strip().lower() if val else None


def save_language(code: str) -> None:
    save_settings({"language": code.strip().lower()})
