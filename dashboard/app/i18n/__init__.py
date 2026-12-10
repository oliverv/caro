"""
Internationalization (i18n) support for Carolina Dashboard.

Provides Spanish (es) and English (en) localization across the application.
"""

from typing import Dict, Literal
import json
from pathlib import Path

Language = Literal["es", "en"]
SUPPORTED_LANGUAGES = ["es", "en"]
DEFAULT_LANGUAGE = "es"

# Load translations
_i18n_dir = Path(__file__).parent
_translations: Dict[Language, Dict[str, str]] = {}

for lang in SUPPORTED_LANGUAGES:
    lang_file = _i18n_dir / f"{lang}.json"
    if lang_file.exists():
        with open(lang_file, encoding="utf-8") as f:
            _translations[lang] = json.load(f)
    else:
        _translations[lang] = {}


def t(key: str, lang: Language = DEFAULT_LANGUAGE, **kwargs) -> str:
    """
    Translate a key to the specified language.
    
    Args:
        key: Translation key (e.g., "nav.memories", "button.save")
        lang: Language code ("es" or "en")
        **kwargs: Variables to interpolate in the translation string
    
    Returns:
        Translated string, or key itself if translation not found
    """
    if lang not in _translations:
        lang = DEFAULT_LANGUAGE
    
    translation = _translations[lang].get(key, key)
    
    # Simple string interpolation
    for k, v in kwargs.items():
        translation = translation.replace(f"{{{{{k}}}}}", str(v))
    
    return translation


def get_all_translations(lang: Language = DEFAULT_LANGUAGE) -> Dict[str, str]:
    """Get all translations for a language."""
    return _translations.get(lang, {})
