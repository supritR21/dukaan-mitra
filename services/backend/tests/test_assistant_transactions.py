"""Exercise the checkpointed assistant against an isolated PostgreSQL database.

Run with DATABASE_URL pointing at a disposable local Postgres instance. This
module creates and drops its own database; it never changes the configured DB.
"""

import asyncio
import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from fastapi import HTTPException
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.modules.assistant.graph import build_graph
from app.modules.assistant.models import AssistantAudit, AssistantConversation, AssistantRequest
from app.modules.assistant.providers import MockProvider
from app.modules.assistant.router import run_message, resume_request
from app.modules.assistant.schemas import AssistantMessageInput, ExtractedIntent, IntentBatch, PendingReply, ResumeInput, StepEdit
from app.modules.assistant.tools import apply_edit, execute_step
from app.modules.catalog.models import InventoryBatch, Product, StockMovement
from app.modules.finance.models import CreditTransaction, Expense
from app.modules.finance.analytics_router import calculate_summary
from app.modules.parties.models import Customer, Supplier, SupplierProduct
from app.modules.parties.router import update_customer
from app.modules.operations.schemas import CustomerInput
from app.modules.purchases.models import Purchase, SupplierPayment
from app.modules.sales.models import Payment, Sale, SaleItem
from app.modules.shops.models import Shop, ShopMembership, ShopSettings


class FixedProvider:
    def __init__(self, intents):
        self.intents = intents

    async def extract(self, text, history, product_names):
        return IntentBatch(language="en", intents=self.intents)


