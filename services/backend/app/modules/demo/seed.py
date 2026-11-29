"""Deterministic, isolated synthetic kirana data for a signed-in user's demo shop."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from random import Random
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import InventoryBatch, Product, StockMovement
from app.modules.finance.models import CreditTransaction, Expense
from app.modules.parties.models import Customer, Supplier, SupplierProduct
from app.modules.sales.models import Payment, Sale, SaleItem
from app.modules.shops.models import Shop, ShopMembership
from app.modules.shops.schemas import InitialProduct, ShopCreate
from app.modules.shops.service import create_shop_records

CATALOG: dict[str, list[str]] = {
    "Staples": ["Rice", "Atta", "Toor dal", "Sugar", "Salt", "Poha", "Sooji", "Maida"],
    "Dairy": ["Milk", "Curd", "Paneer", "Ghee", "Butter", "Cheese", "Lassi", "Buttermilk"],
    "Snacks": ["Biscuits", "Chips", "Namkeen", "Rusk", "Peanuts", "Wafers", "Cookies", "Popcorn"],
    "Beverages": ["Tea", "Coffee", "Juice", "Water", "Soda", "Sharbat", "Energy drink", "Cocoa"],
    "Cooking": ["Mustard oil", "Sunflower oil", "Groundnut oil", "Refined oil", "Turmeric", "Chilli powder", "Cumin", "Coriander"],
    "Personal care": ["Soap", "Shampoo", "Toothpaste", "Toothbrush", "Detergent", "Dishwash", "Sanitizer", "Talc"],
    "Household": ["Matches", "Candles", "Batteries", "Tissues", "Foil", "Garbage bags", "Mosquito coil", "Incense"],
    "Produce": ["Onions", "Potatoes", "Tomatoes", "Bananas", "Apples", "Lemons", "Green chillies", "Ginger"],
}

SUPPLIER_NAMES = [
    "Bharat Wholesale", "Shakti Distributors", "Fresh Farm Supply", "Sagar Foods",
    "Annapurna Traders", "City Dairy Depot", "Sunrise FMCG", "Metro Kirana Supply",
]

CUSTOMER_FIRST_NAMES = [
    "Ramesh", "Sita", "Amit", "Pooja", "Sanjay", "Neha", "Vikas", "Asha",
    "Rahul", "Meena", "Deepak", "Priya", "Manoj", "Kavita", "Arjun", "Rekha",
    "Nitin", "Sunita", "Ravi", "Anita",
]

SPECIAL_COSTS = {"Rice": 45, "Milk": 45, "Biscuits": 12, "Mustard oil": 120, "Soap": 25}
LOW_STOCK = {"Rice", "Milk", "Biscuits", "Mustard oil"}
PERISHABLE = {"Dairy", "Produce"}


def _utc(day: date, hour: int = 12) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(
        timezone.utc
    )


def _first_month(day: date, months_back: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months_back
    return date(month_index // 12, month_index % 12 + 1, 1)


def _month_end(day: date) -> date:
    next_month = _first_month(date(day.year, day.month, 1), -1)
    return next_month - timedelta(days=1)


def _catalog_rows() -> list[tuple[str, str, str, str, Decimal, Decimal]]:
    rows = []
    for category, names in CATALOG.items():
        for name in names:
            index = len(rows)
            unit = (
                "litre" if name in {"Milk", "Mustard oil", "Sunflower oil", "Groundnut oil", "Refined oil", "Juice", "Water"}
                else "kg" if category in {"Staples", "Produce"}
                else "packet" if category in {"Snacks", "Beverages"}
                else "piece"
            )
            cost = Decimal(SPECIAL_COSTS.get(name, 15 + (index * 11) % 85))
            price = (cost * Decimal("1.23")).quantize(Decimal("0.01"))
            sku = f"DM-{index + 1:03d}"
            rows.append((category, name, sku, unit, cost, price))
    return rows


async def create_or_get_demo_shop(session: AsyncSession, user_id: str) -> UUID:
    rng = Random(20261128)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    rows = _catalog_rows()

    async with session.begin():
        existing = await session.scalar(
            select(Shop.id)
            .join(ShopMembership, ShopMembership.shop_id == Shop.id)
            .where(ShopMembership.user_id == user_id, Shop.is_demo.is_(True))
        )
        if existing:
            return existing

        create = ShopCreate(
            name="Annapurna Demo Kirana",
            category="Kirana",
            owner_name="Demo Shopkeeper",
            location="Lucknow, Uttar Pradesh",
            preferred_language="hi",
            opening_hours={"open": "08:00", "close": "22:00"},
            categories=list(CATALOG),
            initial_products=[
                InitialProduct(
                    sku=sku, name=name, category=category, unit=unit,
                    purchase_price=cost, selling_price=price, quantity=Decimal("0"),
                    minimum_stock=Decimal("5"),
                )
                for category, name, sku, unit, cost, price in rows
            ],
        )
        shop_id = await create_shop_records(session, user_id, create, is_demo=True)
        products = (
            await session.scalars(select(Product).where(Product.shop_id == shop_id))
        ).all()
        by_sku = {product.sku: product for product in products}

        suppliers = [Supplier(id=uuid4(), shop_id=shop_id, name=name) for name in SUPPLIER_NAMES]
        customers = [
            Customer(
                id=uuid4(), shop_id=shop_id,
                name=f"{first} {('Sharma', 'Yadav')[index % 2]}",
            )
            for index, first in enumerate(CUSTOMER_FIRST_NAMES * 2)
        ]
        session.add_all([*suppliers, *customers])
        await session.flush()

        supplier_quotes = []
        for index, (_, _, sku, _, cost, _) in enumerate(rows):
            product = by_sku[sku]
            for offset in (0, 1):
                supplier = suppliers[(index + offset) % len(suppliers)]
                multiplier = Decimal("0.98") if offset == 0 else Decimal("1.04")
                supplier_quotes.append(
                    SupplierProduct(
                        shop_id=shop_id, supplier_id=supplier.id, product_id=product.id,
                        quoted_price=(cost * multiplier).quantize(Decimal("0.01")),
                        minimum_order_quantity=Decimal("1"),
                    )
                )
        session.add_all(supplier_quotes)

        start = _first_month(today, 19)
        days = (today - start).days + 1
        events: list[tuple[date, int, Decimal, UUID, str]] = []
        sold_by_month: dict[tuple[int, int, int], Decimal] = defaultdict(lambda: Decimal("0"))
        credit_balances: dict[UUID, Decimal] = defaultdict(lambda: Decimal("0"))
        for offset in range(days):
            day = start + timedelta(days=offset)
            seasonal_count = 5 if day.month in {10, 11} else 3
            for index in rng.sample(range(len(rows)), seasonal_count):
                category, name, _, unit, _, _ = rows[index]
                if name in LOW_STOCK and day >= today - timedelta(days=5):
                    continue  # Synthetic stockout period; zero sales are not zero demand.
                quantity = Decimal(rng.randint(1, 4))
                if unit in {"kg", "litre"}:
                    quantity /= Decimal("2")
                customer = customers[rng.randrange(len(customers))]
                method = rng.choices(["cash", "upi", "credit"], weights=[5, 4, 1])[0]
                events.append((day, index, quantity, customer.id, method))
                sold_by_month[(index, day.year, day.month)] += quantity

        batches: list[InventoryBatch] = []
        batch_by_month: dict[tuple[int, int, int], InventoryBatch] = {}
        for (index, year, month), quantity in sold_by_month.items():
            category, _, sku, _, cost, _ = rows[index]
            first_day = date(year, month, 1)
            batch = InventoryBatch(
                id=uuid4(), shop_id=shop_id, product_id=by_sku[sku].id,
                original_quantity=quantity, remaining_quantity=Decimal("0"),
                unit_cost=cost, received_at=_utc(first_day, 8),
                expiry_date=_month_end(first_day) if category in PERISHABLE else None,
            )
            batches.append(batch)
            batch_by_month[(index, year, month)] = batch

        for index, (category, name, sku, _, cost, _) in enumerate(rows):
            current = Decimal("0") if name in LOW_STOCK else Decimal(rng.randint(5, 20))
            if current == 0:
                continue
            batches.append(
                InventoryBatch(
                    id=uuid4(), shop_id=shop_id, product_id=by_sku[sku].id,
                    original_quantity=current, remaining_quantity=current, unit_cost=cost,
                    received_at=_utc(today, 8),
                    expiry_date=today + timedelta(days=3 + index % 6)
                    if category in PERISHABLE else None,
                )
            )
        session.add_all(batches)
        await session.flush()
        session.add_all(
            StockMovement(
                shop_id=shop_id, product_id=batch.product_id, batch_id=batch.id,
                quantity_change=batch.original_quantity, reason="demo_receipt",
                created_at=batch.received_at,
            )
            for batch in batches
        )

        sales: list[Sale] = []
        details = []
        for day, index, quantity, customer_id, method in events:
            category, _, sku, _, cost, price = rows[index]
            amount = (price * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            sale = Sale(
                id=uuid4(), shop_id=shop_id,
                customer_id=customer_id if method == "credit" else None,
                occurred_at=_utc(day, 10 + rng.randrange(10)), total_amount=amount,
                status="completed",
            )
            sales.append(sale)
            details.append((sale, index, quantity, customer_id, method, amount, cost, price))
        session.add_all(sales)
        await session.flush()

        sale_items = []
        payments = []
        credit_entries = []
        sale_movements = []
        for sale, index, quantity, customer_id, method, amount, cost, price in details:
            _, _, sku, _, _, _ = rows[index]
            product = by_sku[sku]
            batch = batch_by_month[(index, sale.occurred_at.astimezone(ZoneInfo("Asia/Kolkata")).year, sale.occurred_at.astimezone(ZoneInfo("Asia/Kolkata")).month)]
            sale_items.append(
                SaleItem(
                    shop_id=shop_id, sale_id=sale.id, product_id=product.id, batch_id=batch.id,
                    quantity=quantity, unit_price=price, unit_cost=cost,
                )
            )
            payments.append(Payment(shop_id=shop_id, sale_id=sale.id, method=method, amount=amount))
            sale_movements.append(
                StockMovement(
                    shop_id=shop_id, product_id=product.id, batch_id=batch.id,
                    quantity_change=-quantity, reason="demo_sale", created_at=sale.occurred_at,
                )
            )
            if method == "credit":
                credit_balances[customer_id] += amount
                credit_entries.append(
                    CreditTransaction(
                        shop_id=shop_id, customer_id=customer_id, sale_id=sale.id,
                        kind="credit_sale", amount_change=amount, occurred_at=sale.occurred_at,
                    )
                )

        for customer_id, balance in credit_balances.items():
            if balance > 0 and rng.random() < 0.7:
                repaid = (balance * Decimal("0.6")).quantize(Decimal("0.01"))
                credit_entries.append(
                    CreditTransaction(
                        shop_id=shop_id, customer_id=customer_id, sale_id=None,
                        kind="repayment", amount_change=-repaid, occurred_at=_utc(today),
                    )
                )
        session.add_all([*sale_items, *payments, *credit_entries, *sale_movements])

        month = start
        while month <= today:
            for category, amount in (("rent", 8000), ("electricity", 1800), ("transport", 600)):
                session.add(
                    Expense(
                        shop_id=shop_id, category=category,
                        amount=Decimal(amount + rng.randrange(-150, 151)),
                        occurred_at=_utc(month, 9),
                    )
                )
            month = _first_month(month, -1)

    return shop_id
