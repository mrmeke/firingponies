# Test results

> **Important: Historical profitability does not establish future profitability. Pari-mutuel takeout and changing odds can materially reduce apparent model performance.**

Written by `fp reports` from the stored runs. Rules: [the protocol](../05-validation-protocol.md).

## Locked final test

Races nobody looked at until every choice was made. These are the figures to trust. Each report says how many looks were taken.

### Forecasts

Differences in log loss per race. **Below zero means our forecast was better.** The 95% interval is in brackets.

| Racing | Dates | Races | Against the best forecast that needs no model | Against logistic regression | Against the final market | Top pick won |
|---|---|---:|---|---|---|---:|
| [South Korea, thoroughbreds](korea-thoroughbred-final-test.md) | 2026-07-03 to 2026-12-27 | 888 | past win record, rescaled: -0.3469 (-0.4005 to -0.2911), better | -0.0268 (-0.0372 to -0.0165), better | +0.1339 (+0.0952 to +0.1739), worse | 32.3% |
| [South Korea, Jeju ponies](korea-jeju-pony-final-test.md) | 2026-07-03 to 2026-12-26 | 368 | past win record, rescaled: -0.2388 (-0.2969 to -0.1820), better | -0.0049 (-0.0194 to +0.0110), no clear difference | +0.0928 (+0.0320 to +0.1493), worse | 26.9% |
| [France, trotting](france-trotting-final-test.md) | 2025-10-01 to 2026-05-05 | 4,338 | price 30 minutes before, rescaled: -0.0184 (-0.0311 to -0.0069), better | -0.0570 (-0.0663 to -0.0480), better | +0.0815 (+0.0671 to +0.0964), worse | 31.7% |
| [France, flat](france-flat-final-test.md) | 2025-10-01 to 2026-05-05 | 2,219 | price 30 minutes before, rescaled: -0.0290 (-0.0389 to -0.0200), better | -0.0057 (-0.0100 to -0.0016), better | +0.0769 (+0.0612 to +0.0919), worse | 26.4% |
| [Britain and Ireland, flat](britain-ireland-flat-final-test.md) | 2026-04-01 to 2026-12-22 | 6,785 | past win record, rescaled: -0.1893 (-0.2035 to -0.1751), better | -0.0106 (-0.0143 to -0.0070), better | +0.2078 (+0.1937 to +0.2217), worse | 26.8% |
| [Britain and Ireland, jumps](britain-ireland-jumps-final-test.md) | 2026-04-01 to 2026-12-22 | 3,288 | past win record, rescaled: -0.1386 (-0.1584 to -0.1201), better | -0.0235 (-0.0310 to -0.0157), better | +0.2309 (+0.2107 to +0.2523), worse | 27.2% |

### Paper betting

Return on stakes, with the 95% interval. Value bets need a price from before the race.

| Racing | Our top pick, every race | Value bets | Every runner |
|---|---|---|---|
| South Korea, thoroughbreds | -16.9% (-26.6% to -6.9%), 888 bets | not testable | -30.0% (-36.2% to -23.0%), 9,261 bets |
| South Korea, Jeju ponies | -23.4% (-37.1% to -9.2%), 368 bets | not testable | -22.6% (-31.3% to -13.5%), 3,518 bets |
| France, trotting | -8.4% (-13.4% to -3.4%), 2,941 bets | -21.1% (-30.6% to -11.3%), 3,376 bets | -29.4% (-33.1% to -25.6%), 37,103 bets |
| France, flat | -7.9% (-15.6% to +0.3%), 2,132 bets | -0.2% (-17.9% to +19.9%), 1,132 bets | -21.6% (-25.0% to -18.1%), 24,801 bets |
| Britain and Ireland, flat | -11.7% (-16.2% to -7.1%), 6,785 bets | not testable | -25.7% (-27.8% to -23.3%), 64,477 bets |
| Britain and Ireland, jumps | -16.2% (-22.0% to -10.5%), 3,288 bets | not testable | -25.8% (-29.1% to -22.0%), 29,634 bets |

## Walking forward through history

Each race was forecast by models fitted only on earlier ones. Design choices were made here.

### Forecasts

Differences in log loss per race. **Below zero means our forecast was better.** The 95% interval is in brackets.

| Racing | Dates | Races | Against the best forecast that needs no model | Against logistic regression | Against the final market | Top pick won |
|---|---|---:|---|---|---|---:|
| [South Korea, thoroughbreds](korea-thoroughbred-walk-forward.md) | 2023-06-17 to 2026-06-28 | 5,391 | past win record, rescaled: -0.3367 (-0.3569 to -0.3170), better | -0.0133 (-0.0173 to -0.0094), better | +0.1063 (+0.0911 to +0.1211), worse | 32.8% |
| [South Korea, Jeju ponies](korea-jeju-pony-walk-forward.md) | 2024-06-01 to 2026-06-27 | 1,454 | past win record, rescaled: -0.2104 (-0.2414 to -0.1799), better | -0.0067 (-0.0135 to +0.0002), no clear difference | +0.1258 (+0.0975 to +0.1544), worse | 32.5% |
| [France, trotting](france-trotting-walk-forward.md) | 2023-09-28 to 2025-09-30 | 15,056 | price 30 minutes before, rescaled: -0.0206 (-0.0276 to -0.0140), better | -0.0457 (-0.0502 to -0.0409), better | +0.0753 (+0.0677 to +0.0826), worse | 30.2% |
| [France, flat](france-flat-walk-forward.md) | 2023-10-07 to 2025-09-30 | 7,848 | price 30 minutes before, rescaled: -0.0235 (-0.0286 to -0.0183), better | -0.0046 (-0.0067 to -0.0024), better | +0.0621 (+0.0544 to +0.0694), worse | 26.7% |
| [Britain and Ireland, flat](britain-ireland-flat-walk-forward.md) | 2022-10-29 to 2026-03-31 | 25,400 | past win record, rescaled: -0.2025 (-0.2099 to -0.1950), better | -0.0127 (-0.0145 to -0.0109), better | +0.1662 (+0.1600 to +0.1726), worse | 26.6% |
| [Britain and Ireland, jumps](britain-ireland-jumps-walk-forward.md) | 2022-11-29 to 2026-03-31 | 17,161 | past win record, rescaled: -0.2200 (-0.2298 to -0.2106), better | -0.0266 (-0.0300 to -0.0235), better | +0.1859 (+0.1783 to +0.1944), worse | 29.3% |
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
| Britain and Ireland, flat | -11.8% (-14.0% to -9.7%), 25,400 bets | not testable | -24.6% (-25.6% to -23.5%), 241,033 bets |
| Britain and Ireland, jumps | -11.3% (-14.0% to -8.6%), 17,161 bets | not testable | -29.0% (-30.6% to -27.5%), 157,108 bets |
| United States, thoroughbreds, March 2019 | -22.3% (-28.3% to -15.7%), 1,384 bets | -31.1% (-44.9% to -17.8%), 310 bets | -26.5% (-30.9% to -22.1%), 11,116 bets |
| United States, harness, March 2019 | -15.9% (-24.8% to -6.5%), 667 bets | -20.1% (-31.8% to -6.5%), 516 bets | -33.6% (-40.6% to -25.7%), 5,367 bets |
