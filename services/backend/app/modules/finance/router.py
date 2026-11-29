from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership
from app.modules.finance.models import CreditTransaction, Expense
from app.modules.operations.idempotency import json_value, run_once
from app.modules.operations.schemas import CreditChargeInput, CreditRepaymentInput, ExpenseInput
from app.modules.parties.models import Customer
from app.modules.parties.router import require_customer
from app.modules.sales.router import utc_or_now
from app.modules.shops.models import ShopMembership

router = APIRouter(prefix="/shops/{shop_id}", tags=["finance"])


def credit_payload(row: CreditTransaction) -> dict:
    return json_value({
        "id": row.id, "customer_id": row.customer_id, "sale_id": row.sale_id,
        "kind": row.kind, "amount_change": row.amount_change,
        "method": row.method, "due_at": row.due_at, "occurred_at": row.occurred_at,
    })


def expense_payload(row: Expense) -> dict:
    return json_value({
        "id": row.id, "category": row.category, "amount": row.amount,
        "note": row.note, "occurred_at": row.occurred_at,
        "reversed_at": row.reversed_at,
    })


async def customer_balance(session: AsyncSession, shop_id: UUID, customer_id: UUID) -> Decimal:
    return await session.scalar(select(func.coalesce(func.sum(CreditTransaction.amount_change), 0)).where(
        CreditTransaction.shop_id == shop_id, CreditTransaction.customer_id == customer_id,
    ))


def overdue_amount(rows: list[CreditTransaction], now: datetime) -> tuple[Decimal, datetime | None]:
    """Allocate repayments to oldest charges and reversals to their linked sale."""
    charges: list[dict] = []
    for row in sorted(rows, key=lambda entry: (entry.occurred_at, str(entry.id))):
        if row.amount_change > 0:
            charges.append({"sale_id": row.sale_id, "due_at": row.due_at, "remaining": row.amount_change})
            continue
        to_allocate = -row.amount_change
        if row.kind == "sale_reversal" and row.sale_id:
            targets = [charge for charge in charges if charge["sale_id"] == row.sale_id]
        else:
            targets = charges
        for charge in targets:
            paid = min(to_allocate, charge["remaining"])
            charge["remaining"] -= paid
            to_allocate -= paid
            if to_allocate == 0:
                break
        if to_allocate > 0 and targets is not charges:
            for charge in charges:
                paid = min(to_allocate, charge["remaining"])
                charge["remaining"] -= paid
                to_allocate -= paid
                if to_allocate == 0:
                    break
    overdue = [charge for charge in charges if charge["due_at"] and charge["due_at"] < now and charge["remaining"] > 0]
    return sum((charge["remaining"] for charge in overdue), Decimal("0")), min((charge["due_at"] for charge in overdue), default=None)


