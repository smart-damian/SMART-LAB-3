#!/usr/bin/env python3
"""Multi-timeframe scan: one timeframe per run; Telegram only on NEW alerts.

Usage:
    python scan_tf.py 1h                  # scan, print, alert Telegram if there is something new
    python scan_tf.py 4h --no-telegram    # dry run: print only, nothing sent, nothing remembered
    python scan_tf.py 15m --atr-mult 3    # alert within 3 ATR instead of 2

Two alerts (rules live in alerts.py):
    ALERT 1 (LEVEL)           SELL near the high, BUY near the low, on this timeframe
    ALERT 2 (MULTI-TIMEFRAME) same symbol + same signal on at least `min_agree` of the watched
                              timeframes (the ALERT2 setting in timeframes.py); the message lists
                              which timeframes agree. Evaluated by the fastest watched timeframe.

Design: GitHub Actions starts this script once per schedule tick with ONE
timeframe. The run is: fetch -> calculate -> apply the configured SMA trend gate
to BUY/SELL candidates -> print intelligence analysis -> decide -> send -> remember.
Intelligence output is informational; the SMA gate is the only new signal rule.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pandas as pd

from alerts import (ATR_MULT, ATR_PERIOD, Alert, Confluence, compute_atr,
                    find_alerts, plan_alerts)
from fetcher import FetchError, extract_symbol, fetch_ohlc
from levels import SymbolLevels, analyze
from main import DEFAULT_SYMBOLS, fmt, load_symbols
from notifier import NotifyError, send_telegram
from state import load_state, save_state, state_path
from timeframes import ALERT2, TIMEFRAMES, Alert2Setting, Timeframe, get_timeframe, resample_ohlc
from intelligence.regime import RegimeConfig, RegimeResult, classify_regime
from intelligence.integration import IntelligenceConfig, analyze_market_intelligence
from intelligence.diagnostics import IntelligenceDiagnosticReport, build_intelligence_diagnostics
from signal_filter import SMAFilterConfig, SMATrend, calculate_sma_trend, filter_alerts_by_sma
from symbol_metadata import display_symbol, load_symbol_metadata

def load_alert_settings(path: str | Path) -> dict[str, bool]:
    """Load independent Telegram alert switches; both default to enabled."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid alert config JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("alert config must be a JSON object")
    allowed = {"alert1_enabled", "alert2_enabled"}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"unknown alert config key(s): {', '.join(sorted(unknown))}")
    settings = {"alert1_enabled": True, "alert2_enabled": True}
    for key, value in data.items():
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        settings[key] = value
    return settings


class SkippedSymbols(list):
    """List-compatible skipped-symbol collection with per-symbol failure reasons."""

    def __init__(self):
        super().__init__()
        self.reasons: dict[str, str] = {}


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_STATE_DIR = BASE_DIR / "state"
DEFAULT_REGIME_CONFIG = BASE_DIR / "config" / "market_regime.json"
DEFAULT_INTELLIGENCE_CONFIG = BASE_DIR / "config" / "intelligence.json"
DEFAULT_MA_CONFIG = BASE_DIR / "config" / "ma.json"
DEFAULT_ALERT_CONFIG = BASE_DIR / "config" / "alerts.json"


def drop_forming_candle(df, tf: Timeframe, now: datetime | None = None):
    """Return candles known to be complete at the supplied time."""
    if df.empty:
        return df
    current = pd.Timestamp(now or datetime.now(timezone.utc))
    last = pd.Timestamp(df.index[-1])
    if tf.minutes >= 1440:
        # A daily bar dated today may still be updating on its exchange.
        return df.iloc[:-1] if last.date() >= current.date() else df
    if last.tzinfo is None:
        last = last.tz_localize("UTC")
    if current.tzinfo is None:
        current = current.tz_localize("UTC")
    else:
        current = current.tz_convert(last.tzinfo)
    return df.iloc[:-1] if last + pd.Timedelta(minutes=tf.minutes) > current else df


def _confirmation_direction(alerts: list[Alert]) -> str | None:
    """Return a direction only when the existing scanner has one unambiguous candidate."""
    signals = {alert.signal for alert in alerts}
    if signals == {"BUY"}:
        return "BULLISH"
    if signals == {"SELL"}:
        return "BEARISH"
    return None


