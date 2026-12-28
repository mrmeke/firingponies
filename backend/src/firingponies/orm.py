"""Database schema. See docs/03-architecture.md for the reasoning.

``known_at`` is the moment a fact could first have been used in a decision. It is not when the event
happened and not when we ingested it.
"""

from __future__ import annotations

import enum
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

TS = DateTime(timezone=True)
MONEY = Numeric(12, 2)


class Base(DeclarativeBase):
    pass


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, native_enum=False, values_callable=lambda x: [m.value for m in x], length=24)


class OddsKind(enum.StrEnum):
    MORNING_LINE = "morning_line"  # track handicapper's estimate; nobody pays this price
    INDICATIVE = "indicative"  # live tote or fixed quote before the off; will change
    FINAL = "final"  # after betting closed; not knowable when betting


class PoolType(enum.StrEnum):
    WIN = "win"
    PLACE = "place"  # first two in North America; first three in Korea, or two in fields of seven or fewer
    SHOW = "show"
    EXACTA = "exacta"
    TRIFECTA = "trifecta"
    QUINELLA = "quinella"  # first two, either order
    QUINELLA_PLACE = "quinella_place"  # any two of the placed horses
    TRIO = "trio"  # first three, any order


class EntryStatus(enum.StrEnum):
    ENTERED = "entered"
    SCRATCHED = "scratched"


class RaceStatus(enum.StrEnum):
    SCHEDULED = "scheduled"
    OFFICIAL = "official"
    CANCELLED = "cancelled"


class Coverage(enum.StrEnum):
    """How much of the field a source gives us. Only COMPLETE races may train or test a model."""

    COMPLETE = "complete"  # every starter is listed
    TOP_FINISHERS = "top_finishers"  # losers are missing, so nothing can be learned about chances
    UNVERIFIED = "unverified"  # the runner count does not match the official one, or cannot be checked


class Discipline(enum.StrEnum):
    """Never mixed in one model: times, fields and betting behave differently."""

    THOROUGHBRED = "thoroughbred"
    QUARTER_HORSE = "quarter_horse"
    HARNESS = "harness"
    PONY = "pony"
    JUMPS = "jumps"
    ARABIAN = "arabian"
    OTHER = "other"


class Verification(enum.StrEnum):
    OFFICIAL = "official"  # stated by a track, regulator or racing office
    REPORTED = "reported"  # stated as fact by a publication
    RUMOR = "rumor"  # hedged or attributed to unnamed sources


class BetStatus(enum.StrEnum):
    OPEN = "open"
    WON = "won"
    LOST = "lost"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"


# --- reference -----------------------------------------------------------------------------------


