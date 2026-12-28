# 11. Source and licensing register

Written by `fp sources`. Edit `backend/src/firingponies/ingest/register.py`, not this page.

**Authorisation.** Platform owner's statement, 28 December 2026: authorised by all data providers. Recorded as stated; no written agreement has been seen. It does not replace a key, an export or a paywall. It is recorded against every source except those whose own terms refuse reuse.

Reliability runs from 1 (poor) to 5 (the racing authority itself).

| Source | Covers | Reliability | Races held | Status |
|---|---|---:|---:|---|
| [Korea Racing Authority open data (official API)](#kra) | South Korea: Seoul, Jeju, Busan-Gyeongnam, Yeongcheon | 5 | 0 | connector written, needs a key |
| [Public copy of KRA open data](#kra_copy) | South Korea: Seoul, Jeju, Busan-Gyeongnam, Yeongcheon | 4 | 13,172 | in the database |
| [French racing archive (PMU records, unofficial copy)](#pmu_history) | France, all tracks | 4 | 56,271 | in the database |
| [World racing results, 2015 on (Kaggle)](#world_results) | Britain and Ireland in full; major races in about 30 other countries | 3 | 103,912 | in the database |
| [ohenery R package race data](#ohenery) | USA, 64 tracks | 3 | 4,484 | in the database |
| [US Triple Crown races 2024 to 2026 (supplied by the owner)](#triple_crown) | USA: Churchill Downs, Pimlico, Saratoga | 4 | 9 | in the database |
| [Regional stakes pack (supplied by the owner)](#regional_index) | USA, Canada, Japan, Britain, Ireland, UAE, France, Saudi Arabia | 2 | 125 | in the database |
| [30 Beyer, Equibase and Brisnet ratings (supplied by the owner)](#supplied_ratings) | USA: Triple Crown runners | 4 | 0 | in the database |
| [Your own CSV files](#csv_bundle) | any | n/a | 0 | connector works, nothing loaded |
| [US National Weather Service](#nws) | USA | 5 | 0 | connector works, nothing loaded |
| [Racing news feeds](#rss) | any | 3 | 0 | connector works, nothing loaded |
| [Equibase](#equibase) | USA and Canada, every track | 5 | 0 | needs files or a feed from the provider |
| [Equibase 2023 research dataset](#equibase_2023) | USA and Canada, every track | 5 | 0 | needs files or a feed from the provider |
| [Daily Racing Form](#drf) | USA and Canada | 4 | 0 | needs files or a feed from the provider |
| [The Racing API](#racing_api) | Britain, Ireland, Hong Kong; some North America | 3 | 0 | connector written, needs a key |
| [NAR Japan (keiba.go.jp)](#nar_japan) | Japan, regional tracks | 5 | 0 | needs files or a feed from the provider |
| [Racing Queensland open data](#racing_queensland) | Australia: Queensland | 5 | 0 | reachable, not loaded yet |
| [Betfair Australia and New Zealand data](#betfair_anz) | Australia, New Zealand | 4 | 0 | reachable, not loaded yet |
| [Hong Kong results on GitHub](#hk_scrape) | Hong Kong | 3 | 0 | reachable, not loaded yet |
| [Hong Kong 1979 to 2018 and Singapore 2002 to 2018](#hk_sg_history) | Hong Kong, Singapore | 3 | 0 | reachable, not loaded yet |
| [Victorian harness racing open data](#vic_harness) | Australia: Victoria | 3 | 0 | reachable, not loaded yet |
| [Swedish trotting on GitHub](#sweden_trot) | Sweden | 3 | 0 | must not be used |
| [hippique-lab-data](#hippique_lab) | France | 3 | 0 | must not be used |
| [FanDuel Racing, TVG, TwinSpires, NYRA websites](#betting_sites) | USA | 4 | 0 | needs files or a feed from the provider |

<a id="kra"></a>

## Korea Racing Authority open data (official API)

- **Address**: https://www.data.go.kr/data/15063979/openapi.do
- **Licence**: No restriction on use, as stated on each dataset page
- **Places**: South Korea: Seoul, Jeju, Busan-Gyeongnam, Yeongcheon
- **Racing**: thoroughbred, pony
- **Dates available**: January 2024 on is the backfill target
- **Fields**: cards, results, sectionals, weights, body weights, ratings, confirmed dividends, pool sales, going, profiles
- **Updated**: after each race day; cards before
- **Cost**: free
- **Restrictions**: 3,000 calls a day per service on a development key. No live odds.
- **Reliability**: 5 of 5. The racing authority itself
- **Status**: Connector written, needs a key. Client, backfill and tests are written. Nothing downloaded: KRA_API_KEY is not set. See docs/10-korea.md.

<a id="kra_copy"></a>

## Public copy of KRA open data

- **Address**: https://github.com/Purplusnow/horse.koreanblog.xyz
- **Licence**: The repository states none. The underlying KRA data is unrestricted.
- **Places**: South Korea: Seoul, Jeju, Busan-Gyeongnam, Yeongcheon
- **Racing**: thoroughbred, pony
- **Dates available**: August 2021 to December 2026
- **Fields**: cards, results, sectionals, weights, body weights, ratings, win dividends
- **Updated**: irregular
- **Cost**: free
- **Restrictions**: Stand-in until the official download runs, then replaced race by race.
- **Reliability**: 4 of 5. Its tables match the original KRA records it includes for 1,258 races, but it is still a copy
- **Status**: In the database: 13,172 races, 2021-08-08 to 2026-12-27.

<a id="pmu_history"></a>

## French racing archive (PMU records, unofficial copy)

- **Address**: https://huggingface.co/datasets/annaelmoussa/horse-racing-france
- **Licence**: Listed as 'other', with no terms given
- **Places**: France, all tracks
- **Racing**: harness, thoroughbred, jumps, arabian
- **Dates available**: January 2014 to 5 May 2026
- **Fields**: cards, results, trotting times, odds about 30 minutes before the race and at the off, official dividends
- **Updated**: none; a fixed archive
- **Cost**: free
- **Restrictions**: Do not redistribute. Loaded from January 2022.
- **Reliability**: 4 of 5. Original PMU records, passed on by a third party
- **Status**: In the database: 56,271 races, 2022-01-01 to 2026-05-05.

<a id="world_results"></a>

## World racing results, 2015 on (Kaggle)

- **Address**: https://www.kaggle.com/datasets/deltaromeo/horse-racing-results-ukireland-2015-2025
- **Licence**: CDLA-Sharing 1.0, as declared by the uploader. Collected from Racing Post, whose own terms restrict reuse.
- **Places**: Britain and Ireland in full; major races in about 30 other countries
- **Racing**: thoroughbred, jumps
- **Dates available**: January 2015 to December 2026; most other countries end October 2025
- **Fields**: cards, results, winner's time, margins, weights, official ratings, starting price
- **Updated**: irregular
- **Cost**: free
- **Restrictions**: Do not redistribute. Racing Post ratings and comments are left out. Loaded from January 2021.
- **Reliability**: 3 of 5. Consistent fields and one winner in 99.9% of races, but collected by a third party
- **Status**: In the database: 103,912 races, 2015-01-01 to 2026-12-22.

<a id="ohenery"></a>

## ohenery R package race data

- **Address**: https://github.com/shabbychef/ohenery
- **Licence**: LGPL-3 for the package. The origin of the data is not stated.
- **Places**: USA, 64 tracks
- **Racing**: thoroughbred, harness
- **Dates available**: 4 to 25 March 2019
- **Fields**: fields, morning line, final win, place and show pools, first three
- **Updated**: none
- **Cost**: free
- **Restrictions**: Research only. Not committed to the repository.
- **Reliability**: 3 of 5. Pools add up, but the package says of its source: 'Don't ask'
- **Status**: In the database: 4,484 races, 2019-03-04 to 2019-03-24.

<a id="triple_crown"></a>

## US Triple Crown races 2024 to 2026 (supplied by the owner)

- **Licence**: CC BY-SA 4.0 (Wikipedia)
- **Places**: USA: Churchill Downs, Pimlico, Saratoga
- **Racing**: thoroughbred
- **Dates available**: 2024 to 2026
- **Fields**: full results, odds, payouts
- **Updated**: yearly
- **Cost**: free
- **Restrictions**: Attribution and share-alike
- **Reliability**: 4 of 5. Complete fields; payouts match odds in all nine races
- **Status**: In the database: 9 races, 2024-05-04 to 2026-06-06.

<a id="regional_index"></a>

## Regional stakes pack (supplied by the owner)

- **Licence**: CC BY-SA 4.0 (Wikipedia)
- **Places**: USA, Canada, Japan, Britain, Ireland, UAE, France, Saudi Arabia
- **Racing**: thoroughbred
- **Dates available**: 2024 to 2026
- **Fields**: winners or first few finishers only
- **Updated**: none
- **Cost**: free
- **Restrictions**: Incomplete fields. Kept as history, never used to train or bet.
- **Reliability**: 2 of 5. 125 races with top finishers only and 54 with a winner and a year
- **Status**: In the database: 125 races, 2024-01-01 to 2026-04-11.

<a id="supplied_ratings"></a>

## 30 Beyer, Equibase and Brisnet ratings (supplied by the owner)

- **Licence**: Proprietary to each publisher
- **Places**: USA: Triple Crown runners
- **Racing**: thoroughbred
- **Dates available**: 2024 to 2026
- **Fields**: speed ratings
- **Updated**: none
- **Cost**: supplied
- **Restrictions**: Shown for reference. Never a model input.
- **Reliability**: 4 of 5. Published figures
- **Status**: In the database.
- **Authorisation**: Platform owner's statement, 28 December 2026: holds the rights to these 30 ratings.

<a id="csv_bundle"></a>

## Your own CSV files

- **Licence**: Whatever your licence says
- **Places**: any
- **Racing**: any
- **Dates available**: any
- **Fields**: see docs/08-csv-format.md
- **Updated**: on demand
- **Cost**: none
- **Restrictions**: You vouch for the rights
- **Status**: Connector works, nothing loaded.

<a id="nws"></a>

## US National Weather Service

- **Address**: https://www.weather.gov/documentation/services-web-api
- **Licence**: Open data, free for any purpose
- **Places**: USA
- **Racing**: any
- **Dates available**: forecast only
- **Fields**: hourly forecast at the track
- **Updated**: hourly
- **Cost**: free
- **Restrictions**: Undisclosed rate limit
- **Reliability**: 5 of 5. Government service
- **Status**: Connector works, nothing loaded. Runs when an upcoming US race is loaded. None is.

<a id="rss"></a>

## Racing news feeds

- **Licence**: Set by each publisher
- **Places**: any
- **Racing**: any
- **Dates available**: recent items
- **Fields**: headline, short summary, link, time published
- **Updated**: every 15 minutes
- **Cost**: free
- **Restrictions**: Headline and link only, never the article
- **Reliability**: 3 of 5. Depends on the publisher; each claim is labelled
- **Status**: Connector works, nothing loaded. No feed is switched on. You choose feeds after reading their terms.

<a id="equibase"></a>

## Equibase

- **Address**: https://www.equibase.com/about/terms.cfm
- **Licence**: Commercial. Terms bar automated access.
- **Places**: USA and Canada, every track
- **Racing**: thoroughbred, quarter horse, arabian
- **Dates available**: many years; not confirmed
- **Fields**: entries, results, charts, sectionals
- **Updated**: daily
- **Cost**: paid
- **Restrictions**: Needs a data feed or an export
- **Reliability**: 5 of 5. Official US records
- **Status**: Needs files or a feed from the provider. The best source for the regional US tracks. Ask for an authorised feed or export and load it as CSV.

<a id="equibase_2023"></a>

## Equibase 2023 research dataset

- **Address**: https://www.bloodhorse.com/horse-racing/articles/275557/equibase-announces-availability-of-dataset-for-research
- **Licence**: For research and development; full terms not seen
- **Places**: USA and Canada, every track
- **Racing**: thoroughbred
- **Dates available**: 2023
- **Fields**: past performances and result charts for a full year
- **Updated**: none
- **Cost**: free after registration
- **Restrictions**: You must register
- **Reliability**: 5 of 5. Official US records
- **Status**: Needs files or a feed from the provider. The best free step for US data. Whether it is still offered is not confirmed.

<a id="drf"></a>

## Daily Racing Form

- **Address**: https://www.drf.com
- **Licence**: Subscriber agreement, not read
- **Places**: USA and Canada
- **Racing**: thoroughbred
- **Dates available**: current
- **Fields**: past performances, Beyer figures
- **Updated**: daily
- **Cost**: paid
- **Restrictions**: Needs an agreement or export
- **Reliability**: 4 of 5. Licensed publisher
- **Status**: Needs files or a feed from the provider.

<a id="racing_api"></a>

## The Racing API

- **Address**: https://www.theracingapi.com
- **Licence**: Commercial terms, not read
- **Places**: Britain, Ireland, Hong Kong; some North America
- **Racing**: thoroughbred, jumps
- **Dates available**: current plus history
- **Fields**: cards, results, odds
- **Updated**: daily
- **Cost**: free tier reported, paid tiers
- **Restrictions**: Needs an account
- **Reliability**: 3 of 5. Commercial aggregator; not tested
- **Status**: Connector written, needs a key. No connector until its specification has been read.

<a id="nar_japan"></a>

## NAR Japan (keiba.go.jp)

- **Address**: https://www.keiba.go.jp
- **Licence**: Site terms
- **Places**: Japan, regional tracks
- **Racing**: thoroughbred
- **Dates available**: current plus history
- **Fields**: cards, results, odds
- **Updated**: daily
- **Cost**: free
- **Restrictions**: The site asks robots not to fetch its download pages
- **Reliability**: 5 of 5. Racing authority
- **Status**: Needs files or a feed from the provider. Files you download by hand can be loaded as CSV.

<a id="racing_queensland"></a>

## Racing Queensland open data

- **Address**: https://www.racingqueensland.com.au
- **Licence**: Not confirmed
- **Places**: Australia: Queensland
- **Racing**: thoroughbred, harness
- **Dates available**: not confirmed
- **Fields**: results
- **Updated**: not confirmed
- **Cost**: free
- **Reliability**: 5 of 5. Racing authority
- **Status**: Reachable, not loaded yet. The published open-data page returned 'not found'. The current address is still to be found.

<a id="betfair_anz"></a>

## Betfair Australia and New Zealand data

- **Address**: https://github.com/betfair-datascientists
- **Licence**: Published by Betfair for modelling; terms to be read
- **Places**: Australia, New Zealand
- **Racing**: thoroughbred, harness
- **Dates available**: several years
- **Fields**: exchange prices, results
- **Updated**: periodic
- **Cost**: free
- **Restrictions**: Exchange prices, not pool dividends
- **Reliability**: 4 of 5. Published by the exchange
- **Status**: Reachable, not loaded yet.

<a id="hk_scrape"></a>

## Hong Kong results on GitHub

- **Address**: https://github.com/sleepingarhat/tianxi-racing
- **Licence**: No data licence. Collected from the Hong Kong Jockey Club website.
- **Places**: Hong Kong
- **Racing**: thoroughbred
- **Dates available**: several years
- **Fields**: results, sectionals, dividends
- **Updated**: irregular
- **Cost**: free
- **Restrictions**: A software licence would not cover this data
- **Reliability**: 3 of 5. Collected by a third party
- **Status**: Reachable, not loaded yet. Hong Kong races are covered in part by world_results.

<a id="hk_sg_history"></a>

## Hong Kong 1979 to 2018 and Singapore 2002 to 2018

- **Address**: https://github.com/eprochasson/horserace_data
- **Licence**: No data licence found
- **Places**: Hong Kong, Singapore
- **Racing**: thoroughbred
- **Dates available**: 1979 to 2018
- **Fields**: results
- **Updated**: none
- **Cost**: free
- **Restrictions**: Origin not stated
- **Reliability**: 3 of 5. Collected by a third party
- **Status**: Reachable, not loaded yet. Singapore racing ended in October 2024.

<a id="vic_harness"></a>

## Victorian harness racing open data

- **Address**: https://github.com/bamboostack/au-racing-open-data
- **Licence**: ODC-BY, as declared by its author
- **Places**: Australia: Victoria
- **Racing**: harness
- **Dates available**: recent years
- **Fields**: results
- **Updated**: irregular
- **Cost**: free
- **Restrictions**: Attribution
- **Reliability**: 3 of 5. Third-party collection
- **Status**: Reachable, not loaded yet.

<a id="sweden_trot"></a>

## Swedish trotting on GitHub

- **Address**: https://github.com/jojo-swe/trav-mvp
- **Licence**: Warns that bulk collection breaks the source's terms
- **Places**: Sweden
- **Racing**: harness
- **Dates available**: recent years
- **Fields**: cards, results, odds
- **Updated**: irregular
- **Cost**: free
- **Restrictions**: Bulk collection is barred at source
- **Reliability**: 3 of 5. Third-party collection
- **Status**: Must not be used. Would need an export from the Swedish operator.
- **Authorisation**: not claimed, because the source itself refuses reuse

<a id="hippique_lab"></a>

## hippique-lab-data

- **Address**: https://github.com/fabiensalmon-prog/hippique-lab-data
- **Licence**: Marked private; republication forbidden
- **Places**: France
- **Racing**: all
- **Dates available**: recent years
- **Fields**: cards, results, odds
- **Updated**: daily
- **Cost**: free
- **Restrictions**: The author forbids reuse
- **Reliability**: 3 of 5. Third-party collection
- **Status**: Must not be used. pmu_history covers France.
- **Authorisation**: not claimed, because the source itself refuses reuse

<a id="betting_sites"></a>

## FanDuel Racing, TVG, TwinSpires, NYRA websites

- **Address**: https://fanduel.com/trust
- **Licence**: FanDuel bars unauthorised scripts; the others were not read
- **Places**: USA
- **Racing**: thoroughbred, harness
- **Dates available**: current
- **Fields**: live odds, cards
- **Updated**: live
- **Cost**: account
- **Restrictions**: Automated access barred or unknown
- **Reliability**: 4 of 5. Operators' own data
- **Status**: Needs files or a feed from the provider. No authorised live odds feed is connected, so live odds are unavailable.