def _run_scan(
    tf: Timeframe,
    symbols: list[str],
    atr_period: int = ATR_PERIOD,
    fetch: Callable = fetch_ohlc,
    regime_config: RegimeConfig | None = None,
    now: datetime | None = None,
    intelligence_config: IntelligenceConfig | None = None,
    atr_mult: float = ATR_MULT,
    signal_config: SMAFilterConfig | None = None,
):
    """Shared scan; optional intelligence analyses only completed candles."""
    raw = fetch(symbols, period=tf.period, interval=tf.interval)
    results: list[SymbolLevels] = []
    atrs: dict[str, float] = {}
    skipped: list[str] = SkippedSymbols()
    regimes: dict[str, RegimeResult | None] = {}
    regime_errors: dict[str, str] = {}
    intelligence_reports: dict[str, IntelligenceDiagnosticReport | None] = {}
    intelligence_errors: dict[str, str] = {}
    sma_trends: dict[str, SMATrend | None] = {}

    for symbol in symbols:
        df = extract_symbol(raw, symbol)
        try:
            if df is None:
                raise ValueError("no data")
            if tf.resample_to:
                df = resample_ohlc(df, tf.resample_to)

            # Keep the established level and ATR calculations unchanged.
            atr = compute_atr(df.tail(tf.lookback), atr_period)
            level_result = analyze(symbol, df, tf.lookback)
            results.append(level_result)
            atrs[symbol] = atr

            closed_candles = drop_forming_candle(df, tf, now)
            if signal_config is not None and signal_config.enabled:
                sma_trends[symbol] = calculate_sma_trend(closed_candles, signal_config)

            if intelligence_config is not None:
                closed = closed_candles.tail(tf.lookback)
                try:
                    # Confirmation evaluates only an unambiguous candidate already
                    # produced by the existing level scanner. It does not create alerts.
                    candidate_alerts = find_alerts(level_result, atr, atr_mult)
                    if signal_config is not None:
                        candidate_alerts = filter_alerts_by_sma(
                            candidate_alerts, sma_trends.get(symbol), signal_config
                        )
                    direction = _confirmation_direction(candidate_alerts)
                    intelligence_result = analyze_market_intelligence(
                        closed, direction=direction, config=intelligence_config
                    )
                    regimes[symbol] = intelligence_result.regime
                    intelligence_reports[symbol] = build_intelligence_diagnostics(
                        intelligence_result
                    )
                except ValueError as exc:
                    # Intelligence failure must never suppress the normal scan result.
                    regimes[symbol] = None
                    intelligence_reports[symbol] = None
                    intelligence_errors[symbol] = str(exc)
            elif regime_config is not None:
                closed = closed_candles.tail(tf.lookback)
                try:
                    regimes[symbol] = classify_regime(closed, regime_config)
                except ValueError as exc:
                    # Missing regime history must not suppress a normal scan result.
                    regimes[symbol] = None
                    regime_errors[symbol] = str(exc)
        except ValueError as exc:
            skipped.append(symbol)
            skipped.reasons[symbol] = str(exc)

    return (
        results, atrs, skipped, regimes, regime_errors,
        intelligence_reports, intelligence_errors, sma_trends,
    )


def run_scan(
    tf: Timeframe,
    symbols: list[str],
    atr_period: int = ATR_PERIOD,
    fetch: Callable = fetch_ohlc,
) -> tuple[list[SymbolLevels], dict[str, float], list[str]]:
    """Backward-compatible scan API used by existing callers and tests."""
    results, atrs, skipped, _, _, _, _, _ = _run_scan(tf, symbols, atr_period, fetch)
    return results, atrs, skipped


def run_scan_with_regimes(
    tf: Timeframe,
    symbols: list[str],
    regime_config: RegimeConfig,
    atr_period: int = ATR_PERIOD,
    fetch: Callable = fetch_ohlc,
    now: datetime | None = None,
    signal_config: SMAFilterConfig | None = None,
):
    """Run the normal scan and attach analysis from completed candles only."""
    results, atrs, skipped, regimes, regime_errors, _, _, _ = _run_scan(
        tf, symbols, atr_period, fetch, regime_config, now,
        signal_config=signal_config,
    )
    return results, atrs, skipped, regimes, regime_errors


