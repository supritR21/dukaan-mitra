from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from app.modules.finance.models import CreditTransaction
from app.modules.finance.router import overdue_amount


def test_repayment_clears_old_due_charge_without_marking_new_credit_overdue() -> None:
    now = datetime.now(timezone.utc)
    customer_id = uuid4()
    rows = [
        CreditTransaction(id=uuid4(), customer_id=customer_id, kind="credit_sale", amount_change=Decimal("50"),
                          occurred_at=now - timedelta(days=20), due_at=now - timedelta(days=10)),
        CreditTransaction(id=uuid4(), customer_id=customer_id, kind="credit_sale", amount_change=Decimal("30"),
                          occurred_at=now - timedelta(days=5), due_at=now + timedelta(days=10)),
        CreditTransaction(id=uuid4(), customer_id=customer_id, kind="repayment", amount_change=Decimal("-50"),
                          occurred_at=now - timedelta(days=1)),
    ]
    assert overdue_amount(rows, now) == (Decimal("0"), None)
