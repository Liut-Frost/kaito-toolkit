"""Analytical symbol derivation. The broker symbol is never rewritten."""

from __future__ import annotations

import re

# Same separator and compact-suffix rules as the journal normalizer.
# The input string is not returned in a mutated form for storage.
_BROKER_SUFFIX_WITH_SEPARATOR = re.compile(
    r"^(?P<base>[A-Z0-9]{6,8})[._-](?P<suffix>[A-Z0-9]+)$"
)
_VALID_SYMBOL_LENGTHS = {6, 7, 8}
_COMPACT_BROKER_SUFFIXES = {"m"}


def analytical_symbol(broker_symbol: str) -> str:
    """Return the analytical name for a broker symbol.

    Separator suffixes such as .s are removed from the analytical name.
    A compact trailing m on a 7-character uppercase symbol is removed.
    Any other symbol is uppercased for the analytical name only.
    """
    if broker_symbol is None:
        raise ValueError("broker_symbol is required")
    original = str(broker_symbol).strip()
    if not original:
        raise ValueError("broker_symbol is empty")
    upper_symbol = original.upper()
    match = _BROKER_SUFFIX_WITH_SEPARATOR.fullmatch(upper_symbol)
    if match and len(match.group("base")) in _VALID_SYMBOL_LENGTHS:
        return match.group("base")
    if (
        len(original) == 7
        and original[:6].isalnum()
        and original[:6].isupper()
        and original[6:] in _COMPACT_BROKER_SUFFIXES
        and len(original[:6]) in _VALID_SYMBOL_LENGTHS
    ):
        return original[:6]
    return upper_symbol
