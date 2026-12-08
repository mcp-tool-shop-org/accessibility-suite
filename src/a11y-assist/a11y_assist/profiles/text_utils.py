"""Shared text normalization helpers for accessibility profiles."""

from __future__ import annotations

import re

# Matches innermost balanced (...) or [...] spans (re-applied to strip nested pairs)
_INNER_PAREN_RE = re.compile(r"\s*[\(\[][^\(\)\[\]]*[\)\]]\s*")
_STRAY_BRACKET_RE = re.compile(r"[\(\)\[\]]")
_MULTI_SPACE_RE = re.compile(r"\s+")


def remove_parentheticals(text: str) -> str:
    """Remove parenthetical (...) and [...] content, including nested or stray brackets."""
    prev = None
    result = text
    while prev != result:
        prev = result
        result = _INNER_PAREN_RE.sub(" ", result)
    result = _STRAY_BRACKET_RE.sub(" ", result)
    result = _MULTI_SPACE_RE.sub(" ", result).strip()
    if result:
        return result
    # If the entire text was inside parentheses, keep its inner words without brackets.
    fallback = _MULTI_SPACE_RE.sub(" ", _STRAY_BRACKET_RE.sub(" ", text)).strip()
    return fallback
