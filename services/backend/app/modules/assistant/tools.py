"""Shop-scoped business tools used by the assistant graph."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistant.models import AssistantAudit
from app.modules.assistant.providers import ALIASES
from app.modules.assistant.schemas import ExtractedIntent, StepEdit
from app.modules.catalog.inventory_router import adjust_stock, inventory_alerts, inventory_summary, receive_stock
from app.modules.catalog.models import InventoryBatch, Product
from app.modules.finance.analytics_router import calculate_summary
from app.modules.forecasting.service import generate_forecasts
from app.modules.finance.router import (
    add_credit_charge, add_repayment, create_expense, credit_balances, customer_balance,
    reverse_expense,
)
from app.modules.finance.models import Expense
from app.modules.operations.idempotency import json_value
from app.modules.operations.schemas import (
    CreditChargeInput, CreditRepaymentInput, ExpenseInput, PurchaseInput, SaleInput, StockAdjustmentInput,
    StockReceiptInput,
    SupplierPaymentInput,
)
from app.modules.optimization.schemas import PlanInput
from app.modules.optimization.service import create_plan
from app.modules.parties.models import Customer, Supplier, SupplierProduct
from app.modules.purchases.models import Purchase, SupplierPayment
from app.modules.purchases.router import create_purchase, pay_supplier
from app.modules.sales.models import Sale
from app.modules.sales.router import create_sale, money, reverse_sale
from app.modules.shops.models import ShopMembership

IST = timezone(timedelta(hours=5, minutes=30))
WRITE_KINDS = {"sale", "sale_reverse", "stock_receipt", "stock_adjustment", "credit_charge", "credit_repayment", "expense", "expense_reverse", "supplier_payment", "purchase_create"}
DOMAIN = {
    "sale": "sales", "sale_reverse": "sales", "sales_summary": "sales", "stock_receipt": "inventory",
    "stock_adjustment": "inventory", "inventory": "inventory",
    "low_stock": "inventory", "expiring": "inventory", "credit_charge": "credit",
    "credit_repayment": "credit", "credit_balance": "credit", "expense": "expense", "expense_reverse": "expense",
    "supplier_payment": "supplier", "purchase_create": "supplier", "supplier_prices": "supplier",
    "profit": "analytics", "top_product": "analytics", "purchase_spending": "analytics", "forecast": "forecast",
    "purchase_plan": "optimization", "clarify": "analytics",
}


def display_amount(value: Decimal | str) -> str:
    return f"₹{Decimal(value):,.2f}"


async def unique_row(session: AsyncSession, model, shop_id: UUID, name: str | None, label: str):
    if not name:
        raise ValueError(f"Please provide the {label} name.")
    needle = ALIASES.get(name.casefold(), name).casefold()
    rows = (await session.scalars(select(model).where(model.shop_id == shop_id))).all()
    exact = [row for row in rows if row.name.casefold() == needle]
    candidates = exact or [row for row in rows if needle in row.name.casefold()]
    if len(candidates) != 1:
        raise ValueError(f"{label.capitalize()} '{name}' was not found or is ambiguous. Please choose the exact name.")
    return candidates[0]


def check_unit(spoken: str | None, actual: str) -> None:
    if not spoken:
        return
    equivalent = {"kilo": "kg", "kilogram": "kg", "किलो": "kg", "packets": "packet",
                  "पैकेट": "packet", "liter": "litre", "litres": "litre", "लीटर": "litre",
                  "pieces": "piece", "पीस": "piece"}
    if equivalent.get(spoken.casefold(), spoken.casefold()) != actual.casefold():
        raise ValueError(f"Unit is {actual}; please use that unit for this product.")


async def prepare_intent(session: AsyncSession, shop_id: UUID, member: ShopMembership,
                         intent: ExtractedIntent, projected_credit: Decimal = Decimal("0")) -> dict:
    kind = intent.kind
    base = {"kind": kind, "domain": DOMAIN[kind], "write": kind in WRITE_KINDS,
            "intent": intent.model_dump(mode="json")}
    if kind == "clarify":
        return {**base, "label": intent.question or "Please provide more detail.", "data": {}}
    if kind == "sale_reverse":
        if intent.record_id is None:
            raise ValueError("Provide the sale ID to reverse.")
        sale = await session.scalar(select(Sale).where(
            Sale.id == intent.record_id, Sale.shop_id == shop_id))
        if sale is None or sale.status != "completed":
            raise ValueError("That sale was not found or is already reversed.")
        return {**base, "label": f"Reverse sale {sale.id} for {display_amount(sale.total_amount)}",
                "data": {"sale_id": str(sale.id), "total_amount": str(sale.total_amount)}}
    if kind == "expense_reverse":
        if intent.record_id is None:
            raise ValueError("Provide the expense ID to reverse.")
        expense = await session.scalar(select(Expense).where(
            Expense.id == intent.record_id, Expense.shop_id == shop_id))
        if expense is None or expense.reversed_at is not None:
            raise ValueError("That expense was not found or is already reversed.")
        return {**base, "label": f"Reverse {display_amount(expense.amount)} {expense.category} expense",
                "data": {"expense_id": str(expense.id), "amount": str(expense.amount),
                         "category": expense.category}}
    if kind == "forecast":
        product_ids = None
        if intent.product_name:
            product = await unique_row(session, Product, shop_id, intent.product_name, "product")
            product_ids = [product.id]
        result = await generate_forecasts(session, shop_id, intent.horizon_days or 7, product_ids)
        return {**base, "label": "Demand forecast", "data": result}
    if kind == "purchase_plan":
        if intent.amount is None or intent.amount <= 0:
            raise ValueError("Please provide a positive purchasing budget.")
        product_ids = []
        for mention in intent.items:
            product = await unique_row(session, Product, shop_id, mention.name, "product")
            product_ids.append(product.id)
        if len(set(product_ids)) != len(product_ids):
            raise ValueError("Mention each product only once.")
        result = await create_plan(session, shop_id, member.user_id,
            PlanInput(budget=intent.amount, horizon_days=intent.horizon_days or 7,
                      objective=intent.objective or "profit", product_ids=product_ids or None))
        return {**base, "label": "Smart purchase plan", "data": result}
    if kind == "sale":
        if not intent.items:
            raise ValueError("Which product was sold, and how many units?")
        lines = []
        subtotal = Decimal("0")
        for mention in intent.items:
            product = await unique_row(session, Product, shop_id, mention.name, "product")
            if not product.active or mention.quantity is None or mention.quantity <= 0:
                raise ValueError(f"Provide a positive quantity for {product.name}.")
            check_unit(mention.unit, product.unit)
            stock = await session.scalar(select(func.coalesce(func.sum(InventoryBatch.remaining_quantity), 0)).where(
                InventoryBatch.shop_id == shop_id, InventoryBatch.product_id == product.id,
                InventoryBatch.remaining_quantity > 0,
                (InventoryBatch.expiry_date.is_(None) | (InventoryBatch.expiry_date >= datetime.now(IST).date())),
            ))
            if stock < mention.quantity:
                raise ValueError(f"Only {stock} {product.unit} of {product.name} is available.")
            lines.append({"product_id": str(product.id), "name": product.name, "quantity": str(mention.quantity),
                          "unit": product.unit, "unit_price": str(product.selling_price)})
            subtotal += money(mention.quantity * product.selling_price)
        if len({line["product_id"] for line in lines}) != len(lines):
            raise ValueError("Mention each product only once per sale.")
        total = intent.amount if intent.amount is not None else subtotal
        if total <= 0:
            raise ValueError("Sale total must be positive.")
        discount = Decimal("0")
        if total <= subtotal:
            discount = subtotal - total
        elif len(lines) == 1:
            price = money(total / Decimal(lines[0]["quantity"]))
            if money(price * Decimal(lines[0]["quantity"])) != total:
                raise ValueError("The total cannot be represented by a two-decimal unit price. Please specify a unit price.")
            lines[0]["unit_price"] = str(price)
        else:
            raise ValueError("The stated total exceeds the catalog subtotal. Please specify each unit price.")
        if intent.payment_method is None:
            raise ValueError("Was this sale paid in cash, by UPI, or on customer credit?")
        method = intent.payment_method
        customer_id = None
        if method == "credit":
            customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer")
            customer_id = str(customer.id)
        data = SaleInput.model_validate({
            "items": [{"product_id": line["product_id"], "quantity": line["quantity"],
                       "unit_price": line["unit_price"]} for line in lines],
            "discount_amount": discount, "payments": [{"method": method, "amount": total}],
            "customer_id": customer_id,
        })
        items_label = ", ".join(f"{row['quantity']} {row['unit']} {row['name']}" for row in lines)
        return {**base, "label": f"Sell {items_label} for {display_amount(total)} ({method})",
                "data": data.model_dump(mode="json"), "items": lines, "total": str(total)}
    if kind == "stock_receipt":
        if len(intent.items) != 1 or intent.items[0].quantity is None:
            raise ValueError("Name one product and quantity to add to stock.")
        mention = intent.items[0]
        product = await unique_row(session, Product, shop_id, mention.name, "product")
        if not product.active:
            raise ValueError("Product is inactive.")
        check_unit(mention.unit, product.unit)
        data = StockReceiptInput(product_id=product.id, quantity=mention.quantity,
                                 unit_cost=product.purchase_price)
        return {**base, "label": f"Receive {mention.quantity} {product.unit} of {product.name} at {display_amount(product.purchase_price)} each",
                "data": data.model_dump(mode="json"), "product_name": product.name,
                "items": [{"name": product.name, "quantity": str(mention.quantity), "unit": product.unit}]}
    if kind == "stock_adjustment":
        if len(intent.items) != 1 or intent.items[0].quantity is None or intent.items[0].quantity <= 0:
            raise ValueError("Name one product and a positive quantity to deduct.")
        mention = intent.items[0]
        product = await unique_row(session, Product, shop_id, mention.name, "product")
        check_unit(mention.unit, product.unit)
        batches = (await session.scalars(select(InventoryBatch).where(
            InventoryBatch.shop_id == shop_id, InventoryBatch.product_id == product.id,
            InventoryBatch.remaining_quantity > 0,
        ))).all()
        if len(batches) != 1:
            raise ValueError("Choose the specific inventory batch to adjust in the inventory page.")
        if batches[0].remaining_quantity < mention.quantity:
            raise ValueError(f"Only {batches[0].remaining_quantity} {product.unit} of {product.name} is available.")
        data = StockAdjustmentInput(batch_id=batches[0].id,
                                    quantity_change=-mention.quantity,
                                    reason=intent.adjustment_reason or "count_correction")
        return {**base, "label": f"Deduct {mention.quantity} {product.unit} of {product.name} ({data.reason})",
                "data": data.model_dump(mode="json"),
                "items": [{"name": product.name, "quantity": str(mention.quantity), "unit": product.unit}]}
    if kind == "purchase_create":
        supplier = await unique_row(session, Supplier, shop_id, intent.supplier_name, "supplier")
        if not intent.items:
            raise ValueError("Which products and quantities should be ordered?")
        lines = []
        subtotal = Decimal("0")
        for mention in intent.items:
            product = await unique_row(session, Product, shop_id, mention.name, "product")
            if not product.active or mention.quantity is None or mention.quantity <= 0:
                raise ValueError(f"Provide a positive quantity for {product.name}.")
            check_unit(mention.unit, product.unit)
            quote = await session.scalar(select(SupplierProduct).where(
                SupplierProduct.shop_id == shop_id, SupplierProduct.supplier_id == supplier.id,
                SupplierProduct.product_id == product.id,
            ))
            cost = mention.unit_cost if mention.unit_cost is not None else (
                quote.quoted_price if quote else None)
            if cost is None:
                raise ValueError(f"Provide a unit cost for {product.name}; no supplier quote is recorded.")
            lines.append({"product_id": product.id, "name": product.name, "quantity": mention.quantity,
                          "unit": product.unit, "unit_cost": cost})
            subtotal += money(mention.quantity * cost)
        if len({line["product_id"] for line in lines}) != len(lines):
            raise ValueError("Mention each product only once per purchase.")
        if intent.amount is not None and money(intent.amount) != subtotal:
            if len(lines) != 1:
                raise ValueError("The stated total differs from the supplier quotes. Provide each unit cost.")
            unit_cost = money(intent.amount / lines[0]["quantity"])
            if money(unit_cost * lines[0]["quantity"]) != intent.amount:
                raise ValueError("The total cannot be represented by a two-decimal unit cost.")
            lines[0]["unit_cost"] = unit_cost
            subtotal = intent.amount
        data = PurchaseInput(supplier_id=supplier.id, items=[
            {"product_id": line["product_id"], "quantity": line["quantity"],
             "unit_cost": line["unit_cost"]} for line in lines])
        names = ", ".join(f"{line['quantity']} {line['unit']} {line['name']}" for line in lines)
        return {**base, "label": f"Order {names} from {supplier.name} for {display_amount(subtotal)}",
                "data": data.model_dump(mode="json"), "total": str(subtotal),
                "items": [{"name": line["name"], "quantity": str(line["quantity"]),
                           "unit": line["unit"]} for line in lines]}
    if kind in ("credit_charge", "credit_repayment"):
        customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer")
        if intent.amount is None or intent.amount <= 0:
            raise ValueError("Provide a positive credit amount.")
        balance = await customer_balance(session, shop_id, customer.id) + projected_credit
        if kind == "credit_repayment":
            if intent.amount > balance:
                raise ValueError(f"{customer.name} owes only {display_amount(balance)}.")
            data = CreditRepaymentInput(customer_id=customer.id, amount=intent.amount,
                                        method=intent.payment_method if intent.payment_method in ("cash", "upi") else "cash")
            label = f"Record {display_amount(intent.amount)} repayment from {customer.name}"
        else:
            data = CreditChargeInput(customer_id=customer.id, amount=intent.amount)
            label = f"Add {display_amount(intent.amount)} to {customer.name}'s credit"
        return {**base, "label": label, "data": data.model_dump(mode="json"),
                "customer_name": customer.name, "current_balance": str(balance)}
    if kind == "expense":
        if intent.amount is None or intent.amount <= 0:
            raise ValueError("Provide a positive expense amount.")
        data = ExpenseInput(category=intent.category or "miscellaneous", amount=intent.amount)
        return {**base, "label": f"Record {display_amount(intent.amount)} {data.category} expense",
                "data": data.model_dump(mode="json")}
    if kind == "supplier_payment":
        supplier = await unique_row(session, Supplier, shop_id, intent.supplier_name, "supplier")
        if intent.amount is None or intent.amount <= 0:
            raise ValueError("Provide a positive supplier payment amount.")
        purchases = (await session.scalars(select(Purchase).where(
            Purchase.shop_id == shop_id, Purchase.supplier_id == supplier.id,
            Purchase.status != "cancelled",
        ))).all()
        outstanding = []
        for purchase in purchases:
            paid = await session.scalar(select(func.coalesce(func.sum(SupplierPayment.amount), 0)).where(
                SupplierPayment.shop_id == shop_id, SupplierPayment.purchase_id == purchase.id,
            ))
            if purchase.total_amount - paid > 0:
                outstanding.append((purchase, purchase.total_amount - paid))
        if len(outstanding) != 1:
            raise ValueError(f"Choose a purchase order for {supplier.name}; {len(outstanding)} unpaid orders were found.")
        purchase, remaining = outstanding[0]
        if intent.amount > remaining:
            raise ValueError(f"That order has only {display_amount(remaining)} outstanding.")
        data = SupplierPaymentInput(amount=intent.amount,
                                    method=intent.payment_method if intent.payment_method in ("cash", "upi") else "cash")
        return {**base, "label": f"Pay {display_amount(intent.amount)} to {supplier.name} for order {purchase.id}",
                "data": data.model_dump(mode="json"), "purchase_id": str(purchase.id)}
    if kind in ("sales_summary", "profit", "purchase_spending"):
        today = datetime.now(IST).date()
        summary = await calculate_summary(session, shop_id, today if intent.period == "today" else None,
                                          today if intent.period == "today" else None, None)
        label = {"sales_summary": "Sales", "profit": "Profit", "purchase_spending": "Purchase payments"}[kind]
        return {**base, "label": label, "data": {
            "period": intent.period or "month", "start_date": summary["start_date"],
            "end_date": summary["end_date"], "revenue": summary["revenue"],
            "gross_profit": summary["gross_profit"], "net_operating_profit": summary["net_operating_profit"],
            "purchase_payments": summary["purchase_payments"], "sales_count": summary["sales_count"],
            "daily_trend": summary["daily_trend"],
        }}
    if kind == "top_product":
        today = datetime.now(IST).date()
        summary = await calculate_summary(session, shop_id, today if intent.period == "today" else None,
                                          today if intent.period == "today" else None, None)
        return {**base, "label": "Most profitable products", "data": {
            "start_date": summary["start_date"], "end_date": summary["end_date"],
            "products": summary["most_profitable_products"][:5],
        }}
    if kind == "inventory":
        rows = await inventory_summary(shop_id, member, session)
        if intent.product_name:
            product = await unique_row(session, Product, shop_id, intent.product_name, "product")
            rows = [row for row in rows if row["product_id"] == str(product.id)]
        return {**base, "label": "Current stock", "data": {"products": rows[:30]}}
    if kind in ("low_stock", "expiring"):
        alerts = await inventory_alerts(shop_id, 7, 30, member, session)
        return {**base, "label": "Low stock" if kind == "low_stock" else "Expiring within 7 days",
                "data": {"products": alerts["low_stock"] if kind == "low_stock" else alerts["expiring"]}}
    if kind == "credit_balance":
        if intent.customer_name:
            customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer")
            data = {"customer_name": customer.name, "outstanding": str(await customer_balance(session, shop_id, customer.id))}
        else:
            data = {"customers": await credit_balances(shop_id, member, session)}
        return {**base, "label": "Customer credit", "data": data}
    if kind == "supplier_prices":
        product = await unique_row(session, Product, shop_id, intent.product_name, "product")
        rows = (await session.execute(select(SupplierProduct, Supplier.name).join(
            Supplier, Supplier.id == SupplierProduct.supplier_id
        ).where(SupplierProduct.shop_id == shop_id, SupplierProduct.product_id == product.id)
        .order_by(SupplierProduct.quoted_price))).all()
        data = [{"supplier": name, "price": str(quote.quoted_price),
                 "minimum_order_quantity": str(quote.minimum_order_quantity)} for quote, name in rows]
        return {**base, "label": f"Recorded prices for {product.name}", "data": {"quotes": data}}
    raise ValueError("This command is not supported yet.")


def apply_edit(intent: ExtractedIntent, edit: StepEdit | None) -> ExtractedIntent:
    if edit is None:
        return intent
    data = intent.model_dump()
    if edit.amount is not None:
        data["amount"] = edit.amount
    if edit.payment_method is not None:
        data["payment_method"] = edit.payment_method
    if edit.quantity is not None:
        if len(intent.items) != 1:
            raise ValueError("Quantity edits require a single-product step.")
        data["items"][0]["quantity"] = edit.quantity
    return ExtractedIntent.model_validate(data)


async def execute_step(session: AsyncSession, shop_id: UUID, member: ShopMembership,
                       request_id: UUID, conversation_id: UUID, index: int, step: dict) -> dict:
    prior = await session.scalar(select(AssistantAudit).where(
        AssistantAudit.request_id == request_id, AssistantAudit.step_index == index,
    ))
    if prior:
        return prior.result
    kind = step["kind"]
    data = step["data"]
    key = f"assistant-{request_id}-{index}"
    if kind == "sale":
        result = await create_sale(shop_id, SaleInput.model_validate(data), key, member, session)
    elif kind == "sale_reverse":
        result = await reverse_sale(shop_id, UUID(data["sale_id"]), key, member, session)
    elif kind == "stock_receipt":
        result = await receive_stock(shop_id, StockReceiptInput.model_validate(data), key, member, session)
    elif kind == "stock_adjustment":
        result = await adjust_stock(shop_id, StockAdjustmentInput.model_validate(data), key, member, session)
    elif kind == "credit_charge":
        result = await add_credit_charge(shop_id, CreditChargeInput.model_validate(data), key, member, session)
    elif kind == "credit_repayment":
        result = await add_repayment(shop_id, CreditRepaymentInput.model_validate(data), key, member, session)
    elif kind == "expense":
        result = await create_expense(shop_id, ExpenseInput.model_validate(data), key, member, session)
    elif kind == "expense_reverse":
        result = await reverse_expense(shop_id, UUID(data["expense_id"]), key, member, session)
    elif kind == "supplier_payment":
        result = await pay_supplier(shop_id, UUID(step["purchase_id"]), SupplierPaymentInput.model_validate(data),
                                    key, member, session)
    elif kind == "purchase_create":
        result = await create_purchase(shop_id, PurchaseInput.model_validate(data), key, member, session)
    else:
        raise ValueError("Unsupported write operation")
    clean = json_value(result)
    session.add(AssistantAudit(shop_id=shop_id, conversation_id=conversation_id, request_id=request_id,
                               step_index=index, action=kind, status="completed", payload=data, result=clean))
    if session.info.get("defer_commit"):
        await session.flush()
    else:
        await session.commit()
    return clean
