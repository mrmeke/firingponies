import numpy as np
import pandas as pd
import pytest
from synthetic import make

from firingponies.backtest import pipeline, walkforward
from firingponies.features.frame import prepare
from firingponies.ml import forecast as fc
from firingponies.orm import ModelRun


@pytest.fixture
def ask(s, monkeypatch):
    """Forecast the last simulated day from the evening before."""
    raw = make(days=8, races_per_day=12, horses=200, seed=4)
    at = raw["post_time"].max().normalize()
    even = dict.fromkeys(walkforward.MODEL_NAMES, 1 / len(walkforward.MODEL_NAMES))
    s.add(
        ModelRun(
            name="ensemble/test thoroughbred", dataset_fingerprint="0" * 64, metrics={},
            config={"provider": "test", "breed": "thoroughbred", "discipline": "thoroughbred", "countries": "None",
                    "weights": {"prerace": even, "fundamental": even}, "gammas": [1, 0.8, 0.7]},
        )
    )  # fmt: skip
    s.flush()
    saved = []
    monkeypatch.setattr(fc, "_coming", lambda *a: 1)
    monkeypatch.setattr(pipeline, "_save_predictions", lambda s, run, d: saved.append(d))

    def _ask(change=lambda d: d):
        monkeypatch.setattr(fc, "load_frame", lambda *a, at: prepare(change(raw.copy()), 10, at))
        run = fc.forecast(s, "test", "thoroughbred", at=at, jobs=1)
        return run, saved[-1].set_index("entry_id"), at

    return _ask


def test_only_races_to_come_are_forecast_and_each_adds_up_to_one(ask):
    run, d, at = ask()
    assert run.name == "forecast/test thoroughbred" and run.config["races"] == d["race_id"].nunique() == 12
    assert (d["post_time"] > at).all() and (d["decision_time"] == at).all()
    assert np.allclose(d.groupby("race_id")["prerace:ensemble"].sum(), 1)
    assert (d["p_low"] <= d["prerace:ensemble"] + 0.02).all() and (d["p_show"] >= d["p_place"]).all()
    # It learned something: the forecast agrees with the true chances better than equal chances would.
    assert np.corrcoef(d["prerace:ensemble"], d["true_p"])[0, 1] > 0.5


def test_results_of_races_to_come_cannot_reach_a_forecast(ask):
    _, honest, at = ask()

    def scramble(d):
        ahead = d["post_time"] > at
        d.loc[ahead, "finish_position"] = d.loc[ahead, "field_size"] + 1 - d.loc[ahead, "finish_position"]
        d.loc[ahead, ["finish_time_s", "win_pool"]] = 1.0
        return d

    _, scrambled, _ = ask(scramble)
    pd.testing.assert_series_equal(honest["prerace:ensemble"], scrambled["prerace:ensemble"])


def test_a_race_without_prices_uses_the_models_that_never_look_at_one(ask):
    def unpriced(d):
        d.loc[d["race_id"] == d["race_id"].max(), "ml_odds"] = np.nan
        return d

    _, d, _ = ask(unpriced)
    assert np.allclose(d.groupby("race_id")["prerace:ensemble"].sum(), 1) and d["race_id"].nunique() == 12


def test_nothing_is_forecast_without_a_validated_model(s):
    with pytest.raises(fc.NotValidated, match="fp validate"):
        fc.forecast(s, "nowhere", "thoroughbred")
    assert fc.validated(s, "nowhere") == []
