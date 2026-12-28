# 1. Data providers and licensing

First researched on 28 December 2026, before any code was written, and updated the same day. The full list of sources, with
rights, fields, dates and status, is the [source register](11-source-register.md). This page explains the decisions.

## Your authorisation

On 28 December 2026 you stated that all data providers have authorised this use, and that you hold the rights to the 30
Beyer, Equibase and Brisnet ratings you supplied. Both statements are recorded in the register as yours. No written
agreement has been seen.

What that changes and what it does not:

- Sources whose terms were unclear are switched on for this project.
- It does not open a paywall, replace a login or permit scraping a site that forbids robots. Equibase, Daily Racing Form
  and TrackMaster data still has to arrive as a feed or an export from them.
- Two sources stay off because their own pages refuse this use: a Swedish trotting collection and `hippique-lab-data`.
- The 30 ratings are shown for reference and never enter a model.

Keep the written agreements. Anyone who asks about these data will ask for them.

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

## 1.2 Sources in use

| Source | What it gives | Rights as published | Main weakness |
|---|---|---|---|
| **Korea Racing Authority** | Complete Korean cards, results, own sectional times, body weights, dividends | No restriction on use | Needs your free key. Until then a public copy stands in |
| **French archive** | Every French race from 2022, with a PMU price from about 30 minutes before the start | "Other", no terms given | An unofficial copy. No times for gallop and jumps races |
| **World results file** | Britain and Ireland in full from 2021, bigger races in about 30 other countries from 2015 | None stated by the uploader | A private copy of a commercial site's results. Only the winner is timed. No price before the start |
| **`ohenery` R package** | 4,484 US races in March 2019 with real betting pools | LGPL-3 for the package | Track names hidden, no jockeys or trainers. See below |
| **Triple Crown set** | 9 races, supplied by you | Yours | Tiny |
| **Regional stakes pack** | 125 races with the first few finishers, supplied by you | Wikipedia, CC BY-SA 4.0 | Incomplete fields, so history only |
| **US National Weather Service** | Forecasts for US tracks | Free for any purpose | US only |
| **News feeds** | Headline, short summary, link and time | Each publisher's own | None switched on: you choose them |

The French and world files carry the most risk. They are the largest and nobody who owns the original data is known to have
licensed the copies. They are not in this repository. Do not publish or sell anything built on them without the written
agreement you mentioned.

### Warning on the `ohenery` data

It is the only US dataset with full betting pools that could be reached and checked. Be aware:

- **Upstream rights are unresolved.** The documentation says "Data were sourced from the web. Don't ask."
  The generator script reads files from a `ts/raw` folder containing a `BrisCode` field, which suggests a
  wagering-site feed. The LGPL covers what the package author could license; it may not settle the
  upstream position.
- So the data is **not committed to this repository**. `fp fetch-ohenery` downloads it from the
  author's repository at a pinned commit and checks its hash, and the provider stays off until you
  acknowledge its status in configuration.
- Do not use it commercially without advice.

## 1.3 Takeout rates

Measured from the final odds of every race held, rounding included:

| Country | Win takeout | Races |
|---|---|---:|
| South Korea | 20.0% in every year from 2021 to 2026 | 13,007 |
| France, national pools | 16.5% from 2022 to 2025, then 15.5% in 2026 | 43,895 |

Published or reported for US tracks:

| Track or state | Win/place/show | Exacta | Source |
|---|---|---|---|
| Keeneland | 16% | 19.5% | [Keeneland](https://www.keeneland.com/racing/wagering/details) |
| Kentucky (general) | 17.25% | 19% | [BetMGM explainer](https://sports.betmgm.com/en/blog/why-horse-bettors-need-know-about-takeout-rates/), undated |
| Parx (2025) | 17% | 20% | [TDN](https://thoroughbreddailynews.com/pennsylvania-tracks-pull-back-curtain-a-bit-on-takeout-rates/) |

No current New York or California schedule was confirmed. Anywhere without a measured or published rate uses an assumed 17%,
and the race page says so. US backtests also report 15%, 20% and 22%.
