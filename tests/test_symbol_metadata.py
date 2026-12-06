from pathlib import Path

from symbol_metadata import display_symbol, load_symbol_metadata


def test_loads_first_market_alias_and_keeps_yahoo_symbol(tmp_path: Path):
    symbols = tmp_path / "symbols.txt"
    symbols.write_text("GC=F  # [XAUUSDm], [XAUUSD247m], gold\nEURUSD=X  # [EURUSDm]\n")

    metadata = load_symbol_metadata(symbols)

    assert metadata.aliases == {"GC=F": "XAUUSDm", "EURUSD=X": "EURUSDm"}
    assert display_symbol("GC=F", metadata.aliases) == "GC=F [XAUUSDm]"
    assert display_symbol("BTC-USD", metadata.aliases) == "BTC-USD"


def test_reads_explicit_unsupported_instruments(tmp_path: Path):
    symbols = tmp_path / "symbols.txt"
    symbols.write_text(
        "# UNSUPPORTED: ANTm | Anthropic PBC\n"
        "# UNSUPPORTED: SPCXm | SpaceX\n"
    )

    metadata = load_symbol_metadata(symbols)

    assert [(item.ticker, item.description) for item in metadata.unsupported] == [
        ("ANTm", "Anthropic PBC"),
        ("SPCXm", "SpaceX"),
    ]


def test_missing_symbols_file_returns_empty_metadata(tmp_path: Path):
    metadata = load_symbol_metadata(tmp_path / "missing.txt")
    assert metadata.aliases == {}
    assert metadata.unsupported == []
