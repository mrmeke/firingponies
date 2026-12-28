# 7. Limitations and open issues

## Needs something from you

| Issue | Effect | What fixes it |
|---|---|---|
| **No Korean API key** | Korean results come from a public copy that ends on 27 December 2026. No new Korean cards arrive, so nothing is being forecast live | A free key. [Steps](10-korea.md) |
| **No US feed** | The 22 priority US tracks have between 0 and 178 complete races each. Apart from some everyday racing in spring 2020, they are bigger races. No upcoming US cards | An Equibase feed, or exports [in this format](08-csv-format.md) |
| **No quarter horse racing at all** | Remington, Will Rogers and Sunland are quarter horse tracks for part of the year. That racing is missing | The same Equibase feed |
| **No written authorisation on file** | You stated that every provider agreed. Two of the largest sources are unofficial copies | Keep the agreements, above all for the French and world files |
| **No news feed switched on** | The news page is empty | Choose feeds and put them in `FP_NEWS_FEEDS` |

## No live odds anywhere

No free, authorised source of odds before a race was found for any country. What exists:

- **France**: one price from about 30 minutes before each race, up to May 2026.
- **US, March 2019**: the track's morning line.
- **Everywhere else**: final prices only.

So value betting could be tested only in France, and only against that one price. The dashboard's odds monitor works with any
feed that supplies prices, but none does today.

## About the data

- **Publication times are assumed** for nearly every race: a day or two before for cards, 15 to 20 minutes after for results. Real
  delays could be longer. The French prices do carry real times.
- **Withdrawals**: Britain, Ireland and the 2019 data do not list them. In Korea and France most have no time and count as known
  an hour before the race. Both slightly flatter the models.
- **Finishing times** of beaten horses in the world file are worked out from winning distances. French gallop and jumps races have
  none, so horses there have no speed or pace rating.
- **Own sectional times** exist only for Korea. Pace ratings exist nowhere else.
- **Going** is missing from most French races and from Seoul and Jeju before mid-2026.
- **Same names**: the world file and the French file have no shared horse numbers. A horse that ran in both countries has two
  separate records. The same applies to jockeys and trainers.
- **Veterinary information** has no source. The news reader can pick up injuries, but no official veterinary records are held.
- **Workouts** have a table and no data.
- Small countries mostly show their bigger races, which are not typical of everyday racing there.

## About the models

- **None beats the final market.** That is the usual finding, and it is why no profit should be expected.
- **One early finding did not hold.** In Korea, 2023 to mid-2026, the model added a little to the final odds. In the locked test it
  no longer did so clearly.
- **They were tested on the past of the same tracks.** A rule change, a new surface or a smaller field size could make them worse.
- **Settings were fixed by judgement** and never searched. Better ones may exist, but looking for them on this data would make the
  results less trustworthy.
- **The shown range** covers uncertainty in the model's numbers. It does not cover the chance that the model itself is wrong.
- **Small win pools mislead.** The first French run looked almost break-even. The whole effect came from regional and local
  meetings whose win pool pays out about €500 in total, where a $10 bet would have moved the price. Those are now left out.
- **British and Irish returns use the starting price**, which bookmakers set. They may limit or refuse a customer who wins.
- **Place and show** chances come from the win chances with a correction for favourites. They are checked, but not modelled directly.

## About the software

- **It has not run unattended for a full race day**, because no source publishes upcoming races without a key. The jobs, the Korean
  client and forecasting were tested with recorded answers and past days.
- **There are no user accounts.** Anyone who can reach the dashboard sees everything. It listens on your own computer only.
- **One computer.** Scheduled jobs are safe to run on several, but nothing else has been tested that way.
- Your paper account named "Trial" holds two test bets made while checking the betting page. The audit log cannot be erased, so
  they stay in that database. A new installation starts empty.

## Sources found but not loaded

Racing Queensland, Betfair's Australian and New Zealand files, Hong Kong's older results, Singapore to 2018 and Victorian harness
racing. The [register](11-source-register.md) says what each would add. Japan's regional racing site asks robots to stay out of
its download pages, so its files have to be fetched by hand.