def run_scan_with_intelligence(
    tf: Timeframe,
    symbols: list[str],
    intelligence_config: IntelligenceConfig,
    atr_period: int = ATR_PERIOD,
    atr_mult: float = ATR_MULT,
    fetch: Callable = fetch_ohlc,
    now: datetime | None = None,
    signal_config: SMAFilterConfig | None = None,
):
    """Run the normal scan plus analysis-only intelligence on completed candles."""
    return _run_scan(
        tf, symbols, atr_period, fetch,
        now=now, intelligence_config=intelligence_config, atr_mult=atr_mult,
        signal_config=signal_config,
    )


def build_sma_report(trends: dict[str, SMATrend | None], config: SMAFilterConfig) -> str:
    """Show the moving-average gate and its per-symbol direction."""
    if not config.enabled:
        return "MOVING-AVERAGE TREND FILTER: DISABLED"
    lines = [
        f"MA TREND FILTER (enabled; BUY requires {config.fast_type}{config.fast_period} > "
        f"{config.slow_type}{config.slow_period}; SELL requires {config.fast_type}{config.fast_period} "
        f"< {config.slow_type}{config.slow_period})"
    ]
    for symbol in sorted(trends):
        trend = trends[symbol]
        if trend is None:
            lines.append(f"  {symbol:<10} WARMING UP — MA BYPASSED (need at least {config.minimum_history} completed candles; original alerts retained)")
        else:
            lines.append(
                f"  {symbol:<10} {trend.direction:<8} "
                f"{config.fast_type}{config.fast_period}={fmt(trend.fast_value)} "
                f"{config.slow_type}{config.slow_period}={fmt(trend.slow_value)}"
            )
    return "\n".join(lines)


def build_intelligence_report(
    reports: dict[str, IntelligenceDiagnosticReport | None],
    errors: dict[str, str] | None = None,
) -> str:
    """Format per-symbol diagnostics for console output only."""
    errors = errors or {}
    lines = ["INTELLIGENCE ANALYSIS (informational only; does not change alerts)"]
    for symbol in sorted(set(reports) | set(errors)):
        report = reports.get(symbol)
        if report is None:
            lines.append(f"{symbol}: UNAVAILABLE — {errors.get(symbol, 'no diagnostic report')}")
            continue
        lines.append(f"{symbol}:")
        for layer in report.layers:
            lines.append(f"  {layer.layer.upper():<12} {layer.status:<24} {layer.summary}")
    return "\n".join(lines)


def build_table(
    tf: Timeframe,
    results: list[SymbolLevels],
    atrs: dict[str, float],
    skipped: list[str],
    now: datetime | None = None,
    regimes: dict[str, RegimeResult | None] | None = None,
) -> str:
    """Full scan table; regime columns appear only when analysis is requested."""
    now = now or datetime.now(timezone.utc)
    header = f"{'SYMBOL':<9}{'HIGH':>11}{'LOW':>11}{'LAST':>11}{'ATR':>11}"
    if regimes is not None:
        header += f"{'REGIME':>21}{'ADX':>8}{'ATRx':>8}"
    lines = [f"LEVELS {tf.name}  {now:%Y-%m-%d %H:%M} UTC", header]
    for r in results:
        line = (f"{r.symbol:<9}{fmt(r.high):>11}{fmt(r.low):>11}"
                f"{fmt(r.last_close):>11}{fmt(atrs[r.symbol]):>11}")
        if regimes is not None:
            regime = regimes.get(r.symbol)
            if regime is None:
                line += f"{'UNAVAILABLE':>21}{'-':>8}{'-':>8}"
            else:
                line += (f"{regime.regime.value:>21}{regime.adx:>8.1f}"
                         f"{regime.volatility_ratio:>8.2f}")
        lines.append(line)
    if skipped:
        lines.append(f"skipped: {', '.join(skipped)}")
    return "\n".join(lines)


