"""Integer purchase planning with CP-SAT and exact 0.001-unit scaling."""

from collections import defaultdict
from decimal import Decimal

from ortools.sat.python import cp_model


def money_from_scaled(value: int) -> str:
    # paise times milli-units -> rupees, retaining all five decimal places.
    return str((Decimal(value) / Decimal(100_000)).quantize(Decimal("0.00001")))


def units(value: int) -> str:
    return str((Decimal(value) / 1000).quantize(Decimal("0.001")))


def solve(options: list[dict], budget_paise: int, objective: str,
          essential_minimums: dict[str, int]) -> dict:
    """Each option is one product/supplier quote; at most one is used per product."""
    model = cp_model.CpModel()
    by_product: dict[str, list] = defaultdict(list)
    objective_terms = []
    costs = []
    for index, option in enumerate(options):
        pack = option["pack_milli"]
        min_packs = (option["moq_milli"] + pack - 1) // pack
        target = max(option["unmet_milli"], option["essential_milli"], option["moq_milli"])
        max_packs = (target + pack - 1) // pack
        if option["capacity_milli"] is not None:
            max_packs = min(max_packs, option["capacity_milli"] // pack)
        max_packs = min(max_packs, budget_paise * 1000 // max(1, option["cost_paise"] * pack))
        if max_packs < min_packs or max_packs == 0:
            continue
        choose = model.new_bool_var(f"choose_{index}")
        packs = model.new_int_var(0, max_packs, f"packs_{index}")
        sales = model.new_int_var(0, option["unmet_milli"], f"sales_{index}")
        model.add(packs >= min_packs * choose)
        model.add(packs <= max_packs * choose)
        model.add(sales <= pack * packs)
        model.add(sales <= option["unmet_milli"] * choose)
        if option["capacity_milli"] is not None:
            model.add(pack * packs <= option["capacity_milli"])
        investment = option["cost_paise"] * pack * packs
        revenue = option["selling_paise"] * sales
        if objective == "revenue":
            score = 1000 * revenue - investment
        elif objective == "essential":
            bonus = (option["selling_paise"] + option["cost_paise"]) * sales if option["essential"] else 0
            score = revenue - investment + bonus
        elif objective == "low_risk":
            score = 4 * revenue - 5 * investment + option["cost_paise"] * sales
        else:
            score = revenue - investment
        objective_terms.append(score)
        costs.append(investment)
        by_product[option["product_id"]].append((choose, packs, sales, option))
    model.add(sum(costs) <= budget_paise * 1000)
    for product_id, entries in by_product.items():
        model.add(sum(row[0] for row in entries) <= 1)
        model.add(sum(row[2] for row in entries) <= max(row[3]["unmet_milli"] for row in entries))
        minimum = essential_minimums.get(product_id, 0)
        if minimum:
            model.add(sum(row[1] * row[3]["pack_milli"] for row in entries) >= minimum)
    if any(product_id not in by_product for product_id, minimum in essential_minimums.items() if minimum):
        return {"solver_status": "infeasible", "items": []}
    model.maximize(sum(objective_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 8.0
    solver.parameters.num_search_workers = 1
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"solver_status": "infeasible" if status == cp_model.INFEASIBLE else "unknown", "items": []}
    items = []
    for product_id, entries in by_product.items():
        for choose, packs, sales, option in entries:
            if not solver.value(choose):
                continue
            quantity_milli = solver.value(packs) * option["pack_milli"]
            sales_milli = solver.value(sales)
            items.append({
                **{key: option[key] for key in ("product_id", "product_name", "unit", "supplier_id",
                    "supplier_name", "lead_time_days", "pack_size", "minimum_order_quantity",
                    "quoted_price", "selling_price", "forecast_demand", "current_inventory",
                    "data_sufficiency", "shelf_life_days", "capacity_milli", "unmet_milli")},
                "quantity": units(quantity_milli), "expected_additional_sales": units(sales_milli),
                "investment": money_from_scaled(quantity_milli * option["cost_paise"]),
                "expected_revenue": money_from_scaled(sales_milli * option["selling_paise"]),
                "expected_profit": money_from_scaled(sales_milli * option["selling_paise"] -
                                                     quantity_milli * option["cost_paise"]),
                "reason": (f"{units(option['unmet_milli'])} {option['unit']} demand remains after "
                           f"current stock; {option['supplier_name']} can deliver in "
                           f"{option['lead_time_days']} days at ₹{option['quoted_price']} per {option['unit']}."),
            })
    items.sort(key=lambda row: row["product_name"])
    return {"solver_status": "optimal" if status == cp_model.OPTIMAL else "feasible", "items": items}
