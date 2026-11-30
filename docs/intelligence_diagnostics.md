# Intelligence Diagnostics

The diagnostics module converts an existing `IntelligenceResult` into a
structured coverage report. It does not rerun regime, structure, liquidity,
or confirmation analysis.

## Usage

```python
from intelligence.integration import (
    IntelligenceConfig,
    analyze_market_intelligence,
)
from intelligence.diagnostics import build_intelligence_diagnostics

config = IntelligenceConfig.from_json("config/intelligence.json")
result = analyze_market_intelligence(closed_ohlcv, config=config)
report = build_intelligence_diagnostics(result)

for item in report.layers:
    print(item.layer, item.status, item.summary)
```

## Status meanings

- `AVAILABLE`: the layer produced its main classification or evidence set.
- `NO_EVENT`: the layer ran but found no structure event or qualifying
  liquidity pool/sweep.
- `NOT_REQUESTED`: optional confirmation was not run because no direction
  was supplied.
- `EVALUATED_NOT_CONFIRMED`: confirmation ran but its configured rules did
  not pass.
- `CONFIRMED`: confirmation ran and its configured rules passed.

A `NO_EVENT` status is not an engine failure. It describes the result of the
analysis on the supplied candles.

## Boundaries

- The report preserves individual layer outputs; it does not calculate a
  combined score, probability, ranking, or trade recommendation.
- Different layer observations are not automatically treated as contradictions.
- The module does not scan symbols, modify alerts, send Telegram messages, or
  interact with exchange APIs or orders.
- Input validation and candle sufficiency remain the responsibility of the
  underlying intelligence engines.
