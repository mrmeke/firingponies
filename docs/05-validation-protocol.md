# 5. Validation protocol

**Written before any model was fitted to real data.** The git history shows this file committed before
the first report. Changes after that are listed at the bottom with a reason.

## Question

Can a model using only information available before the race forecast winners better than (a) the
morning line and (b) the final betting market, and would betting on it have made money after takeout?

## Data

`ohenery` `race_data`: 4,484 usable races, March 2019. Thoroughbred races are the primary analysis.
Harness races are run separately as a second check. A race with no recorded winner cannot be scored and
is excluded for every model. A race with a missing morning line is kept: the morning-line benchmark falls
back to equal chances there, and the models treat the missing value as average.

## Timing rules

- Decision time is 10 minutes before post.
- Every input must have been knowable strictly before decision time. Results count as known 15 minutes
  after post (assumed; the source has no timestamp).
- Final pools and odds are used to **score** and **settle**, never to predict or to choose a bet.

## Splits

Walk-forward by race day, expanding window. Never shuffled.

1. Days 1–5: training only.
2. From day 6: fit base models on all earlier days, predict that day.
3. From day 9: fit the ensemble weights and calibration on out-of-sample predictions from day 6 up to
   the day before. Predict that day.
4. Score every model on the same races: day 9 onward.

## Models

Each is fitted with two feature sets: `fundamental` (no market) and `prerace` (adds the morning line).

| Model | Notes |
|---|---|
| Logistic regression | scikit-learn, L2, normalised within each race |
| Gradient-boosted trees | LightGBM with a softmax-over-the-race objective; tree count by early stopping on the last training days |
| Random forest | scikit-learn, normalised within each race |
| Bayesian conditional logit | Gaussian prior, strength set by marginal likelihood, Laplace posterior |
| Ensemble | Log-linear pool of the four, weights fitted out of sample and shrunk to equal |

Benchmarks: equal chance; morning line; final win pool share.

Diagnostic only: **market blend**, the ensemble combined with final pool share. It shows whether the
model knows anything the final market does not. It cannot be bet, because final odds are not known in time.

## Measures

- **Primary: log loss per race**, as a difference from the morning line, with a 95% interval from
  resampling track-days (races on the same card are not independent).
- Secondary: Brier score, calibration error and slope, top-pick win rate.

## Betting rules (fixed in advance)

Flat $10 unless stated. The bet joins the pool, so it lowers its own price. Takeout 17% with
10-cent breakage, both assumed; also reported at 15%, 20% and 22%.

| Strategy | Rule | Achievable? |
|---|---|---|
| `edge_flat` | Bet when ensemble probability x morning-line odds exceeds 1.20 | Yes |
| `edge_kelly` | Same selections, quarter-Kelly, at most 2% of bankroll | Yes |
| `top_pick` | Ensemble's top choice in every race | Yes |
| `bench_ml_favourite` | Favourite at the price before the race, in every race | Yes |
| `bench_every_runner` | Every runner in every race | Yes |
| `lookahead_edge` | Ensemble probability x **final** odds exceeds 1.20 | **No.** Shows how much cheating flatters a backtest |

Only tracks whose median win pool on *earlier* days was at least $5,000 are eligible, since a $10 bet in a
$300 pool is not a test of anything.

## How results will be read

- Three weeks is far too short to establish profitability. A return with an interval that includes zero is
  "no evidence of an edge", whatever its sign.
- Six strategies are tested. One looking good by luck is expected; no single winner will be promoted.
- If the ensemble does not beat the morning line, the report says so.

## Second protocol: Korea and other long histories

**Fixed on 28 December 2026, before any model was run on Korean results.** The first protocol above stays in force
for the 2019 month.

### Data and periods

Complete Korean fields from August 2021. Thoroughbreds (Seoul, Busan-Gyeongnam, Yeongcheon) are the primary
analysis. Jeju ponies are a different animal under different rules and are run separately. Incomplete fields never
enter: the regional winners and top-finisher files are history only.

| Period | Use |
|---|---|
| First 150 race days | Training only |
| Next 120 race days | First out-of-sample forecasts, used to weight the ensemble, not scored |
| Up to 30 June 2026 | **Development.** Walk-forward results. Any design choice is made here |
| From 1 July 2026 | **Locked final test.** Scored by `fp final-test`, once, after every choice is made. Each look is counted and printed in the report |

Development runs delete the final period before computing anything, and a test proves that scrambling its results
changes nothing.

### Refitting

Models are refitted every 40 race days (about a quarter) on everything known before the block. Each horse's,
jockey's and trainer's record stays current to the decision time of each race. The ensemble is weighted on the
latest 3,000 out-of-sample races.

### Models

Logistic regression, Bayesian conditional logit, ranking model (Plackett-Luce on the first three), hierarchical
Bayesian (own effect for each horse, jockey and trainer), LightGBM, XGBoost, CatBoost, random forest, and the
ensemble of all eight. Settings are fixed in the code and are not searched.

