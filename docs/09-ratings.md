# 9. Ratings

All ratings here are worked out from results in the database with the formulas below. None copies Beyer, Timeform, Racing
Post, Brisnet or Equibase figures. The 30 published ratings you supplied are shown for reference and never enter a model.

Run `fp ratings` to compute them. Code: `backend/src/firingponies/ratings/`. Method name in the database: `v1`.

## Two rules

1. **After and before are kept apart.** `performance` rates a run once it has happened. `prerace` says what earlier runs
   implied before a race. Only `prerace` can be used to forecast, and it counts only results public ten minutes before
   the start.
2. **No data, no rating.** A horse with no earlier timed run has no speed rating. A race with no sectional times has no
   pace rating. Nothing is filled in with an average.

Every stored rating has a sample size, and most have a standard error.

Kinds of racing are rated apart. A trotter's 100 and a galloper's 100 are not the same speed.

## Speed

Needs the runner's own finishing time, the distance and the track.

| Rating | Formula | Watch out for |
|---|---|---|
| Raw speed | distance / time, in metres per second | Not comparable between distances |
| Distance-adjusted | 100 − 500 × (log pace − average winning log pace for that surface and distance) | Ignores fast and slow tracks |
| Track-adjusted | The same, against that track's own average, blended with the all-track average until about 10 races have been run there | Ignores the day's conditions |
| **Speed figure** | Track-adjusted, less the day's variant | A day with strong fields looks like a fast track |
| Class-adjusted | As above, but the variant allows for the class of each race | Only where the source gives a class |
| Daily variant | Median gap between winners and average, shrunk by races / (races + 3) | Weak on days with few races |

Pace is time divided by distance. Five points is about 1% of a race time. Averages use **earlier race days only**, and
no figure is given until the distance has at least five earlier races.

Before each race, from the horse's earlier figures: last, average, best, average of last three, trend over last five, and
consistency (spread, from three runs up). A figure below 40 counts as 40, because an eased horse says little about ability.

## Pace

Needs **that horse's own** sectional times. The leader's fractions are never applied to other horses.

| Rating | Meaning |
|---|---|
| Early, middle, late | Speed in each part against the average for that track and distance, on the same scale as the speed figure |
| Finishing kick | Late speed against middle speed, in percent. Negative means slowing |
| Early share | Early speed against the average speed of the whole run |
| Running style | Position at the early call: 0 leads, 1 is last |
| Pace pressure | Share of rivals who usually race near the front. Needs a style for at least half the field |
| Pace suitability | Positive for a front-runner with little competition, or a closer with plenty in front |
| Sectional consistency | Spread of late figures, from three runs up |

"Early" is the last call before 45% of the distance. "Late" is the last 600 metres, or the closest call to it. In this
database only South Korea has such times.

## Class and strength

| Rating | Formula |
|---|---|
| **Strength** | Learned from who beat whom in the first three places. Beating strong rivals raises it more. Uncertainty grows with days off |
| Opposition | Average strength of past rivals |
| Field strength | Average strength of today's rivals |
| Class change | Today's class level less the last one |
| Prize change | Log of today's prize less log of the last one |
| Official rating | The racing authority's own number, unchanged. Not comparable between countries |

Strength is on the log-odds scale: 0.7 more means about twice the chance against the same rivals. It needs only finishing
order, so it works for French gallop races, which have no times per horse.

## Record

Wins above what an average runner in the same races would have, per start, pulled towards zero by a number of imaginary
average starts. This stops three wins from three starts reading as certainty.

| Rating | Imaginary starts |
|---|---:|
| Horse's form | 5 |
| Jockey, trainer | 50 each |
| Jockey and trainer together | 30 |
| Sire | 100 |
| Start position at this track and distance | 200 |

Suitability for distance, surface, going and track is how much better the horse has run than its own earlier average
under those conditions, with 4 imaginary runs. Going is grouped into dry, good and wet, because countries use different
words.

Weight effect is the expected change from carrying more or less than last time. One slope is fitted for all horses, from
earlier runs only.

## What these ratings cannot do

- They have not been compared with any published rating, so do not read them on another scale.
- In Britain, Ireland and other countries from the same file, only the winner was timed. Beaten horses' times come from
  distances at the finish.
- Margins, trouble in running, ground loss on turns and wind are not used.
- The imaginary-start numbers were set by judgement before testing, not fitted to the data.
- Whether they help is a separate question. See the [validation reports](reports/) and
  [the protocol](05-validation-protocol.md).
