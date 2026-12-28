# Test results

> **Important: Historical profitability does not establish future profitability. Pari-mutuel takeout and changing odds can materially reduce apparent model performance.**

Written by `fp reports` from the stored runs. Rules: [the protocol](../05-validation-protocol.md).

## Walking forward through history

Each race was forecast by models fitted only on earlier ones. Design choices were made here.

### Forecasts

Differences in log loss per race. **Below zero, our forecast was better.** Brackets hold the 95% interval.

| Racing | Dates | Races | Against the best forecast that needs no model | Against logistic regression | Against the final market | Top pick won |
|---|---|---:|---|---|---|---:|
| [South Korea, thoroughbreds](korea-thoroughbred-walk-forward.md) | 2023-06-17 to 2026-06-28 | 5,391 | past win record, rescaled: -0.3367 (-0.3569 to -0.3170), better | -0.0133 (-0.0173 to -0.0094), better | +0.1063 (+0.0911 to +0.1211), worse | 32.8% |
| [South Korea, Jeju ponies](korea-jeju-pony-walk-forward.md) | 2024-06-01 to 2026-06-27 | 1,454 | past win record, rescaled: -0.2104 (-0.2414 to -0.1799), better | -0.0067 (-0.0135 to +0.0002), no clear difference | +0.1258 (+0.0975 to +0.1544), worse | 32.5% |
| [France, trotting](france-trotting-walk-forward.md) | 2023-09-28 to 2025-09-30 | 15,056 | price 30 minutes before, rescaled: -0.0206 (-0.0276 to -0.0140), better | -0.0457 (-0.0502 to -0.0409), better | +0.0753 (+0.0677 to +0.0826), worse | 30.2% |
| [France, flat](france-flat-walk-forward.md) | 2023-10-07 to 2025-09-30 | 7,848 | price 30 minutes before, rescaled: -0.0235 (-0.0286 to -0.0183), better | -0.0046 (-0.0067 to -0.0024), better | +0.0621 (+0.0544 to +0.0694), worse | 26.7% |
| [United States, thoroughbreds, March 2019](us-thoroughbred-2019-walk-forward.md) | 2019-03-13 to 2019-03-24 | 1,579 | morning line, rescaled: +0.0102 (+0.0024 to +0.0177), worse | -0.0063 (-0.0148 to +0.0009), no clear difference | +0.1531 (+0.1292 to +0.1774), worse | 32.0% |
| [United States, harness, March 2019](us-harness-2019-walk-forward.md) | 2019-03-13 to 2019-03-24 | 1,240 | morning line, rescaled: -0.0089 (-0.0250 to +0.0095), no clear difference | -0.0076 (-0.0208 to +0.0062), no clear difference | +0.1907 (+0.1515 to +0.2298), worse | 36.8% |

### Paper betting

Return on stakes, with the 95% interval. Value bets need a price from before the race.

| Racing | Our top pick, every race | Value bets | Every runner |
|---|---|---|---|
| South Korea, thoroughbreds | -11.1% (-15.0% to -6.8%), 5,391 bets | not testable | -26.9% (-29.6% to -24.2%), 57,097 bets |
| South Korea, Jeju ponies | -10.3% (-19.7% to -0.8%), 1,454 bets | not testable | -26.2% (-30.6% to -21.6%), 14,129 bets |
| France, trotting | -13.0% (-15.7% to -10.3%), 10,164 bets | -12.6% (-18.6% to -6.3%), 9,353 bets | -30.5% (-32.3% to -28.5%), 129,282 bets |
| France, flat | -14.8% (-18.3% to -11.2%), 7,569 bets | -4.1% (-16.5% to +8.8%), 2,744 bets | -22.2% (-23.9% to -20.5%), 83,856 bets |
| United States, thoroughbreds, March 2019 | -22.3% (-28.3% to -15.7%), 1,384 bets | -31.1% (-44.9% to -17.8%), 310 bets | -26.5% (-30.9% to -22.1%), 11,116 bets |
| United States, harness, March 2019 | -15.9% (-24.8% to -6.5%), 667 bets | -20.1% (-31.8% to -6.5%), 516 bets | -33.6% (-40.6% to -25.7%), 5,367 bets |
