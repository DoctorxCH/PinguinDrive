"""Extensible JSON-based internationalization (i18n) helper for Linux & Windows.

Contributors can add a new language by placing a `<lang>.json` file inside
`src/pinguin_drive/locales/` with `"_language_name"` and `"_flag"` metadata keys.
"""

from __future__ import annotations

import json
import locale
import os
import sys
from pathlib import Path
from typing import Dict, List, Tuple


def _resolve_locales_dir() -> Path:
    """Resolve locales directory both from source tree and PyInstaller bundle."""
    base = Path(__file__).resolve().parent
    candidate = base / "locales"
    if candidate.is_dir():
        return candidate
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "pinguin_drive" / "locales"
        if bundled.is_dir():
            return bundled
    return candidate


LOCALES_DIR = _resolve_locales_dir()

_translations: Dict[str, Dict[str, str]] = {}
_language_names: Dict[str, str] = {}
_language_flags: Dict[str, str] = {}
_current_lang: str = "en"


def _load_locales() -> None:
    _translations.clear()
    _language_names.clear()
    _language_flags.clear()
    locales_dir = _resolve_locales_dir()
    if not locales_dir.is_dir():
        return
    for json_file in sorted(locales_dir.glob("*.json")):
        code = json_file.stem.lower()
        try:
            with json_file.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            continue
        if isinstance(data, dict):
            _language_names[code] = str(data.get("_language_name", code.upper()))
            _language_flags[code] = str(data.get("_flag", "🌐"))
            _translations[code] = {
                str(k): str(v) for k, v in data.items() if not str(k).startswith("_")
            }


def reload_locales() -> None:
    """Reload locale files from disk."""
    _load_locales()


def available_languages() -> Dict[str, str]:
    """Return mapping of language code -> human-readable native language name."""
    if not _translations:
        _load_locales()
    return dict(_language_names)


def available_languages_detailed() -> List[Tuple[str, str, str]]:
    """Return list of (code, flag_emoji, native_name) tuples."""
    if not _translations:
        _load_locales()
    return [
        (code, _language_flags.get(code, "🌐"), _language_names.get(code, code.upper()))
        for code in sorted(_language_names)
    ]


def get_language_flag(code: str | None = None) -> str:
    """Return flag emoji for the given or active language code."""
    if not _translations:
        _load_locales()
    target = (code or _current_lang).lower()
    return _language_flags.get(target, "🌐")


def detect_system_language() -> str:
    """Detect preferred language from POSIX env vars or Windows locale."""
    if not _translations:
        _load_locales()
    for env_key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        raw = os.environ.get(env_key, "").strip()
        if not raw:
            continue
        for part in raw.split(":"):
            code = part.split(".")[0].split("@")[0].split("_")[0].lower()
            if code in _translations:
                return code
    try:
        loc_lang = locale.getlocale()[0] or ""
        if loc_lang:
            code = loc_lang.split("_")[0].split("-")[0].lower()
            if code in _translations:
                return code
            if loc_lang.lower().startswith("german"):
                if "de" in _translations:
                    return "de"
    except Exception:
        pass
    return "en" if "en" in _translations else next(iter(_translations), "en")


def get_language() -> str:
    """Return the active language code."""
    return _current_lang


def set_language(code: str | None = None) -> str:
    """Set active language code (or auto-detect when None). Returns active code."""
    global _current_lang
    if not _translations:
        _load_locales()
    if code is None:
        _current_lang = detect_system_language()
        return _current_lang
    norm = code.split(".")[0].split("_")[0].lower()
    if norm in _translations:
        _current_lang = norm
    elif "en" in _translations:
        _current_lang = "en"
    return _current_lang


def t(key: str, **kwargs: object) -> str:
    """Translate `key` using the active language with English fallback."""
    if not _translations:
        _load_locales()
    text = (
        _translations.get(_current_lang, {}).get(key)
        or _translations.get("en", {}).get(key)
        or key
    )
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


_load_locales()
set_language(None)
