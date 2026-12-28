"""Known providers and the licence gate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..config import get_settings
from .base import Capability, Licence, LicenceError, LicenceStatus, Provider
from .csv_bundle import CsvBundleProvider
from .kra import KraProvider
from .kra_copy import KraCopyProvider
from .nws import NwsProvider
from .ohenery import OheneryProvider
from .pmu_history import PmuHistoryProvider
from .regional_index import RegionalIndexProvider
from .rss import RssProvider
from .triple_crown import TripleCrownProvider
from .world_results import WorldResultsProvider

ADAPTERS: dict[str, type[Provider]] = {
    p.key: p
    for p in (
        OheneryProvider,
        TripleCrownProvider,
        RegionalIndexProvider,
        KraProvider,
        KraCopyProvider,
        PmuHistoryProvider,
        WorldResultsProvider,
        CsvBundleProvider,
        NwsProvider,
        RssProvider,
    )
}


@dataclass(frozen=True)
class Unavailable:
    """A source we know about but have no right, or no verified specification, to call."""

    key: str
    name: str
    capabilities: frozenset[Capability]
    licence: Licence


_RACING = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
_REVIEWED = date(2026, 12, 28)


def _blocked(key: str, name: str, summary: str, url: str | None = None, caps=_RACING) -> Unavailable:
    return Unavailable(key, name, caps, Licence(LicenceStatus.BLOCKED, summary, url, False, None, _REVIEWED))


UNAVAILABLE: dict[str, Unavailable] = {
    u.key: u
    for u in (
        _blocked(
            "equibase",
            "Equibase",
            "Terms bar automated access and resale. Needs a data licence.",
            "https://www.equibase.com/about/terms.cfm",
        ),
        _blocked(
            "equibase_2023",
            "Equibase 2023 research dataset",
            "Free by registration. Add an adapter once you have the files and their terms.",
            "https://www.bloodhorse.com/horse-racing/articles/275557/equibase-announces-availability-of-dataset-for-research",
        ),
        _blocked("drf", "Daily Racing Form", "Subscriber agreement not reviewed. Needs a commercial agreement."),
        _blocked(
            "fanduel_racing",
            "FanDuel Racing / TVG",
            "FanDuel prohibits unauthorised scripts. No public API found.",
            "https://fanduel.com/trust",
        ),
        _blocked("twinspires", "TwinSpires", "Terms not reviewed. No public API found."),
        _blocked("nyra", "NYRA", "Website terms not reviewed. Enter official notices by hand with a link."),
        _blocked(
            "the_racing_api",
            "The Racing API",
            "Paid API with a North America section. Awaiting its official specification, terms and a key.",
            "https://www.theracingapi.com/",
        ),
    )
}


def get_provider(key: str, **kwargs) -> Provider:
    """Return a usable adapter or raise LicenceError explaining why not."""
    if key in UNAVAILABLE:
        raise LicenceError(f"{UNAVAILABLE[key].name}: {UNAVAILABLE[key].licence.summary}")
    if key not in ADAPTERS:
        raise KeyError(f"unknown provider {key!r}")
    cls = ADAPTERS[key]
    settings = get_settings()
    if key not in settings.enabled:
        raise LicenceError(f"{cls.name} is not listed in FP_ENABLED_PROVIDERS")
    if cls.licence.status is LicenceStatus.CAUTION and key not in settings.acknowledged:
        raise LicenceError(f"{cls.name} needs acknowledgement in FP_ACKNOWLEDGED_PROVIDERS. {cls.licence.summary}")
    return cls(**kwargs)


def describe_all() -> list[dict]:
    settings = get_settings()
    rows = []
    for key, p in {**ADAPTERS, **UNAVAILABLE}.items():
        implemented = key in ADAPTERS
        gated = p.licence.status is LicenceStatus.CAUTION and key not in settings.acknowledged
        rows.append(
            {
                "key": key,
                "name": p.name,
                "capabilities": sorted(c.value for c in p.capabilities),
                "implemented": implemented,
                "active": implemented and key in settings.enabled and not gated,
                "licence_status": p.licence.status.value,
                "licence_summary": p.licence.summary,
                "terms_url": p.licence.terms_url,
                "may_redistribute": p.licence.may_redistribute,
                "may_use_commercially": p.licence.may_use_commercially,
                "reviewed_on": p.licence.reviewed_on.isoformat() if p.licence.reviewed_on else None,
            }
        )
    return rows
