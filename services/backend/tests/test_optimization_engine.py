from decimal import Decimal
from datetime import date, timedelta
from types import SimpleNamespace

from app.modules.optimization.engine import solve
from app.modules.optimization.service import unmet_after_lead


def offer(name: str, cost: int, price: int, demand: int, pack: int = 1000,
          moq: int = 1000, supplier: str = "main") -> dict:
    return {"product_id": name, "product_name": name, "unit": "piece",
            "supplier_id": supplier, "supplier_name": supplier, "lead_time_days": 0,
            "pack_size": str(Decimal(pack) / 1000),
            "minimum_order_quantity": str(Decimal(moq) / 1000),
            "quoted_price": str(Decimal(cost) / 100), "selling_price": str(Decimal(price) / 100),
            "cost_paise": cost, "selling_paise": price, "pack_milli": pack,
            "moq_milli": moq, "unmet_milli": demand, "essential_milli": 0,
            "capacity_milli": None, "essential": False, "forecast_demand": str(Decimal(demand) / 1000),
            "current_inventory": "0", "data_sufficiency": "adequate", "shelf_life_days": None}


def test_ten_thousand_budget_is_feasible_and_not_forced_to_spend() -> None:
    options = [offer("rice", 5000, 7000, 60_000), offer("milk", 5000, 6500, 50_000),
               offer("biscuit", 1500, 1900, 100_000), offer("oil", 12000, 15000, 20_000),
               offer("soap", 3000, 3400, 20_000)]
    result = solve(options, 1_000_000, "profit", {})
    assert result["solver_status"] in {"optimal", "feasible"}
    assert sum(Decimal(item["investment"]) for item in result["items"]) <= 10_000
    assert all(Decimal(item["expected_additional_sales"]) <= Decimal(item["quantity"])
               for item in result["items"])
    assert any(item["product_id"] == "rice" for item in result["items"])


def test_fractional_pack_moq_capacity_and_supplier_choice() -> None:
    cheap = offer("rice", 3000, 5000, 3500, pack=500, moq=1500, supplier="cheap")
    cheap["capacity_milli"] = 2000
    expensive = offer("rice", 4000, 5000, 3500, pack=1000, supplier="expensive")
    result = solve([cheap, expensive], 10_000, "profit", {})
    assert len(result["items"]) == 1
    item = result["items"][0]
    assert item["supplier_id"] == "cheap"
    assert Decimal(item["quantity"]) in {Decimal("1.500"), Decimal("2.000")}


def test_essential_minimum_can_make_plan_infeasible() -> None:
    result = solve([offer("milk", 5000, 6000, 2000)], 1000, "essential", {"milk": 30_000})
    assert result["solver_status"] == "infeasible"


def test_revenue_and_low_risk_objectives() -> None:
    options = [offer("high_margin", 1000, 3000, 10_000),
               offer("high_revenue", 5000, 6000, 10_000)]
    revenue = solve(options, 50_000, "revenue", {})
    risk = solve(options, 50_000, "low_risk", {})
    assert revenue["items"] and risk["items"]
    assert sum(Decimal(item["investment"]) for item in revenue["items"]) <= 500


def test_expiry_lead_time_and_shelf_window() -> None:
    start = date(2026, 11, 29)
    curve = [{"date": (start + timedelta(days=day)).isoformat(), "expected": 5}
             for day in range(4)]
    batches = [SimpleNamespace(expiry_date=start, remaining_quantity=Decimal("10"))]
    assert unmet_after_lead(curve, batches, lead=1, shelf_life=2, ratio=Decimal(1)) == 10_000
    assert unmet_after_lead(curve, batches, lead=4, shelf_life=None, ratio=Decimal(1)) == 0
