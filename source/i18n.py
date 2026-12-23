"""Exact bilingual UI catalog. Measurement field names and values are never translated."""
import json
import sys
from pathlib import Path
_language = 'en'
_catalog = json.loads((Path(__file__).parent / 'translations.json').read_text(encoding='utf-8'))
def set_language(language):
    global _language
    _language = language if language in ('en','zh_CN') else 'en'
def display_text(zh, en, *, keep_period=False):
    if _language == 'en':
        return en
    return zh if keep_period else zh.removesuffix('。')

def tr(message, *, keep_period=False):
    return display_text(message, _catalog.get(message, message), keep_period=keep_period)
