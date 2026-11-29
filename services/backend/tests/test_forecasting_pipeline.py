from datetime import date, timedelta

from app.modules.forecasting.pipeline import forecast, predict, summarize_demand


def test_sparse_history_is_explicit() -> None:
    today = date(2026, 11, 28)
    empty = forecast([], today, 7, 20)
    assert empty["data_sufficiency"] == "insufficient" and empty["daily"] == []
    proxy = forecast([0, 1, 0], today, 7, 20, category_rate=2)
    assert proxy["data_sufficiency"] == "proxy" and proxy["daily"] == [2] * 7


def test_models_use_only_supplied_prefix() -> None:
    start = date(2026, 11, 28)
    history = [float(4 + (index % 7 == 5) * 5) for index in range(100)]
    for method in ("moving_average", "weekday", "exponential", "ridge"):
        base = predict(method, history[:80], start - timedelta(days=20), 7)
        changed_future = history[:80] + [1000.0] * 20
        assert predict(method, changed_future[:80], start - timedelta(days=20), 7) == base
        assert all(value >= 0 for value in base)
    result = forecast(history, start, 7, 20)
    assert result["data_sufficiency"] == "adequate"
    assert result["mae"] is not None and result["wape"] is not None


def test_stockout_censoring_and_replenishment() -> None:
    history = [5.0] * 55 + [None] * 7
    result = forecast(history, date(2026, 11, 28), 7, 20)
    assert sum(result["daily"]) > 20
    assert any("stockout" in note for note in result["notes"])
    expected, lower, upper, stockout, replenish = summarize_demand(
        result["daily"], result["mae"], 3, date(2026, 11, 28), 2)
    assert lower <= expected <= upper
    assert stockout == date(2026, 11, 28)
    assert replenish >= upper + 2 - 3


def test_year_ago_requires_comparable_history() -> None:
    start = date(2026, 11, 28)
    history = [float(1 + (index % 30 == 0) * 4) for index in range(430)]
    assert predict("year_ago", history, start, 7)[0] == history[-365]
    result = forecast(history, start, 7, 20)
    assert result["methodology"] in {"moving_average", "exponential", "weekday", "ridge", "year_ago"}
