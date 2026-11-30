# Intelligence Integration

The integration layer provides one consolidated result from four independent
analysis-only engines:

1. **Regime** — trend, range, volatility, or transitional classification.
2. **Structure** — confirmed swings and close-confirmed BOS/CHoCH context.
3. **Liquidity** — equal-level pools and confirmed wick-sweep events.
4. **Confirmation** — optional evidence evaluation for a direction explicitly
   supplied by the caller.

## Usage

    from intelligence.integration import analyze_market_intelligence

    result = analyze_market_intelligence(closed_ohlcv)
    print(result.regime.regime)
    print(result.structure.latest_event)
    print(result.liquidity.latest_sweep)
    print(result.observations)

Confirmation is deliberately optional. To evaluate confirmation evidence,
the caller must supply a direction:

    result = analyze_market_intelligence(
        closed_ohlcv,
        direction="BULLISH",
        timeframe_directions={"4h": "BULLISH", "1d": "BULLISH"},
    )
    print(result.confirmation.confirmed)
    print(result.confirmation.score)

## Configuration

Pass an IntelligenceConfig containing the existing layer configurations.
The defaults are the existing defaults of each independent engine:

- regime: RegimeConfig
- liquidity: LiquidityConfig (includes its StructureConfig)
- confirmation: ConfirmationConfig

## Contract and limitations

- Supply one symbol/timeframe of completed candles in chronological order.
- Regime and liquidity/structure analysis always run.
- Confirmation runs only when direction="BULLISH" or direction="BEARISH"
  is explicitly supplied. The integration layer never guesses a direction.
- If confirmation is requested, input must also meet the confirmation engine's
  OHLCV requirements.
- Structure is reused from the liquidity result, avoiding a duplicate
  structure calculation with the same configuration.
- The output is a collection of evidence and explanations, not a weighted
  aggregate score or probability.
- This layer does not create BUY/SELL signals, modify scanning or alert flows,
  send Telegram messages, or place/cancel orders.
