# 10. Korean racing (KRA)

## Where things stand

| | |
|---|---|
| Korean races stored | 13,172, from August 2021 to December 2026, almost all with complete fields |
| Where they came from | A public copy of KRA's open data ([Purplusnow/horse.koreanblog.xyz](https://github.com/Purplusnow/horse.koreanblog.xyz)), not KRA itself |
| Downloaded from KRA's own API | **Nothing yet.** It needs a free key that only you can register |
| What changes with a key | Official records replace the copy race by race, and new race days can be loaded as they happen |

KRA publishes the data with no restriction on use. The copy's repository states no licence of its own.

## Get the key

1. Open the sign-up form at <https://auth.data.go.kr/sso/common-signup>. Choose a member type, accept the terms, enter
   your details and complete the identity check.
   The site describes general membership as being for Korean nationals aged 14 or over. How someone without a Korean
   identity check registers is **not confirmed**. If the form stops you there, call the help line on 1566-0025.
2. Sign in, open each page below and press **활용신청** (apply for use). Give a purpose, accept the licence and submit.
   One key covers your account, but each service needs its own application.
3. Open **마이페이지** (My page) and copy the general authentication key (일반 인증키). Either form of it works, encoded or
   decoded.
4. Wait if it is refused at first. A new key can take an hour or more to start working.

| Service | Apply here | Operation used |
|---|---|---|
| Results, odds and sectionals | [15063979](https://www.data.go.kr/data/15063979/openapi.do) | `API214_1/RaceDetailResult_1` |
| Race cards | [15058677](https://www.data.go.kr/data/15058677/openapi.do) | `API26_2/entrySheet_2` |
| Race-day results, start times, sectionals | [15119524](https://www.data.go.kr/data/15119524/openapi.do) | `API299/Race_Result_total` |
| Race overview, going, turnover | [15059144](https://www.data.go.kr/data/15059144/openapi.do) | `API3_1/raceInfo_1` |
| Pool sales and confirmed dividends | [15057896](https://www.data.go.kr/data/15057896/openapi.do) | `API179_1/salesAndDividendRate_1` |
| Horse profiles | [15058115](https://www.data.go.kr/data/15058115/openapi.do) | `API8_2/raceHorseInfo_2` |
| Race records | [15058305](https://www.data.go.kr/data/15058305/openapi.do) | `API4_3/raceResult_3` |
| Detailed results | [15089492](https://www.data.go.kr/data/15089492/openapi.do) | `racedetailresult/getracedetailresult` |
| Results for AI training | [15143803](https://www.data.go.kr/data/15143803/openapi.do) | `API155/raceResult` |
| Seoul results and payouts | [15063950](https://www.data.go.kr/data/15063950/openapi.do) | `API186_1/SeoulRace_1` |

The first two are enough for complete fields. The next four add detail. The last four are used for cross-checks. Every path
was read from KRA's own specification and answered "key required" when called without one, so each exists. The base is
`https://apis.data.go.kr/B551015/`.

## Give the platform the key

Never paste it into a chat or a file in this repository.

- **In Claude's cloud environment**: open the environment menu in the session's title bar, edit "firingponies" and add an
  environment variable named `KRA_API_KEY`. Then start a new session, because variables are read at the start.
- **On your own machine**: `export KRA_API_KEY=...` in the shell that runs the platform, or add it to `backend/.env`, which
  git ignores.

## Use it

```bash
fp kra-check
```

Makes one small call to every service and reports each answer.

```bash
fp kra-backfill --start 2024-01
```

Loads history month by month. It stops at 2,500 calls, because each service allows 3,000 a day on a development key.
Run it again the next day: finished months are skipped.

```bash
fp kra-horses
```

Adds parents and birth years.

```bash
fp kra-cross-check 2026-06-28 --meet 1
```

Compares a stored race day with KRA's other result services.

Racecourses: 1 Seoul, 2 Jeju, 3 Busan-Gyeongnam, 4 Yeongcheon (72 races stored).

## Limits you should know

- **No odds before the race.** None of these services offers live odds. The prices KRA publishes are confirmed dividends,
  so they are stored as final and never used as a betting price. A Korean value-betting test is therefore not possible.
- Seoul and Jeju going and weather are missing before mid-2026 in the copy.
- Dividends for every pool start on 18 July 2026 in the copy. Earlier races have the win dividend only.
- Career totals on Korean cards describe the horse on the day of download, not on race day. They are never used.
- Jeju racing uses small Jeju and Halla horses. It is stored as pony racing and never mixed with thoroughbreds.
- Two past Jeju races (13 and 20 December 2025, race 6) have no result in the copy. They are left out of every test.
