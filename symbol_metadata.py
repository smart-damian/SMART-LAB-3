"""Read display aliases and explicitly unsupported instruments from symbols.txt.

Active lines remain Yahoo Finance tickers. The first bracketed comment alias is
the preferred conventional broker/market ticker shown in notifications.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class UnsupportedSymbol:
    ticker: str
    description: str


@dataclass
class SymbolMetadata:
    aliases: dict[str, str] = field(default_factory=dict)
    unsupported: list[UnsupportedSymbol] = field(default_factory=list)


_ALIAS_RE = re.compile(r"\[([^\]]+)\]")


def load_symbol_metadata(path: Path) -> SymbolMetadata:
    """Load aliases from inline comments and unsupported declarations.

    Unsupported declaration format:
        # UNSUPPORTED: BROKER_TICKER | Human-readable description
    """
    metadata = SymbolMetadata()
    if not path.exists():
        return metadata

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# UNSUPPORTED:"):
            declaration = line.split(":", 1)[1].strip()
            parts = [part.strip() for part in declaration.split("|", 1)]
            if parts and parts[0]:
                metadata.unsupported.append(UnsupportedSymbol(
                    ticker=parts[0].strip("[]"),
                    description=parts[1] if len(parts) > 1 else "No Yahoo Finance ticker",
                ))
            continue
        if line.startswith("#"):
            continue

        symbol, separator, comment = raw_line.partition("#")
        symbol = symbol.strip()
        if not symbol or not separator:
            continue
        aliases = _ALIAS_RE.findall(comment)
        if aliases:
            metadata.aliases[symbol] = aliases[0]

    return metadata


def display_symbol(symbol: str, aliases: dict[str, str] | None = None) -> str:
    """Return Yahoo ticker followed by its conventional ticker when different."""
    alias = (aliases or {}).get(symbol)
    if not alias or alias == symbol:
        return symbol
    return f"{symbol} [{alias}]"
