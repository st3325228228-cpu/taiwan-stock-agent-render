"""Taiwan ticker validation and normalization (domain rules, no I/O)."""

from __future__ import annotations

import re

_SYMBOL_PATTERN = re.compile(r"^[0-9A-Z]{2,10}(\.(TW|TWO))?$")


def validate_symbol(symbol: str) -> str:
    """Reject anything that is not a plausible Taiwan ticker before it reaches the provider."""
    value = symbol.strip().upper()
    if not value:
        raise ValueError("股票代號不可為空")
    if not _SYMBOL_PATTERN.match(value):
        raise ValueError(
            f"股票代號格式不正確：{symbol}；範例：2330、6488.TWO、2330.TW"
        )
    return value


def normalize_tw_symbol(symbol: str) -> str:
    """Normalize a Taiwan listed/OTC code to a Yahoo-style symbol."""
    value = validate_symbol(symbol)
    if value.isdigit():
        return f"{value}.TW"
    return value
