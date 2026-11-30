"""Structured, analysis-only diagnostics for consolidated intelligence results.

This module reports what each engine evaluated and found. It does not rank
markets, resolve disagreements, infer direction, or create trade signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from intelligence.integration import IntelligenceResult

DiagnosticStatus = Literal[
    "AVAILABLE",
    "NO_EVENT",
    "NOT_REQUESTED",
    "EVALUATED_NOT_CONFIRMED",
    "CONFIRMED",
]


@dataclass(frozen=True)
class LayerDiagnostic:
    """A concise diagnostic record for one intelligence layer."""

    layer: str
    status: DiagnosticStatus
    summary: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class IntelligenceDiagnosticReport:
    """Structured coverage and findings; deliberately contains no aggregate score."""

    layers: tuple[LayerDiagnostic, ...]
    evaluated_layers: tuple[str, ...]
    not_requested_layers: tuple[str, ...]
    observations: tuple[str, ...]


def build_intelligence_diagnostics(
    result: IntelligenceResult,
) -> IntelligenceDiagnosticReport:
    """Describe the contents and coverage of an IntelligenceResult.

    The function only inspects an existing result. It does not rerun engines
    or interpret opposing evidence as a recommendation.
    """
    if not isinstance(result, IntelligenceResult):
        raise ValueError("result must be an IntelligenceResult")

    regime = result.regime
    structure = result.structure
    liquidity = result.liquidity
    confirmation = result.confirmation

    regime_name = regime.regime.value
    regime_diagnostic = LayerDiagnostic(
        layer="regime",
        status="AVAILABLE",
        summary=f"{regime_name}: {regime.reason}",
        evidence=(f"regime={regime_name}",),
    )

    structure_status: DiagnosticStatus = (
        "AVAILABLE" if structure.latest_event is not None else "NO_EVENT"
    )
    structure_evidence = (
        f"confirmed_swings={len(structure.swings)}",
        f"structure_events={len(structure.events)}",
        f"direction={structure.direction}",
    )
    structure_diagnostic = LayerDiagnostic(
        layer="structure",
        status=structure_status,
        summary=structure.reason,
        evidence=structure_evidence,
    )

    liquidity_status: DiagnosticStatus = (
        "AVAILABLE" if liquidity.pools or liquidity.sweeps else "NO_EVENT"
    )
    liquidity_evidence = (
        f"pools={len(liquidity.pools)}",
        f"sweeps={len(liquidity.sweeps)}",
    )
    liquidity_diagnostic = LayerDiagnostic(
        layer="liquidity",
        status=liquidity_status,
        summary=liquidity.reason,
        evidence=liquidity_evidence,
    )

    if confirmation is None:
        confirmation_diagnostic = LayerDiagnostic(
            layer="confirmation",
            status="NOT_REQUESTED",
            summary="Confirmation was not evaluated because no direction was supplied.",
            evidence=(),
        )
    else:
        confirmation_status: DiagnosticStatus = (
            "CONFIRMED" if confirmation.confirmed else "EVALUATED_NOT_CONFIRMED"
        )
        confirmation_diagnostic = LayerDiagnostic(
            layer="confirmation",
            status=confirmation_status,
            summary=confirmation.reason,
            evidence=(
                f"requested_direction={confirmation.direction}",
                f"score={confirmation.score:.4f}",
                *tuple(confirmation.evidence),
            ),
        )

    layers = (
        regime_diagnostic,
        structure_diagnostic,
        liquidity_diagnostic,
        confirmation_diagnostic,
    )
    evaluated = tuple(
        item.layer for item in layers if item.status != "NOT_REQUESTED"
    )
    not_requested = tuple(
        item.layer for item in layers if item.status == "NOT_REQUESTED"
    )
    observations = tuple(
        f"{item.layer} [{item.status}]: {item.summary}" for item in layers
    )
    return IntelligenceDiagnosticReport(
        layers=layers,
        evaluated_layers=evaluated,
        not_requested_layers=not_requested,
        observations=observations,
    )
