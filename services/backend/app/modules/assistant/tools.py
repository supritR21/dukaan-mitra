"""Shop-scoped business tools used by the assistant graph."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.assistant.models import AssistantAudit
from app.modules.assistant.schemas import ExtractedIntent, StepEdit
from app.modules.catalog.inventory_router import adjust_stock, inventory_alerts, inventory_summary, receive_stock
from app.modules.catalog.aliases import normalize_name
from app.modules.catalog.models import InventoryBatch, Product
from app.modules.catalog.router import save_product
from app.modules.entities.resolver import ResolutionError, assert_unique_name, resolve_row
from app.modules.finance.analytics_router import calculate_summary
from app.modules.forecasting.service import generate_forecasts
from app.modules.finance.router import (
    add_credit_charge, add_repayment, create_expense, credit_balances, customer_balance,
    reverse_expense,
)
from app.modules.finance.models import Expense
from app.modules.operations.idempotency import json_value
from app.modules.operations.schemas import (
    CreditChargeInput, CreditRepaymentInput, CustomerInput, ExpenseInput, ProductInput, PurchaseInput, SaleInput,
    StockAdjustmentInput, StockReceiptInput,
    SupplierPaymentInput,
)
from app.modules.optimization.schemas import PlanInput
from app.modules.optimization.service import create_plan
from app.modules.parties.models import Customer, Supplier, SupplierProduct
from app.modules.parties.router import save_customer
from app.modules.purchases.models import Purchase, SupplierPayment
from app.modules.purchases.router import create_purchase, pay_supplier, receive_purchase
from app.modules.sales.models import Sale
from app.modules.sales.router import create_sale, money, reverse_sale
from app.modules.shops.models import ShopMembership

IST = timezone(timedelta(hours=5, minutes=30))


class NeedsClarification(ValueError):
    """A required transaction detail is missing."""
WRITE_KINDS = {"sale", "sale_reverse", "stock_receipt", "stock_adjustment", "credit_charge", "credit_repayment", "expense", "expense_reverse", "supplier_payment", "purchase_create", "product_create", "customer_create", "product_alias", "customer_alias", "product_update", "customer_update"}
DOMAIN = {
    "sale": "sales", "sale_reverse": "sales", "sales_summary": "sales", "stock_receipt": "inventory",
    "stock_adjustment": "inventory", "inventory": "inventory",
    "low_stock": "inventory", "expiring": "inventory", "credit_charge": "credit",
    "credit_repayment": "credit", "credit_balance": "credit", "expense": "expense", "expense_reverse": "expense",
    "supplier_payment": "supplier", "purchase_create": "supplier", "supplier_prices": "supplier",
    "profit": "analytics", "top_product": "analytics", "purchase_spending": "analytics", "forecast": "forecast",
    "purchase_plan": "optimization", "clarify": "analytics",
    "product_create": "inventory", "product_alias": "inventory", "product_update": "inventory",
    "customer_create": "credit", "customer_alias": "credit", "customer_update": "credit",
}


def display_amount(value: Decimal | str) -> str:
    return f"₹{Decimal(value):,.2f}"


async def unique_row(session: AsyncSession, model, shop_id: UUID, name: str | None, label: str,
                     variants: list[str] | None = None):
    if not name:
        raise NeedsClarification(f"Please provide the {label} name.")
    return await resolve_row(session, model, shop_id, name, variants)


def verified_name(row, spoken: str | None) -> bool:
    needle = normalize_name(spoken or "")
    return bool(needle and needle in {normalize_name(value) for value in
                                     [row.name, *(getattr(row, "aliases", None) or [])]})


UNIT_FACTORS = {
    "kg": ("mass", Decimal("1000")), "kilo": ("mass", Decimal("1000")),
    "kilogram": ("mass", Decimal("1000")), "kilograms": ("mass", Decimal("1000")),
    "किलो": ("mass", Decimal("1000")), "g": ("mass", Decimal("1")),
    "gram": ("mass", Decimal("1")), "grams": ("mass", Decimal("1")), "ग्राम": ("mass", Decimal("1")),
    "litre": ("volume", Decimal("1000")), "litres": ("volume", Decimal("1000")),
    "liter": ("volume", Decimal("1000")), "liters": ("volume", Decimal("1000")),
    "लीटर": ("volume", Decimal("1000")), "ml": ("volume", Decimal("1")),
    "millilitre": ("volume", Decimal("1")), "milliliter": ("volume", Decimal("1")),
    "packet": ("packet", Decimal("1")), "packets": ("packet", Decimal("1")),
    "पैकेट": ("packet", Decimal("1")), "piece": ("piece", Decimal("1")),
    "pieces": ("piece", Decimal("1")), "पीस": ("piece", Decimal("1")),
    "dozen": ("piece", Decimal("12")), "दर्जन": ("piece", Decimal("12")),
}


def convert_quantity(quantity: Decimal, spoken: str | None, actual: str) -> Decimal:
    if not spoken:
        return quantity
    source = UNIT_FACTORS.get(spoken.casefold())
    target = UNIT_FACTORS.get(actual.casefold())
    if source is None or target is None or source[0] != target[0]:
        raise ValueError(f"Unit is {actual}; {spoken} cannot be used for this product.")
    converted = quantity * source[1] / target[1]
    if converted <= 0 or converted.as_tuple().exponent < -3:
        raise ValueError(f"Quantity must be a positive amount in {actual} with at most three decimals.")
    return converted


def check_unit(spoken: str | None, actual: str) -> None:
    convert_quantity(Decimal("1"), spoken, actual)


def canonical_unit(spoken: str) -> str:
    unit = UNIT_FACTORS.get(spoken.casefold())
    if unit is None:
        raise NeedsClarification(f"What unit should be used for this product? '{spoken}' is not supported.")
    family, factor = unit
    return {("mass", Decimal("1000")): "kg", ("mass", Decimal("1")): "g",
            ("volume", Decimal("1000")): "litre", ("volume", Decimal("1")): "ml",
            ("piece", Decimal("1")): "piece", ("piece", Decimal("12")): "piece",
            ("packet", Decimal("1")): "packet"}[(family, factor)]


async def prepare_intent(session: AsyncSession, shop_id: UUID, member: ShopMembership,
                         intent: ExtractedIntent, projected_credit: Decimal = Decimal("0"),
                         planned_customers: set[str] | None = None) -> dict:
    kind = intent.kind
    base = {"kind": kind, "domain": DOMAIN[kind], "write": kind in WRITE_KINDS,
            "intent": intent.model_dump(mode="json")}
    if kind == "product_create":
        name = intent.product_name or (intent.items[0].name if intent.items else None)
        if not name:
            raise NeedsClarification("What is the new product's name?")
        existing = await resolve_row(session, Product, shop_id, name, intent.product_variants,
                                     allow_missing=True)
        if existing:
            if intent.items and intent.items[0].quantity is not None:
                mention = intent.items[0].model_copy(update={
                    "name": existing.name, "search_variants": [],
                    "unit_cost": intent.purchase_price if intent.purchase_price is not None
                    else intent.items[0].unit_cost})
                if intent.receive_inventory and not intent.supplier_name:
                    raise NeedsClarification(f"{existing.name} already exists. Which supplier did this stock come from?")
                return await prepare_intent(session, shop_id, member, ExtractedIntent(
                    kind="purchase_create" if intent.supplier_name else "stock_receipt",
                    items=[mention], supplier_name=intent.supplier_name,
                    receive_inventory=intent.receive_inventory, explicit_action=intent.explicit_action))
            raise NeedsClarification(f"{existing.name} already exists. How much stock should I add?")
        if len(intent.items) > 1:
            raise NeedsClarification("Create one new product at a time, then add its stock.")
        mention = intent.items[0] if intent.items else None
        spoken_unit = intent.product_unit or (mention.unit if mention else None)
        if not spoken_unit:
            raise NeedsClarification(f"What unit should {name} use (kg, litre, packet, or piece)?")
        unit = canonical_unit(spoken_unit)
        cost = intent.purchase_price if intent.purchase_price is not None else (mention.unit_cost if mention else None)
        if cost is None or intent.selling_price is None:
            raise NeedsClarification(f"What are the purchase and selling prices per {unit} for {name}?")
        sku = intent.sku or "AI-" + sha256(f"{shop_id}:{normalize_name(name)}".encode()).hexdigest()[:12].upper()
        product_data = ProductInput(sku=sku, name=name, unit=unit,
                                    purchase_price=cost, selling_price=intent.selling_price)
        quantity = None
        if mention and mention.quantity is not None:
            quantity = convert_quantity(mention.quantity, mention.unit, unit)
        if intent.receive_inventory and not intent.supplier_name:
            raise NeedsClarification(f"Which supplier did you purchase {name} from?")
        supplier_id = None
        if intent.supplier_name:
            supplier = await unique_row(session, Supplier, shop_id, intent.supplier_name, "supplier")
            supplier_id = str(supplier.id)
        if supplier_id and quantity is None:
            raise NeedsClarification(f"How many {unit} of {name} did you order?")
        label = f"Create {name} at {display_amount(cost)} cost and {display_amount(intent.selling_price)} selling price per {unit}"
        if quantity is not None:
            label += f"; {'receive' if intent.receive_inventory or not supplier_id else 'order'} {quantity} {unit}"
        return {**base, "label": label, "data": product_data.model_dump(mode="json"),
                "initial_quantity": str(quantity) if quantity is not None else None,
                "supplier_id": supplier_id, "receive_inventory": intent.receive_inventory}
    if kind == "customer_create":
        if not intent.customer_name:
            raise NeedsClarification("What is the new customer's name?")
        existing = await resolve_row(session, Customer, shop_id, intent.customer_name,
                                     intent.customer_variants, allow_missing=True)
        if existing:
            raise NeedsClarification(f"{existing.name} already exists. I can use that customer record.")
        data = CustomerInput(name=intent.customer_name, phone=intent.customer_phone)
        return {**base, "label": f"Create customer {data.name}", "data": data.model_dump(mode="json")}
    if kind in {"product_alias", "product_update"}:
        product = await unique_row(session, Product, shop_id, intent.product_name, "product",
                                   intent.product_variants)
        aliases = list(product.aliases or [])
        if kind == "product_alias":
            if not intent.alias_name:
                raise NeedsClarification(f"What alternate name should refer to {product.name}?")
            aliases.append(intent.alias_name.strip())
        elif intent.purchase_price is None and intent.selling_price is None and intent.product_unit is None:
            raise NeedsClarification("Which product price or unit should I change?")
        if intent.product_unit and canonical_unit(intent.product_unit) != product.unit and await session.scalar(
            select(InventoryBatch.id).where(InventoryBatch.shop_id == shop_id,
                                            InventoryBatch.product_id == product.id).limit(1)
        ):
            raise ValueError("Change existing stock before changing this product's unit.")
        await assert_unique_name(session, Product, shop_id, product.name, aliases, product.id)
        data = ProductInput(sku=product.sku, name=product.name, aliases=aliases,
                            category_id=product.category_id,
                            unit=canonical_unit(intent.product_unit) if intent.product_unit else product.unit,
                            purchase_price=intent.purchase_price if intent.purchase_price is not None else product.purchase_price,
                            selling_price=intent.selling_price if intent.selling_price is not None else product.selling_price,
                            minimum_stock=product.minimum_stock)
        return {**base, "label": f"Update {product.name}" +
                (f" with alias {intent.alias_name}" if kind == "product_alias" else ""),
                "data": data.model_dump(mode="json"), "product_id": str(product.id)}
    if kind in {"customer_alias", "customer_update"}:
        customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer",
                                    intent.customer_variants)
        aliases = list(customer.aliases or [])
        if kind == "customer_alias":
            if not intent.alias_name:
                raise NeedsClarification(f"What alternate name should refer to {customer.name}?")
            aliases.append(intent.alias_name.strip())
        elif intent.customer_phone is None:
            raise NeedsClarification("What phone number should I save for this customer?")
        await assert_unique_name(session, Customer, shop_id, customer.name, aliases, customer.id)
        data = CustomerInput(name=customer.name, aliases=aliases,
                             phone=intent.customer_phone if intent.customer_phone is not None else customer.phone)
        return {**base, "label": f"Update {customer.name}" +
                (f" with alias {intent.alias_name}" if kind == "customer_alias" else ""),
                "data": data.model_dump(mode="json"), "customer_id": str(customer.id)}
    if kind == "clarify":
        return {**base, "label": intent.question or "Please provide more detail.", "data": {}}
    if kind == "sale_reverse":
        if intent.record_id is None:
            raise NeedsClarification("Provide the sale ID to reverse.")
        sale = await session.scalar(select(Sale).where(
            Sale.id == intent.record_id, Sale.shop_id == shop_id))
        if sale is None or sale.status != "completed":
            raise ValueError("That sale was not found or is already reversed.")
        return {**base, "label": f"Reverse sale {sale.id} for {display_amount(sale.total_amount)}",
                "data": {"sale_id": str(sale.id), "total_amount": str(sale.total_amount)}}
    if kind == "expense_reverse":
        if intent.record_id is None:
            raise NeedsClarification("Provide the expense ID to reverse.")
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
            product = await unique_row(session, Product, shop_id, intent.product_name, "product", intent.product_variants)
            product_ids = [product.id]
        result = await generate_forecasts(session, shop_id, intent.horizon_days or 7, product_ids)
        return {**base, "label": "Demand forecast", "data": result}
    if kind == "purchase_plan":
        if intent.amount is None or intent.amount <= 0:
            raise ValueError("Please provide a positive purchasing budget.")
        product_ids = []
        for mention in intent.items:
            product = await unique_row(session, Product, shop_id, mention.name, "product", mention.search_variants)
            product_ids.append(product.id)
        if len(set(product_ids)) != len(product_ids):
            raise ValueError("Mention each product only once.")
        result = await create_plan(session, shop_id, member.user_id,
            PlanInput(budget=intent.amount, horizon_days=intent.horizon_days or 7,
                      objective=intent.objective or "profit", product_ids=product_ids or None))
        return {**base, "label": "Smart purchase plan", "data": result}
    if kind == "sale":
        if not intent.items:
            raise NeedsClarification("Which product was sold, and how many units?")
        lines = []
        subtotal = Decimal("0")
        verified_entities = True
        for mention in intent.items:
            product = await unique_row(session, Product, shop_id, mention.name, "product", mention.search_variants)
            verified_entities = verified_entities and verified_name(product, mention.name)
            if mention.quantity is None:
                raise NeedsClarification(f"How many {product.name} were sold?")
            if not product.active or mention.quantity <= 0:
                raise ValueError(f"Provide a positive quantity for {product.name}.")
            quantity = convert_quantity(mention.quantity, mention.unit, product.unit)
            stock = await session.scalar(select(func.coalesce(func.sum(InventoryBatch.remaining_quantity), 0)).where(
                InventoryBatch.shop_id == shop_id, InventoryBatch.product_id == product.id,
                InventoryBatch.remaining_quantity > 0,
                (InventoryBatch.expiry_date.is_(None) | (InventoryBatch.expiry_date >= datetime.now(IST).date())),
            ))
            if stock < quantity:
                raise ValueError(f"Only {stock} {product.unit} of {product.name} is available.")
            lines.append({"product_id": str(product.id), "name": product.name, "quantity": str(quantity),
                          "unit": product.unit, "unit_price": str(product.selling_price)})
            subtotal += money(quantity * product.selling_price)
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
            raise NeedsClarification("Was this sale paid in cash, by UPI, or on customer credit?")
        method = intent.payment_method
        customer_id = None
        if method == "credit":
            try:
                customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer",
                                            intent.customer_variants)
                customer_id = str(customer.id)
                verified_entities = verified_entities and verified_name(customer, intent.customer_name)
            except ResolutionError as exc:
                planned = planned_customers or set()
                names = {normalize_name(value) for value in [intent.customer_name or "", *intent.customer_variants]}
                if exc.kind != "missing" or not planned.intersection(names):
                    raise
                customer_id = str(UUID(int=0))
                verified_entities = False
        data = SaleInput.model_validate({
            "items": [{"product_id": line["product_id"], "quantity": line["quantity"],
                       "unit_price": line["unit_price"]} for line in lines],
            "discount_amount": discount, "payments": [{"method": method, "amount": total}],
            "customer_id": customer_id,
        })
        items_label = ", ".join(f"{row['quantity']} {row['unit']} {row['name']}" for row in lines)
        return {**base, "label": f"Sell {items_label} for {display_amount(total)} ({method})",
                "data": data.model_dump(mode="json"), "items": lines, "total": str(total),
                "deferred_customer": customer_id == str(UUID(int=0)),
                "unverified_resolution": not verified_entities}
    if kind == "stock_receipt":
        if len(intent.items) != 1 or intent.items[0].quantity is None:
            raise NeedsClarification("Name one product and quantity to add to stock.")
        mention = intent.items[0]
        product = await unique_row(session, Product, shop_id, mention.name, "product", mention.search_variants)
        if not product.active:
            raise ValueError("Product is inactive.")
        quantity = convert_quantity(mention.quantity, mention.unit, product.unit)
        cost = mention.unit_cost if mention.unit_cost is not None else product.purchase_price
        if cost is None:
            raise NeedsClarification(f"What was the unit cost for {product.name}?")
        data = StockReceiptInput(product_id=product.id, quantity=quantity,
                                 unit_cost=cost)
        return {**base, "label": f"Receive {quantity} {product.unit} of {product.name} at {display_amount(cost)} each",
                "data": data.model_dump(mode="json"), "product_name": product.name,
                "items": [{"name": product.name, "quantity": str(quantity), "unit": product.unit}],
                "unverified_resolution": not verified_name(product, mention.name)}
    if kind == "stock_adjustment":
        if len(intent.items) != 1 or intent.items[0].quantity is None or intent.items[0].quantity <= 0:
            raise ValueError("Name one product and a positive quantity to deduct.")
        mention = intent.items[0]
        product = await unique_row(session, Product, shop_id, mention.name, "product", mention.search_variants)
        quantity = convert_quantity(mention.quantity, mention.unit, product.unit)
        batches = (await session.scalars(select(InventoryBatch).where(
            InventoryBatch.shop_id == shop_id, InventoryBatch.product_id == product.id,
            InventoryBatch.remaining_quantity > 0,
        ))).all()
        if len(batches) != 1:
            raise ValueError("Choose the specific inventory batch to adjust in the inventory page.")
        if batches[0].remaining_quantity < quantity:
            raise ValueError(f"Only {batches[0].remaining_quantity} {product.unit} of {product.name} is available.")
        data = StockAdjustmentInput(batch_id=batches[0].id,
                                    quantity_change=-quantity,
                                    reason=intent.adjustment_reason or "count_correction")
        return {**base, "label": f"Deduct {quantity} {product.unit} of {product.name} ({data.reason})",
                "data": data.model_dump(mode="json"),
                "items": [{"name": product.name, "quantity": str(quantity), "unit": product.unit}]}
    if kind == "purchase_create":
        if intent.supplier_name:
            supplier = await unique_row(session, Supplier, shop_id, intent.supplier_name, "supplier")
        else:
            suppliers = (await session.scalars(select(Supplier).where(Supplier.shop_id == shop_id))).all()
            if len(suppliers) != 1:
                raise NeedsClarification("Which supplier provided these goods?")
            supplier = suppliers[0]
        if not intent.items:
            raise NeedsClarification("Which products and quantities should be ordered?")
        lines = []
        subtotal = Decimal("0")
        for mention in intent.items:
            product = await unique_row(session, Product, shop_id, mention.name, "product", mention.search_variants)
            if not product.active or mention.quantity is None or mention.quantity <= 0:
                raise ValueError(f"Provide a positive quantity for {product.name}.")
            quantity = convert_quantity(mention.quantity, mention.unit, product.unit)
            quote = await session.scalar(select(SupplierProduct).where(
                SupplierProduct.shop_id == shop_id, SupplierProduct.supplier_id == supplier.id,
                SupplierProduct.product_id == product.id,
            ))
            cost = mention.unit_cost if mention.unit_cost is not None else (
                quote.quoted_price if quote else None)
            if cost is None:
                raise NeedsClarification(f"What was the unit cost for {product.name}? No supplier quote is recorded.")
            lines.append({"product_id": product.id, "name": product.name, "quantity": quantity,
                          "unit": product.unit, "unit_cost": cost})
            subtotal += money(quantity * cost)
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
        verb = "Receive" if intent.receive_inventory else "Order"
        return {**base, "label": f"{verb} {names} from {supplier.name} for {display_amount(subtotal)}",
                "data": data.model_dump(mode="json"), "total": str(subtotal),
                "receive_inventory": intent.receive_inventory,
                "items": [{"name": line["name"], "quantity": str(line["quantity"]),
                           "unit": line["unit"]} for line in lines]}
    if kind in ("credit_charge", "credit_repayment"):
        customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer", intent.customer_variants)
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
                "customer_name": customer.name, "current_balance": str(balance),
                "unverified_resolution": not verified_name(customer, intent.customer_name)}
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
            product = await unique_row(session, Product, shop_id, intent.product_name, "product", intent.product_variants)
            rows = [row for row in rows if row["product_id"] == str(product.id)]
        return {**base, "label": "Current stock", "data": {"products": rows[:30]}}
    if kind in ("low_stock", "expiring"):
        alerts = await inventory_alerts(shop_id, 7, 30, member, session)
        return {**base, "label": "Low stock" if kind == "low_stock" else "Expiring within 7 days",
                "data": {"products": alerts["low_stock"] if kind == "low_stock" else alerts["expiring"]}}
    if kind == "credit_balance":
        if intent.customer_name:
            customer = await unique_row(session, Customer, shop_id, intent.customer_name, "customer", intent.customer_variants)
            data = {"customer_name": customer.name, "outstanding": str(await customer_balance(session, shop_id, customer.id))}
        else:
            data = {"customers": await credit_balances(shop_id, member, session)}
        return {**base, "label": "Customer credit", "data": data}
    if kind == "supplier_prices":
        product = await unique_row(session, Product, shop_id, intent.product_name, "product", intent.product_variants)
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
        if intent.kind == "sale" and intent.amount is not None and edit.amount is None:
            original_quantity = intent.items[0].quantity
            if original_quantity is not None and original_quantity > 0:
                data["amount"] = money(intent.amount * edit.quantity / original_quantity)
        elif intent.kind == "purchase_create" and intent.amount is not None and edit.amount is None:
            data["amount"] = None
        data["items"][0]["quantity"] = edit.quantity
        if edit.unit is not None:
            data["items"][0]["unit"] = edit.unit
    if edit.add_items:
        if intent.kind not in {"sale", "purchase_create"}:
            raise ValueError("Products can be added only to a sale or purchase.")
        data["items"].extend(item.model_dump(mode="json") for item in edit.add_items)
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
    if kind == "product_create":
        result = await save_product(session, shop_id, ProductInput.model_validate(data))
        quantity = step.get("initial_quantity")
        if quantity is not None:
            product_id = UUID(result["id"])
            if step.get("supplier_id"):
                purchase = await create_purchase(shop_id, PurchaseInput.model_validate({
                    "supplier_id": step["supplier_id"], "items": [{"product_id": product_id,
                    "quantity": quantity, "unit_cost": data["purchase_price"]}]}),
                    f"{key}-purchase", member, session)
                if step.get("receive_inventory"):
                    purchase = await receive_purchase(shop_id, UUID(purchase["id"]),
                                                      f"{key}-receive", member, session)
                result["purchase"] = purchase
            else:
                result["initial_stock"] = await receive_stock(shop_id, StockReceiptInput(
                    product_id=product_id, quantity=Decimal(quantity),
                    unit_cost=Decimal(str(data["purchase_price"]))), f"{key}-stock", member, session)
            result["quantity"] = quantity if not step.get("supplier_id") or step.get("receive_inventory") else "0"
    elif kind == "customer_create":
        result = await save_customer(session, shop_id, CustomerInput.model_validate(data))
    elif kind in {"product_alias", "product_update"}:
        product = await session.scalar(select(Product).where(Product.id == UUID(step["product_id"]),
                                                      Product.shop_id == shop_id))
        if product is None:
            raise ValueError("Product was removed before confirmation.")
        result = await save_product(session, shop_id, ProductInput.model_validate(data), product)
    elif kind in {"customer_alias", "customer_update"}:
        customer = await session.scalar(select(Customer).where(Customer.id == UUID(step["customer_id"]),
                                                        Customer.shop_id == shop_id))
        if customer is None:
            raise ValueError("Customer was removed before confirmation.")
        result = await save_customer(session, shop_id, CustomerInput.model_validate(data), customer)
    elif kind == "sale":
        result = await create_sale(shop_id, SaleInput.model_validate(data), key, member, session)
        costs = sum((Decimal(str(item["quantity"])) * Decimal(str(item["unit_cost"]))
                     for item in result["items"]), Decimal("0"))
        product_ids = {UUID(item["product_id"]) for item in result["items"]}
        stock = (await session.execute(select(
            InventoryBatch.product_id,
            func.coalesce(func.sum(InventoryBatch.remaining_quantity), 0),
        ).where(InventoryBatch.shop_id == shop_id, InventoryBatch.product_id.in_(product_ids))
        .group_by(InventoryBatch.product_id))).all()
        result = {**result, "gross_profit": str(money(Decimal(str(result["total_amount"])) - costs)),
                  "remaining_stock": {str(product_id): str(quantity) for product_id, quantity in stock}}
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
        if step.get("receive_inventory"):
            result = await receive_purchase(shop_id, UUID(result["id"]), f"{key}-receive", member, session)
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
