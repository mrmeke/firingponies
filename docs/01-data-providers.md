# 1. Data providers and licensing

Researched 2026-12-28, before any code was written.

**How to read the evidence column.** The build environment blocked most racing sites, so several
terms pages could only be seen as search-engine excerpts, and some not at all. Each row says which:

- **Excerpt**: wording seen in a search result for the page, not the full document.
- **Secondary**: reported by trade press or a third party.
- **Not read**: could not be found or opened. Treated as *not permitted* until someone reads it.

Nothing here is legal advice. Read the current terms, or ask the provider, before enabling a source.

## 1.1 Sources named in the brief

| Source | What we found | Evidence | Decision |
|---|---|---|---|
| **Equibase** (website) | Terms bar "any robot, spider, scraper or any other automated means" and limit information to personal use, not for resale or distribution. | Excerpt: [terms](https://www.equibase.com/about/terms.cfm); [DRF on enforcement](https://www.drf.com/news/equibase-website-back-almost-100-percent-following-attacks) | **No scraping.** Licensed feed only. |
| **Equibase 2023 research dataset** | A full year of past-performance data and result charts, free, for "development, research and evaluation". Needs registration with an email address. Usage terms and file format not seen. Whether it is still offered is unconfirmed. | Secondary: [BloodHorse](https://www.bloodhorse.com/horse-racing/articles/275557/equibase-announces-availability-of-dataset-for-research), [FTBOA](https://www.ftboa.com/equibase-offers-dataset-with-full-year-of-complimentary-data) | **Best next step for US data.** You must register; no adapter until real files and their terms are in hand. |
| **Daily Racing Form** | A "Web Site Subscriber Agreement" exists; its text was not found. | Not read | Disabled. Commercial agreement needed. |
| **FanDuel Racing / TVG** | FanDuel's Trust & Safety page says third-party or unauthorised scripts are prohibited. Racing-specific terms not found. No public developer API found. | Excerpt: [trust page](https://fanduel.com/trust) | Disabled. |
| **TwinSpires** | Wagering terms not found. No public developer API found. | Not read | Disabled. |
| **NYRA** | Website terms not found. | Not read | Disabled for data. Its public notices can be entered manually with a link. |
| **Track websites** | Vary by track; none reviewed. | Not read | Disabled by default. Review one at a time. |

Third-party "Equibase scraper" products are widely advertised. They were rejected: paying someone else
to scrape does not cure a terms violation.

## 1.2 Sources that can work

| Source | Provides | Access and terms | Evidence | Status in this repo |
|---|---|---|---|---|
| **The Racing API** | Racecards, results and odds for UK/IRE/HK, plus a North America section (`/v1/north-america/meets`, `/meets/{id}/entries`). HTTP Basic auth. | Paid; one listing shows Free / $19 / $59 / Enterprise, another £24.99. North American depth and storage/redistribution terms unconfirmed. | Secondary: [apis.io mirror of the spec](https://apis.io/apis/the-racing-api/the-racing-api-north-america-api/) | Candidate. Listed in the registry, not implemented until the official spec and terms are read. |
| **National Weather Service** | Forecasts by coordinates (US). | "Open data, free to use for any purpose". Requires a User-Agent; undisclosed rate limit. | Excerpt: [NWS API docs](https://www.weather.gov/documentation/services-web-api) | Implemented. |
| **RSS from trade press** | Headlines, summaries, links. | Publishers offer feeds; terms differ. We store headline, short summary, link and timestamp, never article bodies. | Secondary: [feed listing](https://rss.feedspot.com/horse_racing_rss_feeds/) | Implemented, **no feed enabled by default**. You choose feeds after reading their terms. |
| **`ohenery` R package `race_data`** | 36,418 real starters in 4,486 races at 64 tracks, 4–25 March 2019, with final win/place/show pools, morning line, top-3 finish. | Published on CRAN under LGPL-3. | Read directly: [repository](https://github.com/shabbychef/ohenery) | Implemented, for research validation only. **See warning below.** |
| **CSV bundle** | Anything you are licensed to hold. | Your licence. | n/a | Implemented; documented column format. |

### Warning on the `ohenery` data

It is the only real racing dataset with pari-mutuel pools we could reach and verify, so it is what the
models are validated on. Be aware:

- **Upstream rights are unresolved.** The documentation says "Data were sourced from the web. Don't ask."
  The generator script reads files from a `ts/raw` folder containing a `BrisCode` field, which suggests a
  wagering-site feed. The LGPL covers what the package author could license; it may not settle the
  upstream position.
- So the data is **not committed to this repository**. `fp fetch-ohenery` downloads it from the
  author's repository at a pinned commit and checks its hash, and the provider stays off until you
  acknowledge its status in configuration.
- Do not use it commercially without advice.

## 1.3 Datasets considered and not used

| Dataset | Why not (yet) |
|---|---|
| Kaggle `gdaley/hkracing` (about 6,349 HK races, 79,447 runs, with dividends) | Licence not visible; Kaggle unreachable during the build. The strongest candidate for testing form, jockey, trainer and speed features. |
| Kaggle `jeffreymuller` HK 2013–2020 | Licence not visible. |
| Betfair historical / BSP files | Real exchange prices, but exchange odds are not pari-mutuel. Terms not read. |

## 1.4 Takeout rates used as assumptions

| Track or state | Win/place/show | Exacta | Source |
|---|---|---|---|
| Keeneland | 16% | 19.5% | [Keeneland](https://www.keeneland.com/racing/wagering/details) |
| Kentucky (general) | 17.25% | 19% | [BetMGM explainer](https://sports.betmgm.com/en/blog/why-horse-bettors-need-know-about-takeout-rates/), undated |
| Parx (2025) | 17% | 20% | [TDN](https://thoroughbreddailynews.com/pennsylvania-tracks-pull-back-curtain-a-bit-on-takeout-rates/) |

No current New York or California schedule was confirmed. The code stores takeout per track with a source
and an `is_assumption` flag, and backtests report a sensitivity range instead of one figure.
