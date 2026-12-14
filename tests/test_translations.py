"""strings.json, en.json and de.json must stay in step (hassfest checks the keys)."""
from __future__ import annotations

import json
import re
import unittest

import helpers

PKG = helpers.PKG_DIR


def load(path):
    return json.loads((PKG / path).read_text(encoding="utf-8"))


def leaves(obj, prefix=()):
    for key, value in obj.items():
        if isinstance(value, dict):
            yield from leaves(value, prefix + (key,))
        else:
            yield prefix + (key,), value


def placeholders(text: str) -> list[str]:
    return sorted(re.findall(r"\{[^}]*\}", text))


class TranslationTests(unittest.TestCase):
    def test_english_files_are_identical(self) -> None:
        self.assertEqual(load("strings.json"), load("translations/en.json"))

    def test_german_has_the_same_keys_and_placeholders(self) -> None:
        en = dict(leaves(load("translations/en.json")))
        de = dict(leaves(load("translations/de.json")))
        self.assertEqual(set(en), set(de))
        for key, text in en.items():
            self.assertTrue(de[key].strip(), key)
            self.assertEqual(placeholders(text), placeholders(de[key]), key)

    def test_service_translations_exist_for_every_service(self) -> None:
        services = re.findall(r"^([a-z_]+):\s*$", (PKG / "services.yaml").read_text(encoding="utf-8"), re.MULTILINE)
        for lang in ("en", "de"):
            translated = load(f"translations/{lang}.json")["services"]
            self.assertEqual(set(services), set(translated), lang)


if __name__ == "__main__":
    unittest.main()
