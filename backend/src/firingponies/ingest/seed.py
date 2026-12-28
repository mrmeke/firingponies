"""Reference data: tracks for weather lookups, and takeout rates with their sources."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..orm import PoolType, TakeoutSchedule, Track
from .service import _upsert

REFERENCE = "reference"

# Approximate coordinates, good to about a kilometre. Forecast grid cells are 2.5 km wide.
TRACKS = [
    ("AQU", "Aqueduct", 40.672, -73.829, "America/New_York"),
    ("BEL", "Belmont Park", 40.715, -73.722, "America/New_York"),
    ("SAR", "Saratoga", 43.072, -73.769, "America/New_York"),
    ("CD", "Churchill Downs", 38.203, -85.770, "America/Kentucky/Louisville"),
    ("KEE", "Keeneland", 38.047, -84.608, "America/New_York"),
    ("GP", "Gulfstream Park", 25.977, -80.140, "America/New_York"),
    ("TAM", "Tampa Bay Downs", 28.045, -82.658, "America/New_York"),
    ("FG", "Fair Grounds", 29.982, -90.080, "America/Chicago"),
    ("OP", "Oaklawn Park", 34.484, -93.059, "America/Chicago"),
    ("SA", "Santa Anita Park", 34.140, -118.045, "America/Los_Angeles"),
    ("DMR", "Del Mar", 32.976, -117.261, "America/Los_Angeles"),
    ("LRL", "Laurel Park", 39.104, -76.840, "America/New_York"),
]

# (track code or None for the default, pool, rate, source, is_assumption)
TAKEOUT = [
    (None, PoolType.WIN, 0.17, None, True),
    (None, PoolType.PLACE, 0.17, None, True),
    (None, PoolType.SHOW, 0.17, None, True),
    ("KEE", PoolType.WIN, 0.16, "https://www.keeneland.com/racing/wagering/details", False),
    ("KEE", PoolType.PLACE, 0.16, "https://www.keeneland.com/racing/wagering/details", False),
    ("KEE", PoolType.SHOW, 0.16, "https://www.keeneland.com/racing/wagering/details", False),
    ("KEE", PoolType.EXACTA, 0.195, "https://www.keeneland.com/racing/wagering/details", False),
]


def seed(s: Session) -> None:
    rows = [
        {
            "provider": REFERENCE,
            "external_id": code,
            "name": name,
            "country": "USA",
            "latitude": lat,
            "longitude": lon,
            "timezone": tz,
            "anonymised": False,
        }
        for code, name, lat, lon, tz in TRACKS
    ]
    ids = {ext: i for i, ext in _upsert(s, Track, rows, ["provider", "external_id"], (Track.id, Track.external_id))}
    for code, pool, rate, source, assumed in TAKEOUT:
        track_id = ids.get(code)
        where = TakeoutSchedule.track_id.is_(None) if track_id is None else TakeoutSchedule.track_id == track_id
        row = s.scalar(select(TakeoutSchedule).where(where, TakeoutSchedule.pool_type == pool))
        if row is None:
            s.add(
                TakeoutSchedule(track_id=track_id, pool_type=pool, rate=rate, source_url=source, is_assumption=assumed)
            )
    s.flush()
