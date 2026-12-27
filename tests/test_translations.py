"""Tests for the translations."""

import json
from pathlib import Path
import re
from typing import Any

import pytest

TRANSLATIONS = Path(__file__).parent.parent / "custom_components/chefbbq/translations"
LANGUAGES = sorted(path.stem for path in TRANSLATIONS.glob("*.json"))


def _texts(language: str) -> dict[str, str]:
    """Return all texts with their path."""

    def _flatten(value: Any, path: str) -> dict[str, str]:
        if isinstance(value, str):
            return {path: value}
        return {
            key: text
            for name, child in value.items()
            for key, text in _flatten(child, f"{path}.{name}").items()
        }

    content = (TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8")
    return _flatten(json.loads(content), "")


@pytest.mark.parametrize("language", LANGUAGES)
def test_translation_is_complete(language: str) -> None:
    """Test no text is missing or empty, and the placeholders are the same."""
    english, texts = _texts("en"), _texts(language)
    assert texts.keys() == english.keys()
    assert all(text.strip() for text in texts.values())
    for path, text in texts.items():
        placeholders = sorted(re.findall(r"{\w+}", text))
        assert placeholders == sorted(re.findall(r"{\w+}", english[path])), path


@pytest.mark.parametrize("language", LANGUAGES)
def test_entity_names_are_unique(language: str) -> None:
    """Test two entities of a platform never share a name."""
    names = [
        (path.split(".")[2], text)
        for path, text in _texts(language).items()
        if path.startswith(".entity.") and path.endswith(".name")
    ]
    assert len(names) == len(set(names))