class Track(Base):
    __tablename__ = "tracks"
    __table_args__ = (UniqueConstraint("provider", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(3))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    timezone: Mapped[str | None] = mapped_column(String(64))
    anonymised: Mapped[bool] = mapped_column(Boolean, default=False)


class Meeting(Base):
    """One day's racing at one track."""

    __tablename__ = "meetings"
    __table_args__ = (UniqueConstraint("track_id", "meeting_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))
    meeting_date: Mapped[date] = mapped_column(Date, index=True)
    weather: Mapped[str | None] = mapped_column(String(80))


class TakeoutSchedule(Base):
    __tablename__ = "takeout_schedules"
    __table_args__ = (CheckConstraint("rate >= 0 AND rate < 1", name="ck_takeout_rate"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int | None] = mapped_column(ForeignKey("tracks.id"))  # null = default
    pool_type: Mapped[PoolType] = mapped_column(_enum(PoolType, "pool_type"))
    rate: Mapped[float] = mapped_column(Float)
    breakage_unit: Mapped[float] = mapped_column(Float, default=0.10)  # per $1 staked
    minimum_return: Mapped[float] = mapped_column(Float, default=1.05)  # per $1, winning ticket
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    source_url: Mapped[str | None] = mapped_column(Text)
    is_assumption: Mapped[bool] = mapped_column(Boolean, default=True)


class Horse(Base):
    __tablename__ = "horses"
    __table_args__ = (UniqueConstraint("provider", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120), index=True)
    sire: Mapped[str | None] = mapped_column(String(120))
    dam: Mapped[str | None] = mapped_column(String(120))
    damsire: Mapped[str | None] = mapped_column(String(120))
    birth_year: Mapped[int | None] = mapped_column(Integer)


class Person(Base):
    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("provider", "role", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    role: Mapped[str] = mapped_column(String(12))  # jockey | trainer | owner
    external_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120))


# --- racing --------------------------------------------------------------------------------------


class Race(Base):
    __tablename__ = "races"
    __table_args__ = (
        UniqueConstraint("provider", "external_id"),
        Index("ix_races_post_time", "post_time"),
        Index("ix_races_date_track", "race_date", "track_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(80))
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))
    meeting_id: Mapped[int | None] = mapped_column(ForeignKey("meetings.id"), index=True)
    race_date: Mapped[date] = mapped_column(Date)
    race_number: Mapped[int | None] = mapped_column(Integer)
    post_time: Mapped[datetime] = mapped_column(TS)
    timezone_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    actual_start: Mapped[datetime | None] = mapped_column(TS)
    breed: Mapped[str] = mapped_column(String(20))
    discipline: Mapped[Discipline] = mapped_column(_enum(Discipline, "discipline"), index=True)
    coverage: Mapped[Coverage] = mapped_column(_enum(Coverage, "coverage"), index=True)
    official_starters: Mapped[int | None] = mapped_column(Integer)  # as the source states it
    surface: Mapped[str | None] = mapped_column(String(20))
    distance_yards: Mapped[int | None] = mapped_column(Integer)
    going: Mapped[str | None] = mapped_column(String(40))
    race_class: Mapped[str | None] = mapped_column(String(80))
    class_level: Mapped[float | None] = mapped_column(Float)  # numeric scale, provider-specific
    purse: Mapped[float | None] = mapped_column(Float)
    first_prize: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    claiming_price: Mapped[float | None] = mapped_column(Float)
    restrictions: Mapped[str | None] = mapped_column(String(200))  # age, sex, state-bred, rating band
    pool_reach: Mapped[str | None] = mapped_column(String(12))  # national | regional | local, where bets are taken
    source_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[RaceStatus] = mapped_column(_enum(RaceStatus, "race_status"), default=RaceStatus.SCHEDULED)
    known_at: Mapped[datetime] = mapped_column(TS)
    known_at_imputed: Mapped[bool] = mapped_column(Boolean, default=False)

    track: Mapped[Track] = relationship()
    entries: Mapped[list[Entry]] = relationship(back_populates="race", order_by="Entry.post_position")


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = (UniqueConstraint("race_id", "horse_id"), Index("ix_entries_horse", "horse_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"))
    horse_id: Mapped[int] = mapped_column(ForeignKey("horses.id"))
    jockey_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"), index=True)
    trainer_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"), index=True)
    program_number: Mapped[str | None] = mapped_column(String(8))
    post_position: Mapped[int | None] = mapped_column(Integer)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(4))
    weight_lbs: Mapped[float | None] = mapped_column(Float)
    official_rating: Mapped[float | None] = mapped_column(Float)  # the authority's own scale; not comparable abroad
    body_weight_kg: Mapped[float | None] = mapped_column(Float)
    body_weight_change_kg: Mapped[float | None] = mapped_column(Float)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"))
    own_distance_yards: Mapped[int | None] = mapped_column(Integer)  # set where it differs from the race distance
    medication: Mapped[str | None] = mapped_column(String(20))
    equipment: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[EntryStatus] = mapped_column(_enum(EntryStatus, "entry_status"), default=EntryStatus.ENTERED)
    scratched_at: Mapped[datetime | None] = mapped_column(TS)
    known_at: Mapped[datetime] = mapped_column(TS)
    known_at_imputed: Mapped[bool] = mapped_column(Boolean, default=False)

    race: Mapped[Race] = relationship(back_populates="entries")
    horse: Mapped[Horse] = relationship()
    jockey: Mapped[Person | None] = relationship(foreign_keys=[jockey_id])
    trainer: Mapped[Person | None] = relationship(foreign_keys=[trainer_id])
    result: Mapped[Result | None] = relationship(back_populates="entry", uselist=False)


class EntryChange(Base):
    """Append-only history of scratches, rider, equipment, medication and surface changes."""

    __tablename__ = "entry_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    known_at: Mapped[datetime] = mapped_column(TS)
    source: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str | None] = mapped_column(Text)


class Result(Base):
    __tablename__ = "results"
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    finish_position: Mapped[int | None] = mapped_column(Integer)  # null = known only to be unplaced
    finish_time_s: Mapped[float | None] = mapped_column(Float)
    beaten_lengths: Mapped[float | None] = mapped_column(Float)
    dead_heat: Mapped[bool] = mapped_column(Boolean, default=False)
    outcome: Mapped[str | None] = mapped_column(String(20))  # why there is no position: fell, disqualified...
    known_at: Mapped[datetime] = mapped_column(TS)
    known_at_imputed: Mapped[bool] = mapped_column(Boolean, default=False)
    entry: Mapped[Entry] = relationship(back_populates="result")


class Sectional(Base):
    __tablename__ = "sectionals"
    __table_args__ = (UniqueConstraint("entry_id", "call_index"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    call_index: Mapped[int] = mapped_column(Integer)
    distance_yards: Mapped[float | None] = mapped_column(Float)
    elapsed_s: Mapped[float | None] = mapped_column(Float)
    position: Mapped[int | None] = mapped_column(Integer)


class Rating(Base):
    """Third-party ratings, for display only. Nothing in features/ or ml/ may read this table.

    The ones held were picked after the races, mostly for horses that won, so even a rating published
    beforehand says who won just by being there. ``entry_id`` is null for a rating of the race itself.
    """

    __tablename__ = "ratings"
    __table_args__ = (
        UniqueConstraint(
            "race_id", "entry_id", "source", "metric", name="uq_ratings_item", postgresql_nulls_not_distinct=True
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(80))
    metric: Mapped[str] = mapped_column(String(60))
    value: Mapped[float] = mapped_column(Float)
    published_before_race: Mapped[bool] = mapped_column(Boolean)
    known_at: Mapped[datetime] = mapped_column(TS)
    known_at_imputed: Mapped[bool] = mapped_column(Boolean, default=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)


class TrackVariant(Base):
    """How fast or slow a surface ran on one day, estimated from that day's results."""

    __tablename__ = "track_variants"
    __table_args__ = (UniqueConstraint("track_id", "race_date", "surface", "discipline", "method"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))
    race_date: Mapped[date] = mapped_column(Date)
    surface: Mapped[str] = mapped_column(String(20))
    discipline: Mapped[Discipline] = mapped_column(_enum(Discipline, "discipline"))
    value: Mapped[float] = mapped_column(Float)  # points; positive = faster than normal
    std_error: Mapped[float] = mapped_column(Float)
    races: Mapped[int] = mapped_column(Integer)
    known_at: Mapped[datetime] = mapped_column(TS)
    method: Mapped[str] = mapped_column(String(20))


class OwnRating(Base):
    """Our own ratings. See docs/09-ratings.md for each formula.

    ``stage`` keeps two things apart: "performance" rates a run after it happened, and "prerace" is what
    earlier runs said before this one. Only prerace rows may be used to forecast the same race.
    """

    __tablename__ = "own_ratings"
    __table_args__ = (
        UniqueConstraint("entry_id", "stage", "metric", "method"),
        CheckConstraint("stage IN ('performance', 'prerace')", name="ck_rating_stage"),
        CheckConstraint("sample_size > 0", name="ck_rating_has_data"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(12))
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[float] = mapped_column(Float)
    std_error: Mapped[float | None] = mapped_column(Float)
    sample_size: Mapped[int] = mapped_column(Integer)
    known_at: Mapped[datetime] = mapped_column(TS)
    method: Mapped[str] = mapped_column(String(20))


class ReferenceResult(Base):
    """Results too incomplete to be a race: winner only, with no date. Never used in modelling."""

    __tablename__ = "reference_results"
    __table_args__ = (UniqueConstraint("provider", "external_id", "horse_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(120))
    race_name: Mapped[str] = mapped_column(String(160))
    race_year: Mapped[int] = mapped_column(Integer)
    track_name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(3))
    surface: Mapped[str | None] = mapped_column(String(20))
    distance_yards: Mapped[int | None] = mapped_column(Integer)
    race_class: Mapped[str | None] = mapped_column(String(80))
    horse_name: Mapped[str] = mapped_column(String(120), index=True)
    jockey: Mapped[str | None] = mapped_column(String(120))
    trainer: Mapped[str | None] = mapped_column(String(120))
    finish_position: Mapped[int] = mapped_column(Integer)
    finish_time_s: Mapped[float | None] = mapped_column(Float)
    source_url: Mapped[str | None] = mapped_column(Text)


class Workout(Base):
    __tablename__ = "workouts"
    __table_args__ = (UniqueConstraint("horse_id", "work_date", "distance_yards"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    horse_id: Mapped[int] = mapped_column(ForeignKey("horses.id", ondelete="CASCADE"))
    work_date: Mapped[date] = mapped_column(Date)
    track_name: Mapped[str | None] = mapped_column(String(120))
    distance_yards: Mapped[int] = mapped_column(Integer)
    time_s: Mapped[float | None] = mapped_column(Float)
    known_at: Mapped[datetime] = mapped_column(TS)


# --- market --------------------------------------------------------------------------------------


class OddsSnapshot(Base):
    __tablename__ = "odds_snapshots"
    __table_args__ = (
        UniqueConstraint("entry_id", "kind", "captured_at", "provider"),
        CheckConstraint("decimal_odds >= 1", name="ck_odds_at_least_one"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    kind: Mapped[OddsKind] = mapped_column(_enum(OddsKind, "odds_kind"))
    decimal_odds: Mapped[float] = mapped_column(Float)  # total return per 1 staked
    captured_at: Mapped[datetime] = mapped_column(TS)
    captured_at_imputed: Mapped[bool] = mapped_column(Boolean, default=False)


class PoolSnapshot(Base):
    __tablename__ = "pool_snapshots"
    __table_args__ = (UniqueConstraint("entry_id", "pool_type", "captured_at", "provider"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    pool_type: Mapped[PoolType] = mapped_column(_enum(PoolType, "pool_type"))
    amount: Mapped[float] = mapped_column(Float)
    is_final: Mapped[bool] = mapped_column(Boolean)
    captured_at: Mapped[datetime] = mapped_column(TS)


class PoolTotal(Base):
    """Money in a race's pools, when the source gives totals but not each runner's share.

    ``win`` and its siblings are money bet. ``win_paid`` is money paid to winning tickets, after takeout.
    """

    __tablename__ = "pool_totals"
    __table_args__ = (UniqueConstraint("race_id", "pool_name", "captured_at", "provider"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(40))
    pool_name: Mapped[str] = mapped_column(String(40))  # source's own name; pools differ by country
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    is_final: Mapped[bool] = mapped_column(Boolean)
    captured_at: Mapped[datetime] = mapped_column(TS)


class Payout(Base):
    """Declared dividends. Never write a derived figure here."""

    __tablename__ = "payouts"
    __table_args__ = (UniqueConstraint("race_id", "pool_type", "combination"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"))
    pool_type: Mapped[PoolType] = mapped_column(_enum(PoolType, "pool_type"))
    combination: Mapped[str] = mapped_column(String(80))  # program numbers joined by "-"
    return_per_unit: Mapped[float] = mapped_column(Float)  # total return per 1 staked
    known_at: Mapped[datetime] = mapped_column(TS)


# --- context -------------------------------------------------------------------------------------


class NewsItem(Base):
    __tablename__ = "news_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(Text, unique=True)
    source: Mapped[str] = mapped_column(String(120))
    source_is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(TS)
    fetched_at: Mapped[datetime] = mapped_column(TS)
    claims: Mapped[list[NewsClaim]] = relationship(back_populates="item", cascade="all, delete-orphan")


class NewsClaim(Base):
    __tablename__ = "news_claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    news_item_id: Mapped[int] = mapped_column(ForeignKey("news_items.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(30), index=True)
    subject: Mapped[str | None] = mapped_column(String(160), index=True)
    horse_id: Mapped[int | None] = mapped_column(ForeignKey("horses.id"))
    polarity: Mapped[int] = mapped_column(Integer)  # +1 asserts, -1 denies
    verification: Mapped[Verification] = mapped_column(_enum(Verification, "verification"))
    evidence: Mapped[str] = mapped_column(Text)  # the exact words the claim was drawn from
    conflicts_with: Mapped[list[int]] = mapped_column(JSONB, default=list)
    item: Mapped[NewsItem] = relationship(back_populates="claims")


class WeatherForecast(Base):
    __tablename__ = "weather_forecasts"
    __table_args__ = (UniqueConstraint("track_id", "valid_from", "issued_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey("tracks.id"))
    valid_from: Mapped[datetime] = mapped_column(TS)
    valid_to: Mapped[datetime] = mapped_column(TS)
    issued_at: Mapped[datetime] = mapped_column(TS)
    temperature_f: Mapped[float | None] = mapped_column(Float)
    precip_probability: Mapped[float | None] = mapped_column(Float)
    wind: Mapped[str | None] = mapped_column(String(60))
    summary: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)


# --- modelling -----------------------------------------------------------------------------------


class ModelRun(Base):
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    train_from: Mapped[datetime | None] = mapped_column(TS)
    train_until: Mapped[datetime | None] = mapped_column(TS)  # no result known after this was used
    dataset_fingerprint: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSONB)
    metrics: Mapped[dict] = mapped_column(JSONB, default=dict)


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (UniqueConstraint("model_run_id", "entry_id"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    model_run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id", ondelete="CASCADE"))
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    as_of: Mapped[datetime] = mapped_column(TS)  # information cut-off
    p_win: Mapped[float] = mapped_column(Float)
    p_win_low: Mapped[float | None] = mapped_column(Float)  # 5th percentile
    p_win_high: Mapped[float | None] = mapped_column(Float)  # 95th percentile
    p_place: Mapped[float | None] = mapped_column(Float)
    p_show: Mapped[float | None] = mapped_column(Float)
    components: Mapped[dict] = mapped_column(JSONB, default=dict)  # probability by base model
    factors: Mapped[list] = mapped_column(JSONB, default=list)  # largest contributions, signed


class Backtest(Base):
    __tablename__ = "backtests"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    dataset_fingerprint: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSONB)
    model_metrics: Mapped[dict] = mapped_column(JSONB)
    strategies: Mapped[dict] = mapped_column(JSONB)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)


class BacktestBet(Base):
    __tablename__ = "backtest_bets"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    backtest_id: Mapped[int] = mapped_column(ForeignKey("backtests.id", ondelete="CASCADE"), index=True)
    strategy: Mapped[str] = mapped_column(String(80))
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    placed_at: Mapped[datetime] = mapped_column(TS)
    pool_type: Mapped[PoolType] = mapped_column(_enum(PoolType, "pool_type"))
    stake: Mapped[float] = mapped_column(Float)
    p_model: Mapped[float | None] = mapped_column(Float)
    decision_odds: Mapped[float | None] = mapped_column(Float)
    settled_odds: Mapped[float | None] = mapped_column(Float)
    returned: Mapped[float] = mapped_column(Float)
    payout_source: Mapped[str] = mapped_column(String(20))  # official | derived | refund


# --- paper betting and risk ----------------------------------------------------------------------


class PaperAccount(Base):
    __tablename__ = "paper_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    starting_bankroll: Mapped[float] = mapped_column(MONEY)
    balance: Mapped[float] = mapped_column(MONEY)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class RiskLimit(Base):
    """History of limits. The newest row whose ``effective_at`` has passed is in force."""

    __tablename__ = "risk_limits"
    __table_args__ = (CheckConstraint("amount >= 0", name="ck_limit_nonneg"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    amount: Mapped[float] = mapped_column(MONEY)
    requested_at: Mapped[datetime] = mapped_column(TS)
    effective_at: Mapped[datetime] = mapped_column(TS)


class CoolingOffPeriod(Base):
    __tablename__ = "cooling_off_periods"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    starts_at: Mapped[datetime] = mapped_column(TS)
    ends_at: Mapped[datetime] = mapped_column(TS)
    reason: Mapped[str] = mapped_column(String(200))
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)


class PaperBet(Base):
    __tablename__ = "paper_bets"
    __table_args__ = (
        CheckConstraint("mode = 'paper'", name="ck_paper_only"),
        CheckConstraint("stake > 0", name="ck_stake_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"), index=True)
    mode: Mapped[str] = mapped_column(String(10), default="paper", server_default="paper")
    pool_type: Mapped[PoolType] = mapped_column(_enum(PoolType, "pool_type"))
    stake: Mapped[float] = mapped_column(MONEY)
    placed_at: Mapped[datetime] = mapped_column(TS)  # application clock; may be replayed
    recorded_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())  # real time
    odds_at_placement: Mapped[float | None] = mapped_column(Float)
    odds_kind_at_placement: Mapped[str | None] = mapped_column(String(24))
    p_model: Mapped[float | None] = mapped_column(Float)
    status: Mapped[BetStatus] = mapped_column(_enum(BetStatus, "bet_status"), default=BetStatus.OPEN)
    settled_at: Mapped[datetime | None] = mapped_column(TS)
    returned: Mapped[float | None] = mapped_column(MONEY)
    payout_source: Mapped[str | None] = mapped_column(String(20))
    entry: Mapped[Entry] = relationship()


class AuditLog(Base):
    """Hash-chained and append-only. A database trigger rejects UPDATE, DELETE and TRUNCATE."""

    __tablename__ = "audit_log"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    at: Mapped[datetime] = mapped_column(TS)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSONB)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


# --- operations ----------------------------------------------------------------------------------


class DataSource(Base):
    """The source and licensing register."""

    __tablename__ = "data_sources"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    url: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str] = mapped_column(Text)
    coverage: Mapped[str | None] = mapped_column(Text)
    disciplines: Mapped[str | None] = mapped_column(Text)
    dates: Mapped[str | None] = mapped_column(Text)
    fields: Mapped[str | None] = mapped_column(Text)
    update_frequency: Mapped[str | None] = mapped_column(Text)
    cost: Mapped[str | None] = mapped_column(Text)
    restrictions: Mapped[str | None] = mapped_column(Text)
    reliability: Mapped[int | None] = mapped_column(Integer)  # 1 poor to 5 official
    reliability_reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))  # see ingest/register.py
    status_detail: Mapped[str | None] = mapped_column(Text)
    authorisation: Mapped[str | None] = mapped_column(Text)


class Checkpoint(Base):
    """Which slices of a long download are finished, so an interrupted one resumes where it stopped."""

    __tablename__ = "checkpoints"
    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    partition: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(12))  # done | empty | failed
    records: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    detail: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(TS)


class RawDocument(Base):
    """What a source sent, exactly. The bytes sit in the raw store under their hash; rows cannot be changed."""

    __tablename__ = "raw_documents"
    __table_args__ = (UniqueConstraint("provider", "sha256"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    location: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    bytes: Mapped[int] = mapped_column(BigInteger)
    stored_as: Mapped[str | None] = mapped_column(Text)  # path inside the raw store
    fetched_at: Mapped[datetime] = mapped_column(TS)


class DataQualityIssue(Base):
    __tablename__ = "data_quality_issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    detected_at: Mapped[datetime] = mapped_column(TS)
    provider: Mapped[str] = mapped_column(String(40))
    check_name: Mapped[str] = mapped_column(String(60), index=True)
    severity: Mapped[str] = mapped_column(String(10))  # info | warning | critical
    race_id: Mapped[int | None] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"), index=True)
    affected: Mapped[int] = mapped_column(Integer, default=1)
    detail: Mapped[str] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(TS)


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(60), index=True)
    started_at: Mapped[datetime] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(12))  # running | ok | failed | skipped
    detail: Mapped[str | None] = mapped_column(Text)
