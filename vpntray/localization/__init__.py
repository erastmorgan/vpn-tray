# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Russian source strings and their English translations for the shared UI."""
from .en import EN

_language = "ru"


def set_language(language: str) -> None:
    global _language
    _language = "ru" if language.lower().startswith("ru") else "en"


def tr(message: str, **values) -> str:
    text = EN.get(message, message) if _language == "en" else message
    return text.format(**values) if values else text