### Questions, in order

1. Does the ensemble beat the best forecast that needs no model? With no early prices, that is each horse's own
   past win record, rescaled.
2. Does the ensemble, or any complex model, beat plain logistic regression?
3. How far is it from the final market?
4. Does it add anything to the final market?

### What cannot be tested in Korea

KRA publishes confirmed dividends, not prices from before the race. Value betting (`edge_flat`, `edge_kelly`)
needs a price at decision time, so it is **not run**. Only `top_pick` and `bench_every_runner` are achievable.
`lookahead_edge` and `bench_final_favourite` use final odds and are labelled not achievable. Bets settle at the
official win dividend. The copy of the Korean data gives no pool sizes, so the stake is assumed too small to move the pool.

### France, Britain and Ireland

**Added on 28 December 2026, before any model was run on them.** Same models, features and questions as Korea.

| | France | Britain and Ireland |
|---|---|---|
| Races | From January 2022. Trotting is primary; flat is second | From January 2021. Flat is primary; jumps is second |
| Price before the race | PMU reference price with its own timestamp, usually 30 minutes before | None. The starting price is fixed at the off |
| Locked final test | From 1 October 2025 | From 1 April 2026 |
| Settlement | Official PMU win dividend | Starting price, a bookmakers' price rather than a pool |

France races every day, so models start after 365 race days and are refitted every 90, each on the latest 15,000
races. This is the same "a year, then each quarter" rule as Korea.

France is the only source with a genuine price from before the race, so it is the only fair test of value betting:
**bet when ensemble chance x reference price exceeds 1.20, and settle at the official dividend.** The benchmark there
is the reference price itself, rescaled. Races without a full set of reference prices are left out of that
comparison, because falling back to equal chances would flatter the model.

## Changes since first commit

All four were made **after** seeing the first real-data results. None changes a model, a feature or a
betting rule.

1. **Rescaled benchmarks added.** The morning line is under-confident (calibration slope 1.19 for
   thoroughbreds, 1.61 for harness), so beating it might only mean rescaling it. `morning_line_rescaled`
   and `final_market_rescaled` get one exponent, fitted on earlier days. Claims of improvement are now
   judged against these harder benchmarks. Segment tables use the rescaled morning line too.
2. **Flat-stake strategies no longer stop when the $5,000 bankroll runs out.** Backing every runner had
   stopped after 1,574 bets, which measured when the money ran out rather than the return. The date the
   bankroll would have gone is reported instead.
3. **Place and show are now checked by calibration band.** Comparing averages was meaningless, because
   they match by construction.
4. **A correction to the expectation above.** `lookahead_edge` was expected to flatter the backtest. It did
   not: it lost more than any honest strategy. Where the model and the final market disagree, the market
   is right.

Made with the second protocol, before its first run:

5. The ensemble went from four models to eight: ranking, hierarchical, XGBoost and
   CatBoost were added. Random forest uses 120 trees on half samples, for speed.
6. The 2019 results are rerun with the new ratings as inputs, so they replace the first reports.
7. Comparisons with a price now use only races where every runner had that price. This makes the 2019 test against
   the morning line slightly harder for the model.

Made on 28 December 2026 **after** the first French trotting run, before any other French, British or Irish run and
before any final test:

8. **Small pools.** The first French run showed the top pick at -0.7%, far better than takeout allows. The whole
   excess came from regional and local meetings, where the win pool typically pays out about €500 in total, against
   about €130,000 at national meetings. The rule above, no betting where the usual win pool is under 5,000, had not
   been applied because pool sizes had not been loaded. They are now worked out from the published count of winning
   tickets and the dividend. The usual pool is measured separately for national, regional and local races, and
   prices from regional and local pools no longer count as market prices in any comparison.
9. **Our own bet.** Where the pool size is known, an official dividend is now lowered by the effect of the $10 bet,
   as the 2019 pools already were.
10. **Early favourite.** `bench_ml_favourite` now backs the favourite at the last price before the decision, whether
    that is a morning line or a pool price.

A direct leak check was also run on the real data: every result from a cut-off day on was scrambled, and none of the
earlier feature values changed (185,422 French and 35,815 Korean runners).

Made on 28 December 2026 after the development runs and before the final tests. Neither changes a forecast or a bet:

11. **Warnings reworded.** Korean and French withdrawals are recorded, but mostly without their real time, so they count as
    known an hour before the race. The first reports wrongly said none were recorded. British and Irish reports now say that
    bets settle at the starting price, and no longer show a takeout comparison that cannot apply to them.
12. **No setting was tuned.** The development results led to no change in models, inputs or betting rules, so the final tests
    use exactly what was fixed above.

### The final tests

Each was run once, on 28 December 2026. The French trotting run was stopped by a time limit before it produced any figure, so
nobody saw a result, and it was started again unchanged. The 2019 month is too short to hold a period back, so it has none.
