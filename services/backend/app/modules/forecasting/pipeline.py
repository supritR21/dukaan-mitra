"""Leakage-safe daily demand models and rolling-origin selection."""

from datetime import date, timedelta
from math import ceil, sqrt


def _fit_ridge(x: list[list[float]], y: list[float], penalty: float = 20.0) -> list[float]:
    """Small ridge regression solved by pivoted Gaussian elimination."""
    dimension = len(x[0]) + 1
    matrix = [[0.0] * (dimension + 1) for _ in range(dimension)]
    for features, target in zip(x, y):
        vector = [1.0, *features]
        for i in range(dimension):
            matrix[i][-1] += vector[i] * target
            for j in range(dimension):
                matrix[i][j] += vector[i] * vector[j]
    for i in range(1, dimension):
        matrix[i][i] += penalty
    for i in range(dimension):
        pivot = max(range(i, dimension), key=lambda row: abs(matrix[row][i]))
        matrix[i], matrix[pivot] = matrix[pivot], matrix[i]
        divisor = matrix[i][i]
        if abs(divisor) < 1e-10:
            continue
        matrix[i] = [value / divisor for value in matrix[i]]
        for row in range(dimension):
            if row == i:
                continue
            factor = matrix[row][i]
            matrix[row] = [left - factor * right for left, right in zip(matrix[row], matrix[i])]
    return [row[-1] for row in matrix]


def _clean(history: list[float | None]) -> list[float]:
    """Replace censored stockout days using only earlier observations."""
    values: list[float] = []
    for value in history:
        values.append(max(0.0, value) if value is not None else
                      sum(values[-7:]) / len(values[-7:]) if values else 0.0)
    return values


def _features(values: list[float], target: date, price: float, festivals: set[date]) -> list[float]:
    recent = values[-28:]
    weekday = target.weekday()
    return [values[-1], values[-7], sum(values[-7:]) / 7, sum(recent) / len(recent),
            float(weekday == 5), float(weekday == 6), float(target in festivals),
            price / 100, target.month / 12]


def predict(method: str, history: list[float | None], start: date, horizon: int,
            price: float = 0, festivals: set[date] | None = None,
            price_history: list[float | None] | None = None) -> list[float]:
    """Fit only on the supplied past, then recursively predict future days."""
    festivals = festivals or set()
    observed = _clean(history)
    if not observed:
        return [0.0] * horizon
    model = None
    if method == "ridge" and len(observed) >= 56:
        base = start - timedelta(days=len(history))
        x, y = [], []
        for index in range(28, len(history)):
            if history[index] is not None:
                prior_prices = (price_history or [])[:index]
                known_price = next((value for value in reversed(prior_prices) if value is not None), price)
                x.append(_features(observed[:index], base + timedelta(days=index), known_price, festivals))
                y.append(history[index])
        if len(x) >= 28:
            model = _fit_ridge(x, y)
    forecasts: list[float] = []
    for offset in range(horizon):
        target = start + timedelta(days=offset)
        if method == "year_ago" and len(observed) >= 365:
            value = observed[-365]
        elif method == "weekday" and len(observed) >= 14:
            matching = [observed[-i] for i in range(1, min(len(observed), 28) + 1)
                        if (target - timedelta(days=i)).weekday() == target.weekday()]
            value = sum(matching) / len(matching) if matching else sum(observed[-7:]) / min(7, len(observed))
        elif method == "exponential":
            level = observed[0]
            for point in observed[1:]:
                level = 0.35 * point + 0.65 * level
            value = level
        elif method == "ridge" and model is not None:
            value = sum(weight * feature for weight, feature in
                        zip(model, [1.0, *_features(observed, target, price, festivals)]))
        else:
            tail = observed[-7:]
            value = sum(tail) / len(tail)
        value = max(0.0, value)
        forecasts.append(value)
        observed.append(value)
    return forecasts


def forecast(history: list[float | None], start: date, horizon: int, price: float,
             festivals: set[date] | None = None, category_rate: float | None = None,
             price_history: list[float | None] | None = None) -> dict:
    observed_days = sum(value is not None and value > 0 for value in history)
    if len(history) < 7 or observed_days < 3:
        if category_rate is None:
            return {"methodology": "none", "data_sufficiency": "insufficient", "daily": [],
                    "mae": None, "wape": None, "notes": ["Fewer than 7 days or 3 selling days; no reliable category peer."]}
        return {"methodology": "category_proxy", "data_sufficiency": "proxy", "daily": [category_rate] * horizon,
                "mae": None, "wape": None, "notes": ["Estimate uses other products in the same category; product history is sparse."]}

    methods = ["moving_average", "exponential"]
    if len(history) >= 28:
        methods.append("weekday")
    if len(history) >= 84 and observed_days >= 56:
        methods.append("ridge")
    if (len(history) >= 400 and
            sum(value is not None and value > 0 for value in history[-365:]) >= 20 and
            sum(value is not None and value > 0 for value in history[-730:-365]) >= 20):
        methods.append("year_ago")
    scores: list[tuple[float, str, float | None]] = []
    # Each origin fits on its own prefix; targets are later days only.
    origins = list(range(max(28, len(history) - 28), len(history) - 6, 7))[-4:]
    for method in methods:
        errors, actuals = [], []
        for origin in origins:
            prior_prices = (price_history or [])[:origin]
            origin_price = next((value for value in reversed(prior_prices) if value is not None), price)
            predicted = predict(method, history[:origin], start - timedelta(days=len(history) - origin), 7,
                                origin_price, festivals, prior_prices)
            for offset, point in enumerate(predicted):
                actual = history[origin + offset]
                if actual is not None:
                    errors.append(abs(point - actual))
                    actuals.append(actual)
        if errors:
            mae = sum(errors) / len(errors)
            wape = sum(errors) / sum(actuals) if sum(actuals) > 0 else None
            scores.append((mae, method, wape))
    if scores:
        mae, method, wape = min(scores, key=lambda row: row[0])
    else:
        method, mae, wape = "moving_average", None, None
    daily = predict(method, history, start, horizon, price, festivals, price_history)
    notes = ["Uncertainty is an indicative range based on backtest error and demand variation, not a guaranteed interval."]
    if any(value is None for value in history):
        notes.append("Known stockout days were excluded from validation and imputed from past demand for features.")
    if len(history) < 28:
        notes.append("Limited history; seasonal and regression models need more data.")
    if price_history:
        notes.append("Historical realized prices inform regression; future days assume the current catalog price.")
    return {"methodology": method, "data_sufficiency": "adequate" if len(history) >= 56 and observed_days >= 28 else "limited",
            "daily": daily, "mae": mae, "wape": wape, "notes": notes}


def summarize_demand(daily: list[float], mae: float | None, inventory: float,
                     start: date, minimum_stock: float = 0) -> tuple[float, float, float, date | None, float]:
    expected = sum(daily)
    # A conservative scale for sparse or unvalidated series.
    spread = max((mae or 0) * sqrt(len(daily)) * 1.64, sqrt(max(expected, 1)) * 1.64,
                 expected * (0.5 if mae is None else 0.1))
    lower, upper = max(0.0, expected - spread), expected + spread
    running = 0.0
    stockout = None
    for offset, demand in enumerate(daily):
        running += demand
        if running >= inventory and stockout is None:
            stockout = start + timedelta(days=offset)
    replenish = max(0, ceil(upper + minimum_stock - inventory))
    return expected, lower, upper, stockout, float(replenish)
