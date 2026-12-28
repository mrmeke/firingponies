"""US National Weather Service forecasts (api.weather.gov). Open data; requires a User-Agent."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime

import httpx

from ..config import get_settings
from .base import Capability, ForecastRecord, Licence, LicenceStatus, WeatherProvider

BASE = "https://api.weather.gov"


class NwsProvider(WeatherProvider):
    key = "nws"
    name = "US National Weather Service"
    capabilities = frozenset({Capability.WEATHER})
    licence = Licence(
        status=LicenceStatus.ALLOWED,
        summary="Open data, free to use for any purpose. US locations only.",
        terms_url="https://www.weather.gov/documentation/services-web-api",
        may_redistribute=True,
        may_use_commercially=True,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, client: httpx.Client | None = None) -> None:
        super().__init__()
        self.client = client or httpx.Client(
            headers={"User-Agent": get_settings().http_user_agent, "Accept": "application/geo+json"},
            timeout=20,
            follow_redirects=True,
        )

    def fetch_forecast(self, latitude: float, longitude: float) -> Iterable[ForecastRecord]:
        # The grid for a point can change, so resolve it each time and follow the returned link.
        point = self.client.get(f"{BASE}/points/{latitude:.4f},{longitude:.4f}").raise_for_status().json()
        url = point["properties"]["forecastHourly"]
        if not url.startswith(BASE + "/"):
            raise ValueError(f"unexpected forecast host: {url}")
        props = self.client.get(url).raise_for_status().json()["properties"]
        issued = datetime.fromisoformat(props["updateTime"])
        for p in props["periods"]:
            temp = p.get("temperature")
            if temp is not None and p.get("temperatureUnit") == "C":
                temp = temp * 9 / 5 + 32
            pop = (p.get("probabilityOfPrecipitation") or {}).get("value")
            yield ForecastRecord(
                valid_from=datetime.fromisoformat(p["startTime"]),
                valid_to=datetime.fromisoformat(p["endTime"]),
                issued_at=issued,
                temperature_f=temp,
                precip_probability=None if pop is None else pop / 100,
                wind=" ".join(x for x in (p.get("windSpeed"), p.get("windDirection")) if x) or None,
                summary=p.get("shortForecast"),
                source_url=url,
            )
