from firingponies.backtest.report import overview, page
from firingponies.orm import Backtest

BETS = {"roi": -0.1, "roi_low": -0.2, "roi_high": 0.0, "bets": 50}


def run(id, label, stage, diff):
    def cmp(d):
        return {"diff": d, "low": d - 0.01, "high": d + 0.01}

    return Backtest(
        id=id,
        name=f"{label}, walk-forward, x to y",
        config={"stage": stage},
        model_metrics={
            "from": "2024-01-01",
            "to": "2024-12-31",
            "races": 100,
            "baseline": "record_rescaled",
            "comparisons": {
                "prerace:ensemble vs record_rescaled": cmp(diff),
                "prerace:ensemble vs prerace:logistic": cmp(0.0),
            },
            "models": {"prerace:ensemble": {"top_pick_win_rate": 0.3}},
        },
        strategies={"top_pick": BETS, "edge_flat": {"bets": 0}, "bench_every_runner": BETS},
    )


def test_final_tests_come_first_and_are_kept_apart():
    out = overview([run(1, "KOR thoroughbred", "development", -0.3), run(2, "KOR thoroughbred", "final", 0.2)])
    assert out.index("Locked final test") < out.index("Walking forward")
    assert "+0.2000 (+0.1900 to +0.2100), worse" in out.split("## Walking forward")[0]
    assert "-0.3000" not in out.split("## Walking forward")[0]


def test_only_the_latest_run_of_a_test_is_shown():
    out = overview([run(1, "FRA trotter", "development", -0.3), run(2, "FRA trotter", "development", -0.1)])
    assert "-0.1000" in out and "-0.3000" not in out


def test_what_could_not_be_tested_says_so():
    out = overview([run(1, "KOR jeju pony", "development", -0.3)])
    assert "not testable" in out and "not tested" in out


def test_each_test_has_its_own_file():
    assert page(run(1, "GBR/IRL jumps", "final", 0))[0] == "britain-ireland-jumps-final-test.md"
    assert page(run(1, "ABC/DEF trotter", "development", 0))[0] == "abc-def-trotter-walk-forward.md"
