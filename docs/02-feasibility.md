# 2. Technical and commercial feasibility

## Bottom line

| Question | Answer |
|---|---|
| Can the platform be built? | Yes, and it has been. 178,000 races and 1.9 million runners fit in one Postgres database. |
| Can it run live today at no cost? | **In South Korea, yes**, once you register a free key: cards, results and dividends, but no odds before the race. **In the US, no.** Entries, past performances and live odds are proprietary, and no free, authorised live source was found. |
| What does live US operation need? | One licensed feed for entries, results and scratches, and a separate one for tote odds. |
| Is a profitable betting edge likely? | **Assume not.** See below. |

## Data is the binding constraint

For US racing, everything that separates a good model from the morning line (speed figures, sectionals, workouts, pedigree,
jockey and trainer history) sits behind licences. Order of value for money:

1. Register for Equibase's free 2023 dataset. One full year, charts and past performances. Confirm its terms.
2. Ask The Racing API about North American history depth, scratches, storage rights and price.
3. Ask Equibase about a commercial data licence and The Jockey Club about its planned startup programme.
4. Live tote odds: ask the licensed ADW or tote provider. Expect this to be the hardest and dearest.

## Why profit should not be assumed

- **Takeout comes first.** At 16–17% on win bets, a bettor who is exactly as accurate as the public
  loses about 16–17% plus breakage. A model must beat the public by more than that to break even.
- **The final price is unknown when you bet.** Pari-mutuel odds settle after betting closes. Computer
  teams bet late, which moves the price after you commit. NYRA has restricted late computer play
  because of this ([NYRA](https://www.nyra.com/aqueduct/news/nyra-to-implement-new-guardrails-for-caw-activity/)),
  and those rules have changed several times.
- **Your own bet lowers your price**, badly so in small pools.
- **Published successes had better data.** Benter's
  [1994 paper](https://www.gwern.net/doc/statistics/decision/1994-benter.pdf) combined a deep fundamental
  model with public odds in Hong Kong's very large pools. That method is implemented here; those
  conditions are not.

A backtest showing large returns should be treated as a bug report until proven otherwise.

## Legal and compliance

- Advance-deposit wagering is regulated state by state. The platform does not place bets, so it needs no
  wagering licence, but it must never automate an account that prohibits automation.
- Selling picks or redistributing licensed data would need new terms and separate advice.
