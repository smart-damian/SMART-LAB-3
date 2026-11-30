from types import SimpleNamespace

import pytest

from intelligence.integration import IntelligenceResult
from intelligence.diagnostics import build_intelligence_diagnostics


def make_result(*, confirmation=None):
    regime = SimpleNamespace(
        regime=SimpleNamespace(value="RANGING"),
        reason="ADX remains below the trend threshold",
    )
    structure = SimpleNamespace(
        direction="NEUTRAL",
        swings=(object(), object()),
        events=(),
        latest_event=None,
        reason="Two confirmed swings; no structure break",
    )
    liquidity = SimpleNamespace(
        pools=(),
        sweeps=(),
        reason="No qualifying liquidity pools",
    )
    return IntelligenceResult(
        regime=regime,
        structure=structure,
        liquidity=liquidity,
        confirmation=confirmation,
        requested_direction=None if confirmation is None else confirmation.direction,
        observations=(),
    )


def test_reports_layer_coverage_without_inventing_confirmation():
    report = build_intelligence_diagnostics(make_result())

    assert [item.layer for item in report.layers] == [
        "regime", "structure", "liquidity", "confirmation"
    ]
    assert report.layers[0].status == "AVAILABLE"
    assert report.layers[1].status == "NO_EVENT"
    assert report.layers[2].status == "NO_EVENT"
    assert report.layers[3].status == "NOT_REQUESTED"
    assert report.evaluated_layers == ("regime", "structure", "liquidity")
    assert report.not_requested_layers == ("confirmation",)


def test_reports_confirmed_and_unconfirmed_confirmation_separately():
    confirmed = SimpleNamespace(
        direction="BULLISH",
        confirmed=True,
        score=1.0,
        evidence=("directional_candle_strength", "momentum"),
        reason="Evidence passed",
    )
    report = build_intelligence_diagnostics(make_result(confirmation=confirmed))
    assert report.layers[-1].status == "CONFIRMED"
    assert "requested_direction=BULLISH" in report.layers[-1].evidence

    unconfirmed = SimpleNamespace(
        direction="BEARISH",
        confirmed=False,
        score=0.5,
        evidence=("momentum",),
        reason="Evidence did not pass",
    )
    report = build_intelligence_diagnostics(make_result(confirmation=unconfirmed))
    assert report.layers[-1].status == "EVALUATED_NOT_CONFIRMED"


def test_reports_pool_and_sweep_counts():
    result = make_result()
    liquidity = SimpleNamespace(
        pools=(object(), object()),
        sweeps=(object(),),
        reason="Two pools and one sweep",
    )
    result = IntelligenceResult(
        regime=result.regime,
        structure=result.structure,
        liquidity=liquidity,
        confirmation=None,
        requested_direction=None,
        observations=(),
    )

    report = build_intelligence_diagnostics(result)
    assert report.layers[2].status == "AVAILABLE"
    assert report.layers[2].evidence == ("pools=2", "sweeps=1")


def test_report_does_not_expose_aggregate_score_or_recommendation():
    report = build_intelligence_diagnostics(make_result())

    assert not hasattr(report, "score")
    assert not hasattr(report, "recommendation")
    assert len(report.observations) == 4


def test_rejects_non_integration_result():
    with pytest.raises(ValueError, match="IntelligenceResult"):
        build_intelligence_diagnostics({})
