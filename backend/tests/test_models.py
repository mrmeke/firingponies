import numpy as np
import pytest
from synthetic import make

from firingponies.features.builder import build
from firingponies.ml.ensemble import LogPool
from firingponies.ml.evaluate import calibration_slope, cluster_bootstrap, race_log_loss, score
from firingponies.ml.groups import Groups
from firingponies.ml.models import BayesLogit, default_models
from firingponies.ml.montecarlo import exact_place_show, fit_gammas, simulate_orders, summarise


def races(n_races, beta, seed=0, field=(6, 12)):
    """Races drawn from an exact conditional logit, with the true probabilities."""
    rng = np.random.default_rng(seed)
    X, race, won, truth = [], [], [], []
    for r in range(n_races):
        n = int(rng.integers(*field))
        x = rng.normal(size=(n, len(beta)))
        x -= x.mean(axis=0)
        p = np.exp(x @ beta)
        p /= p.sum()
        w = np.zeros(n)
        w[rng.choice(n, p=p)] = 1
        X.append(x), race.append(np.full(n, r)), won.append(w), truth.append(p)
    return np.vstack(X), np.concatenate(race), np.concatenate(won), np.concatenate(truth)


def test_groups_require_contiguous_races():
    with pytest.raises(ValueError):
        Groups(np.array([1, 2, 1]))


def test_dead_heat_shares_the_win():
    g = Groups(np.array([1, 1, 1, 2, 2]))
    assert g.targets(np.array([1, 1, 0, 0, 1])).tolist() == [0.5, 0.5, 0, 0, 1]


def test_conditional_logit_recovers_known_coefficients():
    beta = np.array([0.8, -0.4, 0.0])
    X, race, won, _ = races(4000, beta)
    m = BayesLogit().fit(X, race, won, race)
    assert m.coef / m.scale == pytest.approx(beta, abs=0.06)


def test_bayesian_intervals_cover_the_truth_at_the_stated_rate():
    hits = []
    for seed in range(12):
        rng = np.random.default_rng(seed)
        beta = rng.normal(0, 0.4, 4)
        X, race, won, _ = races(400, beta, seed)
        m = BayesLogit(draws=400).fit(X, race, won, race)
        Xn, rn, _, truth = races(60, beta, seed + 1000)
        d = m.predict_draws(Xn, rn)
        lo, hi = np.quantile(d, [0.05, 0.95], axis=1)
        hits.append(np.mean((truth >= lo) & (truth <= hi)))
    assert 0.80 <= np.mean(hits) <= 0.97  # nominal 0.90


@pytest.fixture(scope="module")
def world():
    df = make(days=16, races_per_day=60, horses=400, seed=3)
    fs = build(df)
    dates = np.unique(df["race_date"])
    day = np.searchsorted(dates, df["race_date"])
    return df, fs, day


@pytest.mark.parametrize("model", default_models(), ids=lambda m: m.name)
def test_every_model_is_a_distribution_and_beats_equal_chance(model, world):
    df, fs, day = world
    X = fs.X[fs.columns("prerace")].to_numpy()
    race, won = df["race_id"].to_numpy(), df["won"].to_numpy()
    tr, te = day < 12, day >= 12
    model.fit(X[tr], race[tr], won[tr], day[tr])
    p = model.predict(X[te], race[te])
    g = Groups(race[te])
    assert np.all(p > 0) and g.sum(p) == pytest.approx(np.ones(g.count))
    assert race_log_loss(p, race[te], won[te]).mean() < np.log(g.sizes).mean() - 0.05


def test_ensemble_defaults_to_equal_weights_then_learns():
    beta = np.array([1.0])
    X, race, won, truth = races(1500, beta)
    noise = Groups(race).softmax(np.random.default_rng(0).normal(size=len(race)))
    P = np.column_stack([truth, noise])
    assert LogPool().fit(None, None, None, 2).w.tolist() == [0.5, 0.5]
    w = LogPool().fit(P, race, won, 2).w
    assert w[0] > 0.8 and abs(w[1]) < 0.1