async def run_test():
    configured = make_url(os.environ["DATABASE_URL"])
    if configured.host not in {"postgres", "localhost", "127.0.0.1"}:
        raise unittest.SkipTest("Integration test requires local PostgreSQL")
    database = f"dukaan_assistant_test_{uuid4().hex[:12]}"
    admin = create_async_engine(configured, isolation_level="AUTOCOMMIT")
    engine = None
    try:
        async with admin.connect() as connection:
            await connection.execute(text(f'CREATE DATABASE "{database}"'))
        engine = create_async_engine(configured.set(database=database))
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        shop_id, rice_id, biscuit_id, customer_id, supplier_id = (
            uuid4(), uuid4(), uuid4(), uuid4(), uuid4())
        user_id = "assistant-integration-test"
        async with factory() as session:
            session.add(Shop(id=shop_id, name="Test Kirana", category="kirana",
                             owner_name="Test", location="Local"))
            await session.flush()
            session.add(ShopMembership(shop_id=shop_id, user_id=user_id, role="owner"))
            session.add(ShopSettings(shop_id=shop_id, preferred_language="en"))
            session.add(Product(id=rice_id, shop_id=shop_id, sku="RICE", name="Rice", unit="kg",
                                aliases=["chawal", "चावल"],
                                purchase_price=Decimal("40"), selling_price=Decimal("60"),
                                minimum_stock=Decimal("1")))
            session.add(Product(id=biscuit_id, shop_id=shop_id, sku="BISCUIT", name="Biscuits",
                                unit="packet", purchase_price=Decimal("5"),
                                selling_price=Decimal("10"), minimum_stock=Decimal("1")))
            for name in ("Brown Sugar", "White Sugar"):
                session.add(Product(shop_id=shop_id, sku=name.replace(" ", "_").upper(),
                                    name=name, unit="kg", purchase_price=Decimal("20"),
                                    selling_price=Decimal("30"), minimum_stock=Decimal("0")))
            session.add(Customer(id=customer_id, shop_id=shop_id, name="Ramesh"))
            session.add(Supplier(id=supplier_id, shop_id=shop_id, name="Bharat Wholesale"))
            await session.flush()
            session.add(SupplierProduct(shop_id=shop_id, supplier_id=supplier_id,
                                        product_id=rice_id, quoted_price=Decimal("35"),
                                        minimum_order_quantity=Decimal("1"),
                                        pack_size=Decimal("1"), lead_time_days=1))
            session.add(InventoryBatch(shop_id=shop_id, product_id=rice_id,
                                       original_quantity=Decimal("10"), remaining_quantity=Decimal("10"),
                                       unit_cost=Decimal("40")))
            session.add(InventoryBatch(shop_id=shop_id, product_id=biscuit_id,
                                       original_quantity=Decimal("20"), remaining_quantity=Decimal("20"),
                                       unit_cost=Decimal("5")))
            await session.commit()

        async def start(graph, message):
            conversation_id, request_id = uuid4(), uuid4()
            async with factory() as session:
                session.add(AssistantConversation(id=conversation_id, shop_id=shop_id,
                                                  user_id=user_id, title="Test"))
                await session.flush()
                session.add(AssistantRequest(id=request_id, conversation_id=conversation_id,
                                             shop_id=shop_id, user_id=user_id,
                                             status="processing", plan=[], result={}))
                await session.commit()
            config = {"configurable": {"thread_id": str(conversation_id)}}
            result = await graph.ainvoke({"user_id": user_id, "shop_id": str(shop_id),
                                          "conversation_id": str(conversation_id),
                                          "request_id": str(request_id), "latest_text": message,
                                          "messages": [{"role": "user", "content": message}]}, config)
            return result, config, conversation_id, request_id

        async def approve(graph, message, edits=None):
            preview, config, conversation_id, request_id = await start(graph, message)
            assert preview.get("__interrupt__"), preview.get("response_payload", {}).get("text", preview)
            result = await graph.ainvoke(Command(resume={"decision": "approve", "edits": edits or []}), config)
            return result["response_payload"], preview, conversation_id, request_id

        async def counts():
            async with factory() as session:
                return (await session.scalar(select(func.count(Sale.id)).where(Sale.shop_id == shop_id)),
                        await session.scalar(select(func.count(AssistantAudit.id)).where(AssistantAudit.shop_id == shop_id)))

        graph = build_graph(factory, MockProvider(), MemorySaver())
        cash, first_preview, conversation_id, request_id = await approve(
            graph, "I sold 2 kg of rice for ₹120 in cash")
        assert cash["status"] == "completed" and cash["affected_resources"]
        assert cash["transaction_id"] and cash["affected_entities"][0]["kind"] == "sale"
        async with factory() as session:
            sale = await session.scalar(select(Sale).where(Sale.shop_id == shop_id))
            assert sale.total_amount == Decimal("120")
            assert await session.scalar(select(func.count(SaleItem.id))) == 1
            assert await session.scalar(select(func.count(StockMovement.id)).where(
                StockMovement.reason == "sale")) == 1
            assert await session.scalar(select(Payment.method).where(Payment.sale_id == sale.id)) == "cash"
            assert await session.scalar(select(InventoryBatch.remaining_quantity).where(
                InventoryBatch.product_id == rice_id)) == Decimal("8")
            member = await session.scalar(select(ShopMembership).where(ShopMembership.shop_id == shop_id))
            again = await execute_step(session, shop_id, member, request_id, conversation_id,
                                       0, first_preview["execution_plan"][0])
            assert again["id"] == str(sale.id)
        assert (await counts())[0] == 1

        upi, _, _, _ = await approve(graph, "I sold 1 kg rice for ₹60 by UPI")
        assert upi["status"] == "completed"
        credit, _, _, _ = await approve(graph, "Ramesh bought 1 kg rice for ₹60 on credit")
        assert credit["status"] == "completed"
        repayment, _, _, _ = await approve(graph, "Ramesh paid ₹20 of his outstanding udhaar in cash")
        assert repayment["status"] == "completed"
        receipt, _, _, _ = await approve(graph, "Add 20 packets of biscuits to my shop")
        assert receipt["status"] == "completed"
        expense, _, _, _ = await approve(graph, "I spent ₹50 on electricity")
        assert expense["status"] == "completed"
        purchase, _, _, _ = await approve(graph, "Order 2 kg rice from Bharat Wholesale")
        assert purchase["status"] == "completed"
        supplier_payment, _, _, _ = await approve(
            graph, "I paid ₹20 to my Bharat Wholesale supplier in cash")
        assert supplier_payment["status"] == "completed"
        adjustment, _, _, _ = await approve(graph, "Remove 0.5 kg rice due to damage")
        assert adjustment["status"] == "completed"
        multi_sale, _, _, _ = await approve(
            graph, "I sold 1 kg rice and 2 packets biscuits for ₹80 in cash")
        assert multi_sale["status"] == "completed"
        async with factory() as session:
            assert await session.scalar(select(func.sum(CreditTransaction.amount_change)).where(
                CreditTransaction.customer_id == customer_id)) == Decimal("40")
            assert await session.scalar(select(func.sum(Sale.total_amount)).where(
                Sale.shop_id == shop_id)) == Decimal("320")
            assert await session.scalar(select(func.count(Expense.id))) == 1
            assert await session.scalar(select(func.count(Purchase.id))) == 1
            assert await session.scalar(select(func.sum(SupplierPayment.amount))) == Decimal("20")
            assert await session.scalar(select(Purchase.status)) == "ordered"
            assert await session.scalar(select(func.count(StockMovement.id)).where(
                StockMovement.reason == "damage")) == 1
            assert await session.scalar(select(func.count(SaleItem.id)).where(
                SaleItem.sale_id == UUID(multi_sale["transaction_id"]))) == 2
            analytics = await calculate_summary(session, shop_id, None, None, None)
            assert Decimal(analytics["revenue"]) == Decimal("320")
            assert Decimal(analytics["cost_of_goods_sold"]) == Decimal("210")
            assert Decimal(analytics["gross_profit"]) == Decimal("110")
            assert Decimal(analytics["customer_repayments"]) == Decimal("20")
            assert await session.scalar(select(func.count(InventoryBatch.id)).where(
                InventoryBatch.product_id == biscuit_id)) == 2

        before = await counts()
        insufficient, _, _, _ = await start(graph, "I sold 10 kg rice for ₹600 in cash")
        assert insufficient["response_payload"]["status"] == "failed"
        unknown, _, _, _ = await start(graph, "I sold 1 kg quinoa for ₹80 in cash")
        assert unknown["response_payload"]["status"] == "needs_input", unknown["response_payload"]["text"]
        ambiguous, _, _, _ = await start(graph, "I sold 1 kg sugar for ₹30 in cash")
        assert ambiguous["response_payload"]["status"] == "needs_input"
        assert "ambiguous" in ambiguous["response_payload"]["text"]
        rejected, config, _, _ = await start(graph, "I sold 1 kg rice for ₹60 in cash")
        assert rejected.get("__interrupt__")
        rejected_result = await graph.ainvoke(Command(resume={"decision": "reject", "edits": []}), config)
        assert rejected_result["response_payload"]["status"] == "rejected"
        assert await counts() == before

        edited, _, _, _ = await approve(graph, "I sold 1 kg rice for ₹60 in cash",
                                         [{"index": 0, "quantity": "2"}])
        assert edited["status"] == "completed"
        assert (await counts())[0] == before[0] + 1

        class MultiProvider(FixedProvider):
            pass

        multi = build_graph(factory, MultiProvider([
            ExtractedIntent(kind="sale", items=[{"name": "Biscuits", "quantity": "1", "unit": "packet"}],
                            amount=Decimal("10"), payment_method="cash"),
            ExtractedIntent(kind="expense", amount=Decimal("10"), category="rent"),
        ]), MemorySaver())
        before = await counts()
        async with factory() as session:
            stock_before = await session.scalar(select(InventoryBatch.remaining_quantity).where(
                InventoryBatch.product_id == biscuit_id).order_by(InventoryBatch.received_at).limit(1))
        with patch("app.modules.assistant.tools.create_expense",
                   new=AsyncMock(side_effect=HTTPException(status_code=409, detail="Injected failure"))):
            failed, _, _, _ = await approve(multi, "Record a sale and expense")
        assert failed["status"] == "failed" and not failed["affected_entities"]
        assert await counts() == before
        async with factory() as session:
            assert await session.scalar(select(InventoryBatch.remaining_quantity).where(
                InventoryBatch.product_id == biscuit_id).order_by(InventoryBatch.received_at).limit(1)) == stock_before
        combined, _, _, _ = await approve(multi, "Record a sale and expense")
        assert combined["status"] == "completed" and len(combined["affected_entities"]) == 2
        assert (await counts())[0] == before[0] + 1

        # Concurrent confirmations contend for the same locked inventory row.
        concurrent = build_graph(factory, FixedProvider([
            ExtractedIntent(kind="sale", items=[{"name": "Rice", "quantity": "2", "unit": "kg"}],
                            amount=Decimal("120"), payment_method="cash"),
        ]), MemorySaver())
        first = await start(concurrent, "sale A")
        second = await start(concurrent, "sale B")
        assert first[0].get("__interrupt__") and second[0].get("__interrupt__")
        results = await asyncio.gather(*[
            concurrent.ainvoke(Command(resume={"decision": "approve", "edits": []}), item[1])
            for item in (first, second)
        ])
        statuses = sorted(result["response_payload"]["status"] for result in results)
        assert statuses == ["completed", "failed"], statuses
        async with factory() as session:
            assert await session.scalar(select(InventoryBatch.remaining_quantity).where(
                InventoryBatch.product_id == rice_id)) >= 0

        # The HTTP service must persist the edited preview and let a spoken
        # confirmation resume the same checkpoint and committed request.
        fake_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            assistant_graph=graph, redis=SimpleNamespace(incr=AsyncMock()))))
        conversation_id = uuid4()
        async with factory() as session:
            session.add(AssistantConversation(id=conversation_id, shop_id=shop_id,
                                              user_id=user_id, title="Test"))
            await session.commit()
        async def message(value):
            async with factory() as session:
                return await run_message(fake_request, session, shop_id, user_id, conversation_id,
                                         AssistantMessageInput(request_id=uuid4(), text=value))
        pending = await message("I sold 1 packet biscuits for ₹10 in cash")
        assert pending["status"] == "pending_confirmation"
        edited_preview = await message("Change the quantity to 2 packets")
        assert edited_preview["status"] == "pending_confirmation"
        assert edited_preview["steps"][0]["items"][0]["quantity"] == "2"
        confirmed = await message("Yes, confirm it")
        assert confirmed["status"] == "completed" and confirmed["affected_entities"]
        async with factory() as session:
            assert await session.scalar(select(SaleItem.quantity).where(
                SaleItem.sale_id == UUID(confirmed["affected_entities"][0]["id"]))) == Decimal("2")
            row = await session.get(AssistantRequest, UUID(pending["request_id"]))
            assert row.status == "completed" and row.result == confirmed
            member = await session.scalar(select(ShopMembership).where(ShopMembership.shop_id == shop_id))
            replay = await resume_request(fake_request, shop_id, conversation_id,
                                          UUID(pending["request_id"]), ResumeInput(decision="approve"),
                                          user_id, member, session)
            assert replay == confirmed
            assert await session.scalar(select(AssistantConversation.pending_request_id).where(
                AssistantConversation.id == conversation_id)) is None

        button_pending = await message("I sold 1 packet biscuits for ₹10 in cash")
        await message("Change the quantity to 3 packets")
        async with factory() as session:
            member = await session.scalar(select(ShopMembership).where(ShopMembership.shop_id == shop_id))
            button_confirmed = await resume_request(
                fake_request, shop_id, conversation_id, UUID(button_pending["request_id"]),
                ResumeInput(decision="approve"), user_id, member, session)
            assert button_confirmed["status"] == "completed"
            assert await session.scalar(select(SaleItem.quantity).where(
                SaleItem.sale_id == UUID(button_confirmed["affected_entities"][0]["id"]))) == Decimal("3")

        missing_payment = await message("I sold 1 packet biscuits for ₹10")
        assert missing_payment["status"] == "needs_input" and "cash" in missing_payment["text"]
        clarified = await message("cash")
        assert clarified["status"] == "pending_confirmation"
        cancelled = await message("Cancel this transaction")
        assert cancelled["status"] == "rejected"
        no_products = await MockProvider().extract(
            "Ramesh purchased groceries worth ₹500 on credit", [], ["Rice", "Biscuits"])
        assert no_products.intents[0].kind == "clarify"
        reversed_sale, _, _, _ = await approve(
            graph, f"Reverse sale {multi_sale['transaction_id']}")
        assert reversed_sale["status"] == "completed"
        reversed_expense, _, _, _ = await approve(
            graph, f"Reverse expense {expense['transaction_id']}")
        assert reversed_expense["status"] == "completed"
        async with factory() as session:
            assert await session.scalar(select(Sale.status).where(
                Sale.id == UUID(multi_sale["transaction_id"]))) == "reversed"
            assert await session.scalar(select(func.count(StockMovement.id)).where(
                StockMovement.reason == "sale_reversal")) >= 1
            assert await session.scalar(select(Expense.reversed_at).where(
                Expense.id == UUID(expense["transaction_id"]))) is not None

        revised = apply_edit(ExtractedIntent(kind="sale", items=[
            {"name": "Rice", "quantity": "5", "unit": "kg"}], amount=Decimal("300"),
            payment_method="cash"), StepEdit(index=0, quantity=Decimal("3")))
        assert revised.amount == Decimal("180")
        alias_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="sale", items=[{"name": "चावल", "quantity": "500", "unit": "grams"}],
            payment_method="cash")]), MemorySaver())
        alias_sale, _, _, _ = await approve(alias_graph, "sold half a kilo of chawal")
        assert alias_sale["status"] == "completed"
        async with factory() as session:
            assert await session.scalar(select(SaleItem.quantity).where(
                SaleItem.sale_id == UUID(alias_sale["transaction_id"]))) == Decimal("0.500")

        received_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="purchase_create", supplier_name="Bharat Wholesale", receive_inventory=True,
            items=[{"name": "Rice", "quantity": "2", "unit": "kg"}])]), MemorySaver())
        received, _, _, _ = await approve(received_graph, "received 2 kg rice from Bharat Wholesale")
        assert received["status"] == "completed" and "inventory" in received["affected_resources"]
        async with factory() as session:
            assert await session.scalar(select(Purchase.status).where(
                Purchase.id == UUID(received["transaction_id"]))) == "received"
            assert await session.scalar(select(func.count(StockMovement.id)).where(
                StockMovement.source_id == UUID(received["transaction_id"]),
                StockMovement.reason == "purchase_receipt")) == 1

        class SemanticReply(MockProvider):
            async def interpret_pending(self, _text, _steps):
                return PendingReply(action="edit", edits=[StepEdit(
                    index=0, add_items=[{"name": "Biscuits", "quantity": "2", "unit": "packets"}])])

        pending_add = await message("I sold 1 kg rice for ₹60 in cash")
        fake_request.app.state.assistant_provider = SemanticReply()
        added = await message("Add 2 packets of biscuits as well")
        assert added["status"] == "pending_confirmation"
        assert len(added["steps"][0]["items"]) == 2 and added["steps"][0]["total"] == "80.00"
        fake_request.app.state.assistant_provider = MockProvider()
        stock_while_pending = await message("Show me how much stock is left now")
        assert stock_while_pending["status"] == "pending_confirmation"
        assert "Rice" in stock_while_pending["text"]
        async with factory() as session:
            member = await session.scalar(select(ShopMembership).where(ShopMembership.shop_id == shop_id))
            completed = await resume_request(fake_request, shop_id, conversation_id,
                                             UUID(pending_add["request_id"]), ResumeInput(decision="approve"),
                                             user_id, member, session)
            assert completed["status"] == "completed"
            assert await session.scalar(select(Sale.total_amount).where(
                Sale.id == UUID(completed["transaction_id"]))) == Decimal("80")

        async with factory() as session:
            settings = await session.get(ShopSettings, shop_id)
            settings.confirmation_mode = "quick"
            settings.quick_action_limit = Decimal("100")
            await session.commit()
        quick_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="expense", explicit_action=True, amount=Decimal("20"), category="electricity")]), MemorySaver())
        quick_result, _, _, _ = await start(quick_graph, "Record a ₹20 electricity expense")
        assert "__interrupt__" not in quick_result
        assert quick_result["response_payload"]["status"] == "completed"
        review_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="expense", explicit_action=True, amount=Decimal("200"), category="electricity")]), MemorySaver())
        review_result, _, _, _ = await start(review_graph, "Record a ₹200 electricity expense")
        assert review_result.get("__interrupt__")

        async with factory() as session:
            profit_before = Decimal((await calculate_summary(session, shop_id, None, None, None))["net_operating_profit"])
        mixed_graph = build_graph(factory, FixedProvider([
            ExtractedIntent(kind="expense", amount=Decimal("30"), category="electricity"),
            ExtractedIntent(kind="profit", period="month"),
        ]), MemorySaver())
        mixed, _, _, _ = await approve(mixed_graph, "Record ₹30 expense and show profit")
        assert mixed["status"] == "completed"
        profit_card = next(card for card in mixed["cards"] if card["kind"] == "profit")
        assert Decimal(profit_card["data"]["net_operating_profit"]) == profit_before - Decimal("30")

        # Search candidates are verified against PostgreSQL records, not treated as IDs.
        async with factory() as session:
            milk = Product(shop_id=shop_id, sku="MILK", name="Milk", unit="litre",
                           purchase_price=Decimal("40"), selling_price=Decimal("60"),
                           minimum_stock=Decimal("0"))
            session.add(milk)
            await session.flush()
            milk_id = milk.id
            session.add(InventoryBatch(shop_id=shop_id, product_id=milk_id,
                                       original_quantity=Decimal("5"), remaining_quantity=Decimal("5"),
                                       unit_cost=Decimal("40")))
            await session.commit()
        hindi_milk = build_graph(factory, FixedProvider([ExtractedIntent(kind="sale",
            items=[{"name": "दूध", "search_variants": ["Milk"], "quantity": "1", "unit": "litre"}],
            payment_method="cash")]), MemorySaver())
        milk_sale, _, _, _ = await approve(hindi_milk, "एक लीटर दूध नकद बेचा")
        assert milk_sale["status"] == "completed"
        async with factory() as session:
            assert await session.scalar(select(SaleItem.product_id).where(
                SaleItem.sale_id == UUID(milk_sale["transaction_id"]))) == milk_id
            assert await session.scalar(select(InventoryBatch.remaining_quantity).where(
                InventoryBatch.product_id == milk_id)) == Decimal("4")
        unverified_quick = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="sale", explicit_action=True,
            items=[{"name": "दूध", "search_variants": ["Milk"], "quantity": "1", "unit": "litre"}],
            payment_method="cash")]), MemorySaver())
        needs_review, _, _, _ = await start(unverified_quick, "दूध का एक लीटर नकद बेचा")
        assert needs_review.get("__interrupt__")

        new_product = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="product_create", product_name="Basmati Rice", product_unit="kg",
            purchase_price=Decimal("60"), selling_price=Decimal("80"),
            items=[{"name": "Basmati Rice", "quantity": "50", "unit": "kg"}])]), MemorySaver())
        created_product, _, _, _ = await approve(new_product, "Add 50 kg Basmati Rice at 60 cost and 80 sale")
        assert created_product["status"] == "completed"
        assert {"products", "inventory"}.issubset(created_product["affected_resources"])
        product_id = UUID(created_product["affected_entities"][0]["id"])
        async with factory() as session:
            product = await session.get(Product, product_id)
            assert product.name == "Basmati Rice" and product.purchase_price == Decimal("60")
            assert await session.scalar(select(func.sum(InventoryBatch.remaining_quantity)).where(
                InventoryBatch.product_id == product_id)) == Decimal("50")
            assert await session.scalar(select(func.count(StockMovement.id)).where(
                StockMovement.product_id == product_id, StockMovement.reason == "stock_receipt")) == 1
        duplicate_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="product_create", product_name="Basmati Rice", product_unit="kg",
            purchase_price=Decimal("60"), selling_price=Decimal("80"))]), MemorySaver())
        duplicate, _, _, _ = await start(duplicate_graph, "Create Basmati Rice again")
        assert duplicate["response_payload"]["status"] == "needs_input"
        async with factory() as session:
            assert await session.scalar(select(func.count(Product.id)).where(
                Product.shop_id == shop_id, Product.name == "Basmati Rice")) == 1

        new_customer_sale = build_graph(factory, FixedProvider([
            ExtractedIntent(kind="customer_create", customer_name="Ramesh Kumar"),
            ExtractedIntent(kind="sale", customer_name="रमेश कुमार",
                            customer_variants=["Ramesh Kumar"], payment_method="credit",
                            items=[{"name": "बासमती चावल", "search_variants": ["Basmati Rice"],
                                    "quantity": "1", "unit": "kg"}]),
        ]), MemorySaver())
        credit_sale, preview, _, _ = await approve(new_customer_sale,
            "Create Ramesh Kumar and give him 1 kg basmati rice on credit")
        assert preview["execution_plan"][1]["deferred_customer"]
        assert credit_sale["status"] == "completed"
        assert {"customers", "credit", "sales"}.issubset(credit_sale["affected_resources"])
        async with factory() as session:
            customer = await session.scalar(select(Customer).where(Customer.shop_id == shop_id,
                                                                   Customer.name == "Ramesh Kumar"))
            assert customer is not None
            sale = await session.scalar(select(Sale).where(Sale.id == UUID(
                next(item["id"] for item in credit_sale["affected_entities"] if item["kind"] == "sale"))))
            assert sale.customer_id == customer.id
            assert await session.scalar(select(func.sum(CreditTransaction.amount_change)).where(
                CreditTransaction.customer_id == customer.id)) == Decimal("80")
            assert await session.scalar(select(func.sum(InventoryBatch.remaining_quantity)).where(
                InventoryBatch.product_id == product_id)) == Decimal("49")

        add_aliases = build_graph(factory, FixedProvider([
            ExtractedIntent(kind="product_alias", product_name="Basmati Rice", alias_name="बासमती चावल"),
            ExtractedIntent(kind="customer_alias", customer_name="Ramesh Kumar", alias_name="रमेश कुमार"),
        ]), MemorySaver())
        alias_result, _, _, _ = await approve(add_aliases, "Save these verified Hindi aliases")
        assert alias_result["status"] == "completed"
        async with factory() as session:
            member = await session.scalar(select(ShopMembership).where(ShopMembership.shop_id == shop_id))
            customer = await session.scalar(select(Customer).where(Customer.shop_id == shop_id,
                                                                   Customer.name == "Ramesh Kumar"))
            changed = await update_customer(shop_id, customer.id,
                                            CustomerInput(name="Ramesh Kumar", phone="1234567890"),
                                            member, session)
            assert changed["aliases"] == ["रमेश कुमार"]
        direct_hindi = build_graph(factory, FixedProvider([ExtractedIntent(kind="sale",
            customer_name="रमेश कुमार", payment_method="credit",
            items=[{"name": "बासमती चावल", "quantity": "1", "unit": "kg"}])]), MemorySaver())
        second_credit, _, _, _ = await approve(direct_hindi, "रमेश कुमार ने बासमती चावल उधार लिया")
        assert second_credit["status"] == "completed"
        async with factory() as session:
            assert await session.scalar(select(func.count(Customer.id)).where(
                Customer.shop_id == shop_id, Customer.name == "Ramesh Kumar")) == 1
            assert await session.scalar(select(func.sum(InventoryBatch.remaining_quantity)).where(
                InventoryBatch.product_id == product_id)) == Decimal("48")

        no_stock_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="product_create", product_name="Good Day", product_unit="packet",
            purchase_price=Decimal("8"), selling_price=Decimal("12"))]), MemorySaver())
        no_stock, _, _, _ = await approve(no_stock_graph, "Create new product Good Day")
        assert no_stock["status"] == "completed"
        good_day_id = UUID(no_stock["affected_entities"][0]["id"])
        async with factory() as session:
            assert await session.get(Product, good_day_id) is not None
            assert await session.scalar(select(func.count(InventoryBatch.id)).where(
                InventoryBatch.product_id == good_day_id)) == 0

        purchased_new = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="product_create", product_name="New Tea", product_unit="packet",
            purchase_price=Decimal("25"), selling_price=Decimal("35"),
            supplier_name="Bharat Wholesale", receive_inventory=True,
            items=[{"name": "New Tea", "quantity": "30", "unit": "packet"}])]), MemorySaver())
        tea, _, _, _ = await approve(purchased_new, "Received 30 packets of a new tea")
        assert tea["status"] == "completed"
        tea_id = UUID(tea["affected_entities"][0]["id"])
        async with factory() as session:
            assert await session.scalar(select(func.sum(InventoryBatch.remaining_quantity)).where(
                InventoryBatch.product_id == tea_id)) == Decimal("30")
            purchase = await session.scalar(select(Purchase).where(Purchase.shop_id == shop_id,
                                                                  Purchase.total_amount == Decimal("750")))
            assert purchase is not None and purchase.status == "received"
            assert await session.scalar(select(func.count(StockMovement.id)).where(
                StockMovement.product_id == tea_id, StockMovement.reason == "purchase_receipt")) == 1

        class FollowupProvider:
            def __init__(self):
                self.calls = 0

            async def extract(self, _text, history, _products):
                self.calls += 1
                if self.calls == 1:
                    return IntentBatch(language="hi", intents=[ExtractedIntent(
                        kind="product_create", product_name="मसाला चाय")])
                assert any(entry["content"] == "मेरी दुकान में मसाला चाय जोड़ो" for entry in history)
                return IntentBatch(language="hi", intents=[ExtractedIntent(
                    kind="product_create", product_name="मसाला चाय", product_unit="packet",
                    purchase_price=Decimal("20"), selling_price=Decimal("30"),
                    items=[{"name": "मसाला चाय", "quantity": "10", "unit": "packet"}])])

        followup_provider = FollowupProvider()
        followup_graph = build_graph(factory, followup_provider, MemorySaver())
        followup_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            assistant_graph=followup_graph, redis=SimpleNamespace(incr=AsyncMock()))))
        followup_conversation = uuid4()
        async with factory() as session:
            session.add(AssistantConversation(id=followup_conversation, shop_id=shop_id,
                                              user_id=user_id, title="Test"))
            await session.commit()
        async with factory() as session:
            first_turn = await run_message(followup_request, session, shop_id, user_id,
                                           followup_conversation, AssistantMessageInput(
                                               request_id=uuid4(), text="मेरी दुकान में मसाला चाय जोड़ो"))
        assert first_turn["status"] == "needs_input" and followup_provider.calls == 1
        async with factory() as session:
            second_turn = await run_message(followup_request, session, shop_id, user_id,
                                            followup_conversation, AssistantMessageInput(
                                                request_id=uuid4(), text="10 पैकेट, 20 में खरीदा और 30 में बेचना है"))
        assert second_turn["status"] == "pending_confirmation"
        async with factory() as session:
            member = await session.scalar(select(ShopMembership).where(ShopMembership.shop_id == shop_id))
            finished = await resume_request(followup_request, shop_id, followup_conversation,
                                            UUID(second_turn["request_id"]), ResumeInput(decision="approve"),
                                            user_id, member, session)
        assert finished["status"] == "completed"
        async with factory() as session:
            masala = await session.scalar(select(Product).where(Product.shop_id == shop_id,
                                                                Product.name == "मसाला चाय"))
            assert masala is not None
            assert await session.scalar(select(func.sum(InventoryBatch.remaining_quantity)).where(
                InventoryBatch.product_id == masala.id)) == Decimal("10")

        existing_stock_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="product_create", product_name="बासमती चावल",
            product_variants=["Basmati Rice"], product_unit="kg",
            purchase_price=Decimal("60"), selling_price=Decimal("80"),
            items=[{"name": "बासमती चावल", "quantity": "2", "unit": "kg"}])]), MemorySaver())
        restocked, _, _, _ = await approve(existing_stock_graph, "Add 2 kg of basmati rice")
        assert restocked["status"] == "completed"
        assert restocked["affected_entities"][0]["kind"] == "stock_receipt"
        async with factory() as session:
            assert await session.scalar(select(func.count(Product.id)).where(
                Product.shop_id == shop_id, Product.name == "Basmati Rice")) == 1
            assert await session.scalar(select(func.sum(InventoryBatch.remaining_quantity)).where(
                InventoryBatch.product_id == product_id)) == Decimal("50")

        customer_only_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="customer_create", customer_name="Suresh Yadav")]), MemorySaver())
        customer_only, _, _, _ = await approve(customer_only_graph, "सुरेश यादव नाम का नया ग्राहक जोड़ो")
        assert customer_only["status"] == "completed"
        suresh_id = UUID(customer_only["affected_entities"][0]["id"])
        async with factory() as session:
            assert (await session.get(Customer, suresh_id)).phone is None
            session.add(Customer(shop_id=shop_id, name="Suresh Sharma"))
            await session.commit()
        ambiguous_customer_graph = build_graph(factory, FixedProvider([ExtractedIntent(
            kind="credit_balance", customer_name="Suresh")]), MemorySaver())
        uncertain, _, _, _ = await start(ambiguous_customer_graph, "Suresh ka udhaar kitna hai?")
        assert uncertain["response_payload"]["status"] == "needs_input"
        assert "Suresh Yadav" in uncertain["response_payload"]["text"]
        assert "Suresh Sharma" in uncertain["response_payload"]["text"]

    finally:
        if engine is not None:
            await engine.dispose()
        async with admin.connect() as connection:
            await connection.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :database AND pid <> pg_backend_pid()"), {"database": database})
            await connection.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))
        await admin.dispose()


class AssistantPostgresTest(unittest.TestCase):
    def test_confirmed_operations_and_rollback(self):
        asyncio.run(run_test())