def build_alert_message(tf: Timeframe, alerts: list[Alert], mult: float,
                        now: datetime | None = None,
                        aliases: dict[str, str] | None = None) -> str:
    """ALERT 1: short table for Telegram. SELL = near the high, BUY = near the low."""
    now = now or datetime.now(timezone.utc)
    lines = [
        f"ALERT 1 (LEVEL) {tf.name}  {now:%Y-%m-%d %H:%M} UTC  (within {mult:g} ATR)",
        f"{'SYMBOL (YF [MARKET])':<25}{'SIGNAL':<7}{'LEVEL':>11}{'LAST':>11}{'ATRs':>6}",
    ]
    for a in alerts:
        label = display_symbol(a.symbol, aliases)
        lines.append(f"{label:<25}{a.signal:<7}{fmt(a.level):>11}{fmt(a.last):>11}"
                     f"{a.atr_multiple:>6.2f}")
    return "\n".join(lines)


def build_confluence_message(confluences: list[Confluence], mult: float,
                             now: datetime | None = None, setting: Alert2Setting = ALERT2,
                             aliases: dict[str, str] | None = None) -> str:
    """ALERT 2: one entry per symbol and signal, listing ONLY the timeframes that agree,
    each with its distance from the level in ATRs. Entries are narrow (3 timeframes per
    line) so they fit a phone screen."""
    now = now or datetime.now(timezone.utc)
    lines = [
        f"ALERT 2 (MULTI-TIMEFRAME)  {setting.min_agree}+ of {len(setting.timeframes)} agree",
        f"{now:%Y-%m-%d %H:%M} UTC  ATRs from level, limit {mult:g}",
    ]
    for c in confluences:
        lines.append("")
        lines.append(f"{display_symbol(c.symbol, aliases)} {c.signal} @ {fmt(c.last)}  ({len(c.multiples)} agree)")
        cells = [f"{tf} {m:.2f}" for tf, m in c.multiples.items()]
        for i in range(0, len(cells), 3):
            lines.append("  " + "   ".join(cells[i:i + 3]))
    return "\n".join(lines)




