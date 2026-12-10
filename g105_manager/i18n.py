"""Lightweight runtime translation layer (Deutsch / English) for GUI, tray, messages & G15/G510 LCD.

Usage:
    from .i18n import tr
    label = tr("Profil wechseln")                    # -> "Switch profile" when English is active
    msg = tr("Makro auf {key} gespeichert", key="G1")  # str.format() placeholders

The German source text is used as the lookup key, so the program stays fully readable and
automatically falls back to German if an English entry is missing.
English dictionaries live in separate modules (i18n_en_*.py) and are merged at import time.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict

LANG_AUTO = "auto"
LANG_DE = "de"
LANG_EN = "en"
VALID_LANGUAGES = (LANG_AUTO, LANG_DE, LANG_EN)

LANGUAGE_NAMES = {
    LANG_AUTO: "Automatisch (System) / Automatic (system)",
    LANG_DE: "Deutsch",
    LANG_EN: "English",
}

_lock = threading.Lock()
_active_lang: str = LANG_DE
_EN: Dict[str, str] = {}


def _load_dictionaries() -> None:
    """Merge all English dictionary modules (missing modules are silently skipped)."""
    merged: Dict[str, str] = {}
    for mod_name in ("i18n_en_core", "i18n_en_lcd", "i18n_en_gui"):
        try:
            mod = __import__(f"{__package__}.{mod_name}", fromlist=["EN"])
            data = getattr(mod, "EN", {})
            if isinstance(data, dict):
                merged.update({str(k): str(v) for k, v in data.items()})
        except ImportError:
            continue
    _EN.clear()
    _EN.update(merged)


def detect_system_language() -> str:
    """Return 'de' for German system locales, otherwise 'en'."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        val = os.environ.get(var, "").strip().lower()
        if val and val not in ("c", "posix", "c.utf-8"):
            return LANG_DE if val.startswith("de") else LANG_EN
    return LANG_DE


def resolve_language(setting: str) -> str:
    if setting == LANG_EN:
        return LANG_EN
    if setting == LANG_DE:
        return LANG_DE
    return detect_system_language()


def set_language(setting: str) -> str:
    """Activate a language ('auto', 'de', 'en'). Returns the resolved language ('de'/'en')."""
    global _active_lang
    resolved = resolve_language(setting if setting in VALID_LANGUAGES else LANG_AUTO)
    with _lock:
        _active_lang = resolved
        if resolved == LANG_EN and not _EN:
            _load_dictionaries()
    return resolved


def get_language() -> str:
    """Return the currently active resolved language ('de' or 'en')."""
    return _active_lang


def is_english() -> bool:
    return _active_lang == LANG_EN


def tr(text: str, **kwargs: Any) -> str:
    """Translate German source text into the active language and apply str.format(**kwargs)."""
    out = text
    if _active_lang == LANG_EN:
        out = _EN.get(text, text)
    if kwargs:
        try:
            return out.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError, ValueError):
                return out
    return out


def missing_translations(texts: list[str]) -> list[str]:
    """Helper for tests: return texts without an English translation."""
    if not _EN:
        _load_dictionaries()
    return [t for t in texts if t not in _EN]
