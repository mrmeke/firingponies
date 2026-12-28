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

from ..orm import OddsKind, PoolType, RaceStatus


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
    odds: list[OddsRecord] = field(default_factory=list)
    pools: list[PoolRecord] = field(default_factory=list)
    sectionals: list[SectionalRecord] = field(default_factory=list)


@dataclass
class PayoutRecord:
    pool_type: PoolType
    combination: str
    return_per_unit: float
    known_at: datetime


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
    status: RaceStatus = RaceStatus.SCHEDULED
    result_known_at: datetime | None = None
    result_known_at_imputed: bool = False
    payouts: list[PayoutRecord] = field(default_factory=list)
    ratings: list[RatingRecord] = field(default_factory=list)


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

    def __init__(self) -> None:
        self.notes: list[QualityNote] = []  # problems found while parsing
        self.documents: list[tuple[str, bytes]] = []  # (location, payload) for provenance hashing

    def note(self, check_name: str, severity: str, detail: str, affected: int = 1) -> None:
        self.notes.append(QualityNote(check_name, severity, detail, affected))


class RaceProvider(Provider):
    @abstractmethod
    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        """Yield races whose post time falls in [since, until)."""


class NewsProvider(Provider):
    @abstractmethod
    def fetch_news(self) -> Iterable[NewsRecord]: ...


class WeatherProvider(Provider):
    @abstractmethod
    def fetch_forecast(self, latitude: float, longitude: float) -> Iterable[ForecastRecord]: ...
