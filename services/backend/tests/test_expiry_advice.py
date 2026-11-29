"""Expiry actions use recorded velocity and never recommend selling below batch cost."""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from app.modules.notifications.service import expiry_advice


def test_expiry_advice_estimates_cost_at_risk_and_price_floor():
    today = date(2026, 11, 29)
    batch = SimpleNamespace(expiry_date=today + timedelta(days=3),
                            remaining_quantity=Decimal("10"), unit_cost=Decimal("60"))
    product = SimpleNamespace(unit="piece", selling_price=Decimal("100"))
    advice = expiry_advice(batch, product, Decimal("1"), Decimal("2"), today)
    assert advice["at_risk_quantity"] == "8.000"
    assert advice["at_risk_cost"] == "480.00"
    assert advice["suggested_price"] == "90.00"


def test_expiry_advice_avoids_discount_when_margin_is_nonpositive():
    today = date(2026, 11, 29)
    batch = SimpleNamespace(expiry_date=today, remaining_quantity=Decimal("2"),
                            unit_cost=Decimal("60"))
    product = SimpleNamespace(unit="piece", selling_price=Decimal("50"))
    advice = expiry_advice(batch, product, Decimal("0"), Decimal("0"), today)
    assert advice["suggested_price"] is None
    assert "below batch cost" in advice["action"]
