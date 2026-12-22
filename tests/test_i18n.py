"""Tests for bilingual i18n parity and translation helpers."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from pinguin_drive.i18n import (
    LOCALES_DIR,
    available_languages,
    available_languages_detailed,
    get_language,
    set_language,
    t,
)

PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)(?::[^}]+)?\}")


class TestI18n(unittest.TestCase):
    def test_de_and_en_key_and_placeholder_parity(self) -> None:
        de_data = json.loads((LOCALES_DIR / "de.json").read_text(encoding="utf-8"))
        en_data = json.loads((LOCALES_DIR / "en.json").read_text(encoding="utf-8"))

        de_keys = {k for k in de_data if not k.startswith("_")}
        en_keys = {k for k in en_data if not k.startswith("_")}
        self.assertEqual(de_keys, en_keys)

        for key in sorted(de_keys):
            de_ph = set(PLACEHOLDER_RE.findall(de_data[key]))
            en_ph = set(PLACEHOLDER_RE.findall(en_data[key]))
            self.assertEqual(de_ph, en_ph, f"Placeholder mismatch for key '{key}'")

    def test_language_discovery_and_switching(self) -> None:
        langs = available_languages()
        self.assertIn("de", langs)
        self.assertIn("en", langs)

        detailed = available_languages_detailed()
        codes = {c for c, _, _ in detailed}
        self.assertEqual(codes, {"de", "en"})

        set_language("de")
        self.assertEqual(get_language(), "de")
        self.assertIn("Boot-Stick", t("nav.boot_stick"))

        set_language("en")
        self.assertEqual(get_language(), "en")
        self.assertIn("Boot Stick", t("nav.boot_stick"))


if __name__ == "__main__":
    unittest.main()