@router.get("/credit/balances")
async def credit_balances(
    shop_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    rows = (await session.execute(select(
        Customer.id, Customer.name, func.coalesce(func.sum(CreditTransaction.amount_change), 0)
    ).outerjoin(
        CreditTransaction,
        (CreditTransaction.customer_id == Customer.id) & (CreditTransaction.shop_id == Customer.shop_id),
    ).where(Customer.shop_id == shop_id).group_by(Customer.id, Customer.name)
            .order_by(Customer.name, Customer.id).limit(limit).offset(offset))).all()
    return json_value([{"customer_id": customer_id, "customer_name": name, "outstanding": amount} for customer_id, name, amount in rows])


@router.get("/credit/customers/{customer_id}")
async def customer_statement(
    shop_id: UUID,
    customer_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    customer = await require_customer(session, shop_id, customer_id)
    balance = await customer_balance(session, shop_id, customer_id)
    rows = (await session.scalars(select(CreditTransaction).where(
        CreditTransaction.shop_id == shop_id, CreditTransaction.customer_id == customer_id
    ).order_by(CreditTransaction.occurred_at.desc()).limit(limit).offset(offset))).all()
    return {"customer_id": str(customer.id), "customer_name": customer.name,
            "outstanding": str(balance), "transactions": [credit_payload(row) for row in rows]}


@router.post("/credit/transactions", status_code=201)
async def add_credit_charge(
    shop_id: UUID,
    data: CreditChargeInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        await require_customer(session, shop_id, data.customer_id)
        row = CreditTransaction(
            shop_id=shop_id, customer_id=data.customer_id,
            kind="manual_credit", amount_change=data.amount,
            due_at=utc_or_now(data.due_at) if data.due_at else None,
            occurred_at=datetime.now(timezone.utc),
        )
        session.add(row)
        await session.flush()
        return credit_payload(row)
    return await run_once(session, shop_id, "credit_charge", idempotency_key, data, action)


@router.post("/credit/repayments", status_code=201)
async def add_repayment(
    shop_id: UUID,
    data: CreditRepaymentInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        customer = await session.scalar(select(Customer).where(
            Customer.id == data.customer_id, Customer.shop_id == shop_id
        ).with_for_update())
        if customer is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        balance = await customer_balance(session, shop_id, data.customer_id)
        if data.amount > balance:
            raise HTTPException(status_code=409, detail="Repayment exceeds outstanding credit")
        row = CreditTransaction(
            shop_id=shop_id, customer_id=data.customer_id,
            kind="repayment", amount_change=-data.amount, method=data.method,
            occurred_at=datetime.now(timezone.utc),
        )
        session.add(row)
        await session.flush()
        return {**credit_payload(row), "outstanding": str(balance - data.amount)}
    return await run_once(session, shop_id, "credit_repayment", idempotency_key, data, action)


@router.get("/credit/overdue")
async def overdue_credit(
    shop_id: UUID,
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    now = datetime.now(timezone.utc)
    rows = (await session.scalars(select(CreditTransaction).where(
        CreditTransaction.shop_id == shop_id,
    ).order_by(CreditTransaction.occurred_at, CreditTransaction.id))).all()
    by_customer: dict[UUID, list[CreditTransaction]] = defaultdict(list)
    for row in rows:
        by_customer[row.customer_id].append(row)
    result = []
    for customer_id, transactions in by_customer.items():
        amount, oldest_due = overdue_amount(transactions, now)
        if amount > 0:
            result.append(json_value({
                "customer_id": customer_id, "overdue_amount": amount, "oldest_due_at": oldest_due,
            }))
    return result


@router.get("/expenses")
async def list_expenses(
    shop_id: UUID,
    start: datetime | None = None,
    end: datetime | None = None,
    category: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    query = select(Expense).where(Expense.shop_id == shop_id)
    if start:
        query = query.where(Expense.occurred_at >= utc_or_now(start))
    if end:
        query = query.where(Expense.occurred_at < utc_or_now(end))
    if category:
        query = query.where(Expense.category == category)
    rows = (await session.scalars(query.order_by(Expense.occurred_at.desc(), Expense.id.desc()).limit(limit).offset(offset))).all()
    return [expense_payload(row) for row in rows]


@router.post("/expenses", status_code=201)
async def create_expense(
    shop_id: UUID,
    data: ExpenseInput,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        row = Expense(
            shop_id=shop_id, category=data.category.strip(), amount=data.amount,
            note=data.note, occurred_at=utc_or_now(data.occurred_at),
        )
        session.add(row)
        await session.flush()
        return expense_payload(row)
    return await run_once(session, shop_id, "expense_create", idempotency_key, data, action)


@router.post("/expenses/{expense_id}/reverse")
async def reverse_expense(
    shop_id: UUID,
    expense_id: UUID,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    _member: ShopMembership = Depends(get_shop_membership),
    session: AsyncSession = Depends(get_session),
):
    async def action() -> dict:
        row = await session.scalar(select(Expense).where(
            Expense.id == expense_id, Expense.shop_id == shop_id
        ).with_for_update())
        if row is None:
            raise HTTPException(status_code=404, detail="Expense not found")
        if row.reversed_at is not None:
            raise HTTPException(status_code=409, detail="Expense is already reversed")
        row.reversed_at = datetime.now(timezone.utc)
        await session.flush()
        return expense_payload(row)
    return await run_once(session, shop_id, "expense_reverse", idempotency_key, {"expense_id": str(expense_id)}, action)
