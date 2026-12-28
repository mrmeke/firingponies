# 4. Phased roadmap

Each phase has an exit test. Do not start the next phase because the last one looks good; start it when
the test passes.

| Phase | Scope | Exit test |
|---|---|---|
| **0. Research** | Providers, licensing, feasibility, schema | Docs 1–4 written |
| **1. MVP** | Schema, adapters with licence gate, as-of features, model suite, walk-forward backtest, paper ledger, dashboard | Runs end to end on real data; leakage tests pass; report generated |
| **2. Deep history** | One licensed or cleared dataset with jockeys, trainers, times and charts | Fundamental model beats the morning line on log loss, out of sample, with a confidence interval excluding zero |
| **3. Live card feed** | Licensed entries, scratches, results | 30 days with no unresolved critical data-quality issue |
| **4. Live odds** | Authorised tote odds, multiple snapshots before post | Measured distribution of late odds drift, by track |
| **5. Forward paper trading** | Predictions frozen before post, settled on official payouts | At least 1,000 forward paper bets under a pre-registered rule |
| **6. Decision point** | Human review of phase 5 | Written go/no-go. Real money stays out of scope of this codebase. |