def build_data_quality_report(
    symbols: list[str],
    results: list[SymbolLevels],
    skipped: list[str],
    unsupported: list,
) -> str:
    """Summarize coverage and explain individual skips for console output."""
    lines = [
        "DATA QUALITY",
        f"Yahoo symbols: {len(symbols)} configured | {len(results)} usable | "
        f"{len(skipped)} skipped | {len(unsupported)} unsupported",
    ]
    reasons = getattr(skipped, "reasons", {})
    for symbol in skipped:
        reason = reasons.get(symbol, "no usable OHLC data")
        lines.append(f"  SKIPPED {symbol}: {reason}")
    for item in unsupported:
        lines.append(f"  UNSUPPORTED {item.ticker}: {item.description}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scan one timeframe, print intelligence analysis, and alert Telegram on new signals."
    )
    parser.add_argument("timeframe", choices=list(TIMEFRAMES))
    parser.add_argument("--symbols-file", default=str(DEFAULT_SYMBOLS))
    parser.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR),
                        help="where the alert memory (JSON) is kept")
    parser.add_argument("--atr-period", type=int, default=ATR_PERIOD)
    parser.add_argument("--atr-mult", type=float, default=ATR_MULT,
                        help=f"alert when within this many ATRs of a high/low (default {ATR_MULT:g})")
    parser.add_argument("--intelligence-config", default=str(DEFAULT_INTELLIGENCE_CONFIG),
                        help="JSON file containing all market-intelligence settings")
    parser.add_argument("--ma-config", "--signal-config", dest="ma_config", default=str(DEFAULT_MA_CONFIG),
                        help="JSON file containing global and per-timeframe moving-average settings")
    parser.add_argument("--alert-config", default=str(DEFAULT_ALERT_CONFIG),
                        help="JSON file containing independent Alert 1 and Alert 2 enable switches")
    parser.add_argument("--regime-config", default=None,
                        help=argparse.SUPPRESS)
    parser.add_argument("--no-telegram", action="store_true",
                        help="dry run: print only; nothing is sent and nothing is remembered")
    args = parser.parse_args()
    if args.atr_period < 1 or args.atr_mult <= 0:
        parser.error("--atr-period must be >= 1 and --atr-mult must be > 0")

    tf = get_timeframe(args.timeframe)
    symbols_path = Path(args.symbols_file)
    symbols = load_symbols(symbols_path)
    symbol_metadata = load_symbol_metadata(symbols_path)
    aliases = symbol_metadata.aliases
    print(f"[{tf.name}] fetching {len(symbols)} Yahoo Finance symbols ({tf.period} of {tf.interval} candles)...")

    try:
        alert_settings = load_alert_settings(args.alert_config)
        signal_config = SMAFilterConfig.from_json(args.ma_config).for_timeframe(tf.name)
        if args.regime_config:
            # Preserve the previous regime-only command-line behaviour.
            regime_config = RegimeConfig.from_json(args.regime_config)
            (
                results, atrs, skipped, regimes, regime_errors,
                intelligence_reports, intelligence_errors, sma_trends,
            ) = _run_scan(
                tf, symbols, args.atr_period, fetch_ohlc, regime_config,
                signal_config=signal_config,
            )
            intelligence_reports, intelligence_errors = {}, {}
        else:
            intelligence_config = IntelligenceConfig.from_json(args.intelligence_config)
            (
                results, atrs, skipped, regimes, regime_errors,
                intelligence_reports, intelligence_errors, sma_trends,
            ) = run_scan_with_intelligence(
                tf, symbols, intelligence_config, args.atr_period, args.atr_mult,
                signal_config=signal_config,
            )
    except FetchError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    if not results:
        print("Error: no symbol produced usable data.", file=sys.stderr)
        return 1

    print(f"Telegram alerts: Alert 1={'ON' if alert_settings['alert1_enabled'] else 'OFF'} | "
          f"Alert 2={'ON' if alert_settings['alert2_enabled'] else 'OFF'}")
    print(build_table(tf, results, atrs, skipped, regimes=regimes))
    print()
    print(build_data_quality_report(symbols, results, skipped, symbol_metadata.unsupported))
    print()
    print(build_sma_report(sma_trends, signal_config))
    if args.regime_config:
        for symbol, reason in regime_errors.items():
            print(f"Regime unavailable for {symbol}: {reason}")
    else:
        print()
        print(build_intelligence_report(intelligence_reports, intelligence_errors))

    # --- decide: who is near a level now, and which of those are NEW?
    now = datetime.now(timezone.utc)
    alerts_now = [
        alert
        for result in results
        for alert in filter_alerts_by_sma(
            find_alerts(result, atrs[result.symbol], args.atr_mult),
            sma_trends.get(result.symbol),
            signal_config,
        )
    ]
    own_path = state_path(args.state_dir, tf.name)
    partners = {}
    if alert_settings["alert2_enabled"] and tf.name == ALERT2.base:  # only the fastest Alert 2 timeframe evaluates it
        partners = {n: load_state(state_path(args.state_dir, n)) for n in ALERT2.partners}
    last_prices = {r.symbol: r.last_close for r in results}
    plan = plan_alerts(tf.name, alerts_now, skipped, load_state(own_path), partners, now,
                       last_prices=last_prices)

    if alert_settings["alert2_enabled"]:
        for note in plan.notes:
            print(f"Note: {note}")
    if plan.still_near:
        print(f"{plan.still_near} signal(s) still active but already alerted earlier: not repeated.")

    sections = []
    if alert_settings["alert1_enabled"] and plan.new_alerts:
        sections.append(build_alert_message(tf, plan.new_alerts, args.atr_mult, now, aliases))
    if alert_settings["alert2_enabled"] and plan.confluences:
        sections.append(build_confluence_message(plan.confluences, args.atr_mult, now, aliases=aliases))
    message = "\n\n".join(sections)  # ONE Telegram message, so it is sent or not as a whole
    print("\n" + (message if message else "No new alerts."))

    if args.no_telegram:
        print("(dry run: nothing sent, state not saved)")
        return 0

    # --- send first, remember second. If sending fails we exit WITHOUT saving,
    # so the next run tries again instead of silently losing the alert.
    if message:
        try:
            send_telegram(message)
        except NotifyError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print("Sent to Telegram.")
    save_state(own_path, plan.state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
