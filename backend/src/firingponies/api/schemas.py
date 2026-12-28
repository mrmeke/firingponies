from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, Field


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    bankroll: float = Field(gt=0, le=1_000_000)


class LimitIn(BaseModel):
    kind: str
    amount: float = Field(ge=0, le=1_000_000)


class CoolingOffIn(BaseModel):
    hours: int = Field(ge=1, le=24 * 365)
    reason: str = Field(default="Requested by user", max_length=200)


class BetIn(BaseModel):
    entry_id: int
    pool: Literal["win", "place", "show"] = "win"
    stake: float = Field(gt=0, le=100_000)


class ManualNoticeIn(BaseModel):
    """An official notice read by a person and entered with its link."""

    race_id: int
    entry_id: int | None = None
    field: Literal["status", "jockey", "equipment", "medication", "surface", "other"]
    new_value: str = Field(min_length=1, max_length=500)
    known_at: datetime
    source_url: AnyHttpUrl
