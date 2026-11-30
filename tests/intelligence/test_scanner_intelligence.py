from types import SimpleNamespace

from intelligence.diagnostics import (
    IntelligenceDiagnosticReport,
    LayerDiagnostic,
)
from scan_tf import _confirmation_direction, build_intelligence_report


def test_confirmation_direction_uses_one_existing_buy_candidate():
    assert _confirmation_direction([SimpleNamespace(signal="BUY")]) == "BULLISH"


def test_confirmation_direction_uses_one_existing_sell_candidate():
    assert _confirmation_direction([SimpleNamespace(signal="SELL")]) == "BEARISH"


def test_confirmation_direction_is_not_guessed_without_one_clear_candidate():
    assert _confirmation_direction([]) is None
    assert _confirmation_direction([
        SimpleNamespace(signal="BUY"),
        SimpleNamespace(signal="SELL"),
    ]) is None


def test_scanner_report_displays_all_four_intelligence_layers():
    layers = (
        LayerDiagnostic("regime", "AVAILABLE", "TRENDING_UP", ("regime=TRENDING_UP",)),
        LayerDiagnostic("structure", "NO_EVENT", "No recent structure event", ()),
        LayerDiagnostic("liquidity", "AVAILABLE", "1 pool, 1 sweep", ()),
        LayerDiagnostic("confirmation", "NOT_REQUESTED", "No direction supplied", ()),
    )
    report = IntelligenceDiagnosticReport(
        layers=layers,
        evaluated_layers=("regime", "structure", "liquidity"),
        not_requested_layers=("confirmation",),
        observations=(),
    )

    output = build_intelligence_report({"BTC-USD": report})

    assert "BTC-USD:" in output
    assert "REGIME" in output
    assert "STRUCTURE" in output
    assert "LIQUIDITY" in output
    assert "CONFIRMATION" in output
    assert "NOT_REQUESTED" in output
    assert "does not change alerts" in output


def test_scanner_report_explains_unavailable_intelligence_without_hiding_symbol():
    output = build_intelligence_report(
        {"BTC-USD": None},
        {"BTC-USD": "not enough completed candles"},
    )

    assert "BTC-USD: UNAVAILABLE" in output
    assert "not enough completed candles" in output
