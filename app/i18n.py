"""Tiny translation layer. English is the source text in the code; lang/<code>.json maps it to other languages.

Language: config "lang" = "auto" (the Claude app's language, else Windows'; German -> de, else en), "en" or "de".
"""
import ctypes
import json
import os

import common

_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang")
_cache = {}
_lang = None


def _system_lang():
    try:  # like Hotswitch: follow the Claude app's language first
        import sessions
        loc = sessions.app_locale().lower()
        if loc:
            return "de" if loc.startswith("de") else "en"
    except Exception:
        pass
    try:
        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return "de" if primary == 0x07 else "en"
    except Exception:
        return "en"


def lang():
    global _lang
    if _lang is None:
        choice = str(common.load_config().get("lang", "auto")).lower()
        _lang = choice if choice in available() else _system_lang()
    return _lang


def reset():
    """Call after the config changed."""
    global _lang
    _lang = None


def available():
    langs = ["en"]
    try:
        langs += [f[:-5] for f in os.listdir(_DIR) if f.endswith(".json")]
    except OSError:
        pass
    return langs


def _table(code):
    if code not in _cache:
        try:
            with open(os.path.join(_DIR, f"{code}.json"), encoding="utf-8") as f:
                _cache[code] = json.load(f)
        except (OSError, ValueError):
            _cache[code] = {}
    return _cache[code]


def t(text, **kw):
    code = lang()
    out = text if code == "en" else _table(code).get(text, text)
    return out.format(**kw) if kw else out