def test_ensemble_flattens_overconfident_inputs():
    X, race, won, truth = races(3000, np.array([0.8]))
    g = Groups(race)
    hot = g.normalise(truth**2)
    pool = LogPool(prior_strength=1).fit(hot[:, None], race, won, 1)
    assert pool.w[0] == pytest.approx(0.5, abs=0.06)
    assert calibration_slope(hot, race, won) == pytest.approx(0.5, abs=0.06)
    assert calibration_slope(truth, race, won) == pytest.approx(1.0, abs=0.1)


def test_simulation_matches_harville_formula():
    p = np.array([0.4, 0.3, 0.2, 0.1])
    s = summarise(p, n=200_000)
    second = sum(p[j] * p[0] / (1 - p[j]) for j in range(1, 4))
    assert s["win"] == pytest.approx(p, abs=0.005)
    assert s["place"][0] == pytest.approx(p[0] + second, abs=0.005)
    assert s["place"].sum() == pytest.approx(2) and s["show"].sum() == pytest.approx(3)
    exacta = {(a, b): q for a, b, q in s["exactas"]}
    assert exacta[(0, 1)] == pytest.approx(0.4 * 0.3 / 0.6, abs=0.005)


@pytest.mark.parametrize("gammas", [(1, 1, 1), (1, 0.8, 0.65)])
def test_exact_place_and_show_agree_with_simulation(gammas):
    p = np.array([0.35, 0.25, 0.15, 0.12, 0.08, 0.05])
    place, show = exact_place_show(p, gammas)
    assert place.sum() == pytest.approx(2) and show.sum() == pytest.approx(3)
    s = summarise(p, gammas, n=200_000)
    assert place == pytest.approx(s["place"], abs=0.006) and show == pytest.approx(s["show"], abs=0.006)


def test_simulation_rejects_bad_input_and_handles_tiny_fields():
    with pytest.raises(ValueError):
        simulate_orders(np.array([0.5, 0.2]))
    s = summarise(np.array([0.7, 0.3]), n=1000)
    assert s["show"].tolist() == [1, 1]


def test_place_discount_is_recovered():
    rng = np.random.default_rng(5)
    P, R, F = [], [], []
    for r in range(6000):
        p = rng.dirichlet(np.full(8, 1.2))
        order = simulate_orders(p, (1.0, 0.75, 0.6), n=1, seed=r)[0]
        f = np.full(8, np.nan)
        f[order] = [1, 2, 3]
        P.append(p), R.append(np.full(8, r)), F.append(f)
    g = fit_gammas(np.concatenate(P), np.concatenate(R), np.concatenate(F))
    assert g[1] == pytest.approx(0.75, abs=0.07) and g[2] == pytest.approx(0.6, abs=0.08)


def test_scoring_prefers_the_truth():
    X, race, won, truth = races(2000, np.array([0.9]))
    cluster = np.arange(2000) // 10
    flat = 1 / Groups(race).spread(Groups(race).sizes)
    base, loss = score(flat, race, won, cluster)
    best, _ = score(truth, race, won, cluster, loss)
    assert base["r2_vs_equal_chance"] == pytest.approx(0)
    assert best["vs_morning_line"]["high"] < 0
    assert best["calibration_error"] < 0.01


def test_cluster_bootstrap_is_wider_than_treating_rows_as_independent():
    rng = np.random.default_rng(0)
    cluster = np.repeat(np.arange(40), 25)
    x = np.repeat(rng.normal(size=40), 25) + rng.normal(0, 0.1, 1000)
    lo, hi = cluster_bootstrap(x, cluster)
    lo2, hi2 = cluster_bootstrap(x, np.arange(1000))
    assert hi - lo > 2 * (hi2 - lo2)
