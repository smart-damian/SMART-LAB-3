# Scanner Intelligence Analysis

The multi-timeframe scanner prints the existing price-level table and an
additional intelligence report for each symbol. It analyses only completed
candles for the selected timeframe.

## Run

```bash
python scan_tf.py 1h --no-telegram
```

The default settings are loaded from `config/intelligence.json`. To use a
different configuration file:

```bash
python scan_tf.py 1h --no-telegram --intelligence-config config/intelligence.json
```

All regime, structure, liquidity, and confirmation settings are configurable
in that JSON file. See [Intelligence Integration](intelligence_integration.md)
for the setting groups.

## What appears in the report

- **Regime:** trend, range, volatility, or transitional classification.
- **Structure:** confirmed swing and BOS/CHoCH context, including whether a
  recent structure event was found.
- **Liquidity:** qualifying buy-side/sell-side pools and confirmed sweeps.
- **Confirmation:** candle, momentum, volume, and optional timeframe evidence
  for a direction supplied by the scanner.

Confirmation is evaluated only if the existing level scanner produces exactly
one direction for that symbol: BUY maps to BULLISH; SELL maps to BEARISH. If
there is no candidate, or both BUY and SELL candidates exist, confirmation is
shown as `NOT_REQUESTED`. This avoids inventing a direction for the
confirmation engine.

## Failure handling

If intelligence analysis cannot run for one symbol (for example, insufficient
completed candles), that symbol is marked `UNAVAILABLE` in the intelligence
report. Its normal price-level result is retained and the scan continues.

## Important boundary

The intelligence report is informational. It does not:

- change the existing high/low or ATR calculations;
- create, approve, suppress, or modify BUY/SELL candidates;
- change multi-timeframe confluence or repeat-suppression rules;
- add intelligence content to Telegram alerts;
- change alert memory or interact with an exchange.

The existing scanner remains responsible for its existing alerts. Intelligence
adds context to the console and GitHub Actions log only.
