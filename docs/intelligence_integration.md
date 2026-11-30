# Intelligence Integration

The integration layer combines four independent analysis-only engines:

1. **Regime** — trend, range, volatility, or transitional classification.
2. **Structure** — confirmed swings and close-confirmed BOS/CHoCH context.
3. **Liquidity** — equal-level pools and confirmed wick-sweep events.
4. **Confirmation** — optional evidence evaluation for a direction explicitly
   supplied by the caller.

## Central configuration

All important engine settings are editable in
\`config/intelligence.json\`. The file is divided into four sections:

- \`regime\`: OHLC column names, EMA/ADX/ATR periods, trend/range/volatility
  thresholds, classification switches, and volatility baseline method.
- \`structure\`: OHLC column names, left/right swing confirmation bars,
  minimum history, and BOS/CHoCH break buffer.
- \`liquidity\`: equal-level tolerance, minimum pool touches, and sweep buffer.
- \`confirmation\`: OHLCV column names, momentum and volume lookbacks,
  candle/momentum/volume thresholds, score threshold, and evidence switches.

Unknown sections or settings are rejected. Each engine's existing validation
also runs when the configuration is loaded.

Load the file and pass it to the integration function:

    from intelligence.integration import (
        IntelligenceConfig,
        analyze_market_intelligence,
    )

    config = IntelligenceConfig.from_json("config/intelligence.json")
    result = analyze_market_intelligence(closed_ohlcv, config=config)

You can also build settings programmatically with
\`IntelligenceConfig.from_mapping({...})\`.

## Usage

    result = analyze_market_intelligence(closed_ohlcv, config=config)
    print(result.regime.regime)
    print(result.structure.latest_event)
    print(result.liquidity.latest_sweep)
    print(result.observations)

Confirmation is deliberately optional. To evaluate confirmation evidence,
the caller must supply a direction:

    result = analyze_market_intelligence(
        closed_ohlcv,
        direction="BULLISH",
        config=config,
        timeframe_directions={"4h": "BULLISH", "1d": "BULLISH"},
    )
    print(result.confirmation.confirmed)
    print(result.confirmation.score)

## Configuration ownership

Structure settings live in the top-level \`structure\` section. Liquidity uses
those settings when it runs structure analysis, so there is only one source of
truth for swing and break parameters.

## Contract and limitations

- Supply one symbol/timeframe of completed candles in chronological order.
- Regime and liquidity/structure analysis always run.
- Confirmation runs only when \`direction="BULLISH"\` or \`direction="BEARISH"\`
  is explicitly supplied. The integration layer never guesses a direction.
- If confirmation is requested, input must also meet the confirmation engine's
  OHLCV requirements.
- Structure is reused from the liquidity result, avoiding duplicate analysis.
- The output is a collection of evidence and explanations, not a weighted
  aggregate score or probability.
- Configuration changes analysis behaviour only. They do not create BUY/SELL
  signals or alter the scanner's existing level calculations, alert rules,
  Telegram messages, or alert memory.
- The multi-timeframe scanner may display these results for each symbol. It
  supplies confirmation with a direction only when its existing level logic
  produces one unambiguous BUY or SELL candidate. Intelligence results do not
  approve, suppress, or modify that candidate or any alert.
