from datetime import datetime, timezone

from alerts import Alert, Confluence
from levels import SymbolLevels
from scan_tf import (
    SkippedSymbols,
    build_alert_message,
    build_confluence_message,
    build_data_quality_report,
)
from timeframes import get_timeframe


def test_level_telegram_message_shows_yahoo_and_market_symbols():
    alert = Alert("GC=F", "BUY", 2050.0, 2049.0, 1.0, 2.0, 0.5)
    message = build_alert_message(
        get_timeframe("1h"),
        [alert],
        2.0,
        datetime(2026, 12, 6, tzinfo=timezone.utc),
        {"GC=F": "XAUUSDm"},
    )

    assert "GC=F [XAUUSDm]" in message
    assert "BUY" in message


def test_confluence_message_shows_market_alias():
    confluence = Confluence("BTC-USD", "BUY", 90000.0, {"5m": 0.8, "15m": 1.1})
    message = build_confluence_message(
        [confluence], 2.0, aliases={"BTC-USD": "BTCUSDTm"}
    )

    assert "BTC-USD [BTCUSDTm]" in message
    assert "2 agree" in message


def test_data_quality_report_distinguishes_usable_skipped_and_unsupported():
    skipped = SkippedSymbols()
    skipped.append("ALI=F")
    skipped.reasons["ALI=F"] = "need at least 101 candles, got 42"
    results = [SymbolLevels("GC=F", 2100.0, 2000.0, 2050.0, 150)]
    unsupported = [type("Unsupported", (), {
        "ticker": "ANTm", "description": "Anthropic PBC"
    })()]

    report = build_data_quality_report(
        ["GC=F", "ALI=F"], results, skipped, unsupported
    )

    assert "2 configured | 1 usable | 1 skipped | 1 unsupported" in report
    assert "SKIPPED ALI=F: need at least 101 candles, got 42" in report
    assert "UNSUPPORTED ANTm: Anthropic PBC" in report
