# 6. Risk controls

## What this platform cannot do

- **It cannot place a real bet.** There is no link to any betting account and no code that could make one. The database
  itself refuses a bet marked as anything but paper.
- It cannot deposit, withdraw or move money.
- It has no code to get round location checks, identity checks, paywalls or a site's automation rules.

Adding real betting would mean writing new software. It should not start without a written decision and legal advice.

## Paper accounts

Every account opens with these limits. Amounts are practice money.

| Limit | Default |
|---|---:|
| One bet | 20 |
| Staked in a day, a week, 30 days | 100, 400, 1,200 |
| Lost in a day, a week, 30 days | 60, 200, 500 |

- A **lower** limit applies at once. A **higher** one waits 24 hours.
- Reaching a loss limit starts a 24-hour break.
- A break can be made longer, never shorter.
- Limits run on real time, even when the platform is replaying a past day.
- A bet is refused once the race has started, or if the horse has been withdrawn.

## How paper bets are settled

At the official payout where one is published. Otherwise from the final pool, less takeout and rounding, and the bet is
marked as worked out. A horse withdrawn after the bet means a refund.

Takeout is the track's published rate if known, then the rate measured from past odds, then an assumed 17%. The race page
says which one applies.

## Audit log

Every account, bet, limit change, break and settlement is written to a log. Each record is sealed to the one before it,
and the database refuses to change or delete one.

```bash
fp verify-audit
```

This recalculates every seal and names the first record that does not match.

## Access

- The API and dashboard listen on this computer only.
- Set `FP_API_KEY` if anyone else can reach the machine. Changes then need the key. The browser never sees it.
- Keys come from environment variables. They are blanked out of logs, stored addresses and error messages.
