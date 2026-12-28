"""Provider contract.

An adapter turns one source into canonical records. It never touches the database and never decides
what the application does with the data. Every adapter carries its licence position, and the registry
refuses to hand out one whose licence has not been settled.
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from ..orm import Coverage, Discipline, OddsKind, PoolType, RaceStatus


class Capability(enum.StrEnum):
    RACES = "races"
    RESULTS = "results"
    ODDS = "odds"
    NEWS = "news"
    WEATHER = "weather"


class LicenceStatus(enum.StrEnum):
    ALLOWED = "allowed"  # terms read or public domain; safe for the stated use
    CAUTION = "caution"  # usable only after the operator acknowledges an open question
    BLOCKED = "blocked"  # terms forbid it or were not found; no fetch code exists


@dataclass(frozen=True)
class Licence:
    status: LicenceStatus
    summary: str
    terms_url: str | None = None
    may_redistribute: bool = False
    may_use_commercially: bool | None = None  # None = unknown
    reviewed_on: date | None = None


class LicenceError(RuntimeError):
    pass


@dataclass
class OddsRecord:
    kind: OddsKind
    decimal_odds: float
    captured_at: datetime
    captured_at_imputed: bool = False


@dataclass
class PoolRecord:
    pool_type: PoolType
    amount: float
    is_final: bool
    captured_at: datetime


@dataclass
class SectionalRecord:
    call_index: int
    distance_yards: float | None = None
    elapsed_s: float | None = None
    position: int | None = None


@dataclass
class RunnerRecord:
    horse_id: str
    horse_name: str
    known_at: datetime
    known_at_imputed: bool = False
    program_number: str | None = None
    post_position: int | None = None
    age: int | None = None
    sex: str | None = None
    weight_lbs: float | None = None
    official_rating: float | None = None
    body_weight_kg: float | None = None
    body_weight_change_kg: float | None = None
    owner_id: str | None = None
    owner_name: str | None = None
    medication: str | None = None
    equipment: str | None = None
    jockey_id: str | None = None
    jockey_name: str | None = None
    trainer_id: str | None = None
    trainer_name: str | None = None
    sire: str | None = None
    dam: str | None = None
    damsire: str | None = None
    scratched_at: datetime | None = None
    has_result: bool = False
    finish_position: int | None = None  # with has_result, None = unplaced, position unknown
    finish_time_s: float | None = None
    beaten_lengths: float | None = None
    dead_heat: bool = False
    outcome: str | None = None
    odds: list[OddsRecord] = field(default_factory=list)
    pools: list[PoolRecord] = field(default_factory=list)
    sectionals: list[SectionalRecord] = field(default_factory=list)
    own_distance_yards: int | None = None  # only where this runner went a different distance, as in trotting


@dataclass
class PayoutRecord:
    pool_type: PoolType
    combination: str
    return_per_unit: float
    known_at: datetime


@dataclass
class PoolTotalRecord:
    pool_name: str
    amount: float
    is_final: bool
    captured_at: datetime
    currency: str | None = None


@dataclass
class RatingRecord:
    source: str
    metric: str
    value: float
    published_before_race: bool
    known_at: datetime
    horse_id: str | None = None  # None = a rating of the race itself
    known_at_imputed: bool = False
    source_url: str | None = None
    notes: str | None = None


@dataclass
class RaceRecord:
    race_id: str
    track_id: str
    track_name: str
    race_date: date
    post_time: datetime
    breed: str
    known_at: datetime
    runners: list[RunnerRecord]
    discipline: Discipline  # no default: a source must say what kind of racing this is
    coverage: Coverage  # no default: a source must say whether the field is complete
    official_starters: int | None = None
    actual_start: datetime | None = None
    weather: str | None = None
    currency: str | None = None
    claiming_price: float | None = None
    restrictions: str | None = None
    pool_reach: str | None = None  # national | regional | local
    source_url: str | None = None
    pool_totals: list[PoolTotalRecord] = field(default_factory=list)
    known_at_imputed: bool = False
    race_number: int | None = None
    track_country: str | None = None
    track_anonymised: bool = False
    timezone_uncertain: bool = False
    surface: str | None = None
    distance_yards: int | None = None
    going: str | None = None
    race_class: str | None = None
    class_level: float | None = None
    purse: float | None = None
    first_prize: float | None = None
    status: RaceStatus = RaceStatus.SCHEDULED
    result_known_at: datetime | None = None
    result_known_at_imputed: bool = False
    payouts: list[PayoutRecord] = field(default_factory=list)
    ratings: list[RatingRecord] = field(default_factory=list)


@dataclass
class ReferenceRecord:
    """A finisher from a race too incomplete to store as a race."""

    external_id: str
    race_name: str
    race_year: int
    track_name: str
    horse_name: str
    finish_position: int
    country: str | None = None
    surface: str | None = None
    distance_yards: int | None = None
    race_class: str | None = None
    jockey: str | None = None
    trainer: str | None = None
    finish_time_s: float | None = None
    source_url: str | None = None


@dataclass
class QualityNote:
    check_name: str
    severity: str
    detail: str
    affected: int = 1


@dataclass
class NewsRecord:
    url: str
    source: str
    source_is_official: bool
    title: str
    summary: str | None
    published_at: datetime | None


@dataclass
class ForecastRecord:
    valid_from: datetime
    valid_to: datetime
    issued_at: datetime
    temperature_f: float | None
    precip_probability: float | None
    wind: str | None
    summary: str | None
    source_url: str


class Provider(ABC):
    key: str
    name: str
    capabilities: frozenset[Capability]
    licence: Licence
    writes_as: str | None = None  # store races under another provider, for a stand-in that it will replace
    identity: str | None = None  # providers that share an identity share horses, people and tracks

    def __init__(self) -> None:
        self.notes: list[QualityNote] = []  # problems found while parsing
        self.documents: list[tuple[str, bytes]] = []  # (location, payload) for provenance hashing
        self.files: list[tuple[str, Path]] = []  # the same for large files already in the data folder

    def note(self, check_name: str, severity: str, detail: str, affected: int = 1) -> None:
        self.notes.append(QualityNote(check_name, severity, detail, affected))


class RaceProvider(Provider):
    # Minutes between updates by the worker. None means a fixed archive that is loaded once, by hand.
    refresh_minutes: int | None = None

    @abstractmethod
    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        """Yield races whose post time falls in [since, until)."""

    def fetch_reference(self) -> Iterable[ReferenceRecord]:
        """Yield results too incomplete to be races. Most sources have none."""
        return ()


class NewsProvider(Provider):
    @abstractmethod
    def fetch_news(self) -> Iterable[NewsRecord]: ...


class WeatherProvider(Provider):
    @abstractmethod
    def fetch_forecast(self, latitude: float, longitude: float) -> Iterable[ForecastRecord]: ...
