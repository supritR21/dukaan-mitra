"""Checkpointed supervisor graph with domain nodes and a human approval interrupt."""

from decimal import Decimal
from typing import TypedDict
from uuid import UUID

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.assistant.providers import IntentProvider
from app.modules.assistant.schemas import ExtractedIntent, StepEdit
from app.modules.assistant.tools import DOMAIN, NeedsClarification, apply_edit, execute_step, prepare_intent
from app.modules.catalog.models import Product
from app.modules.entities.resolver import ResolutionError, normalize_name
from app.modules.shops.models import ShopSettings
from app.modules.shops.repository import get_membership


class AssistantState(TypedDict, total=False):
    messages: list[dict]
    latest_text: str
    user_id: str
    shop_id: str
    conversation_id: str
    request_id: str
    detected_language: str
    intents: list[dict]
    extracted_entities: list[dict]
    selected_agents: list[str]
    execution_plan: list[dict]
    tool_results: list[dict]
    pending_confirmation: dict | None
    validation_errors: list[str]
    clarification_needed: bool
    forecast_results: list[dict]
    optimization_results: list[dict]
    response_payload: dict
    execution_status: str
    cursor: int
    edits: list[dict]
    quick_action: bool


def summarize(state: AssistantState) -> dict:
    language = state.get("detected_language", "en")
    errors = state.get("validation_errors", [])
    results = state.get("tool_results", [])
    plan = state.get("execution_plan", [])
    status = state.get("execution_status", "completed")
    if status == "rejected":
        text = "मैंने कोई बदलाव दर्ज नहीं किया।" if language == "hi" else "I did not record any changes."
    elif errors:
        prefix = "" if state.get("clarification_needed") else ("कृपया जाँचें: " if language == "hi" else "Please check: ")
        text = prefix + "; ".join(errors)
    elif any(step["write"] for step in plan):
        labels = [result["label"] for result in results if result.get("write")]
        text = ("दर्ज किया: " if language == "hi" else "Recorded: ") + "; ".join(labels)
        sales = [result["data"] for result in results if result.get("write") and result["kind"] == "sale"]
        if len(sales) == 1:
            sale = sales[0]
            remaining = sale.get("remaining_stock", {})
            stock_text = ", ".join(f"{item['product_name']} {remaining.get(item['product_id'], '—')} {item['unit']}"
                                   for item in sale.get("items", []))
            if stock_text:
                text += (f" बचा स्टॉक: {stock_text}." if language == "hi" else f" Stock left: {stock_text}.")
            if sale.get("gross_profit") is not None:
                text += (f" सकल लाभ ₹{sale['gross_profit']}." if language == "hi"
                         else f" Gross profit ₹{sale['gross_profit']}.")
        for step in plan:
            if step["kind"] == "profit":
                value = step["data"]["net_operating_profit"]
                text += (f" कुल मुनाफ़ा ₹{value}." if language == "hi" else f" Net profit ₹{value}.")
            elif step["kind"] == "sales_summary":
                value = step["data"]["revenue"]
                text += (f" बिक्री ₹{value}." if language == "hi" else f" Sales ₹{value}.")
    elif plan:
        texts = []
        for step in plan:
            data = step.get("data", {})
            if step["kind"] == "sales_summary":
                texts.append((f"{data['start_date']} से {data['end_date']} तक बिक्री: ₹{data['revenue']} ({data['sales_count']} लेनदेन)।"
                              if language == "hi" else
                              f"Sales {data['start_date']}–{data['end_date']}: ₹{data['revenue']} ({data['sales_count']} sales)."))
            elif step["kind"] == "profit":
                texts.append((f"सकल लाभ: ₹{data['gross_profit']}; शुद्ध परिचालन लाभ: ₹{data['net_operating_profit']}।"
                              if language == "hi" else
                              f"Gross profit: ₹{data['gross_profit']}; net operating profit: ₹{data['net_operating_profit']}."))
            elif step["kind"] == "top_product":
                products = data.get("products", [])
                if products:
                    leader = products[0]
                    texts.append((f"{data['start_date']} से {data['end_date']} तक सबसे अधिक सकल लाभ {leader['name']} से ₹{leader['gross_profit']} हुआ।"
                                  if language == "hi" else
                                  f"From {data['start_date']} to {data['end_date']}, {leader['name']} had the highest recorded gross profit: ₹{leader['gross_profit']}."))
                else:
                    texts.append("No product sales were recorded in this period.")
            elif step["kind"] == "purchase_spending":
                texts.append((f"खरीद भुगतान: ₹{data['purchase_payments']}।" if language == "hi"
                              else f"Purchase payments: ₹{data['purchase_payments']}."))
            elif step["kind"] == "credit_balance" and "outstanding" in data:
                texts.append((f"{data['customer_name']} का उधार ₹{data['outstanding']} है।" if language == "hi"
                              else f"{data['customer_name']} owes ₹{data['outstanding']}."))
            elif step["kind"] == "inventory" and data.get("products"):
                texts.append("; ".join(f"{row['name']}: {row['quantity']} {row['unit']}" for row in data["products"][:5]))
            elif step["kind"] == "supplier_prices" and data.get("quotes"):
                texts.append("; ".join(f"{row['supplier']}: ₹{row['price']}" for row in data["quotes"][:5]))
            elif step["kind"] == "forecast":
                rows = data.get("forecasts", [])
                texts.append("; ".join(
                    f"{row['product_name']}: {row['expected_demand']} {row['unit']} in {row['horizon_days']} days ({row['data_sufficiency']})"
                    if row['expected_demand'] is not None else
                    f"{row['product_name']}: insufficient sales history" for row in rows[:5])
                    or ("No products found." if language == "en" else "कोई उत्पाद नहीं मिला।"))
            elif step["kind"] == "purchase_plan":
                names = ", ".join(f"{row['product_name']} {row['quantity']} {row['unit']}"
                                  for row in data.get("items", [])[:6]) or "no purchases"
                texts.append((f"₹{data['total_investment']} की खरीद योजना: {names}. अनुमानित अतिरिक्त लाभ ₹{data['expected_incremental_profit']}. योजना जाँचकर मंज़ूर करें।"
                              if language == "hi" else
                              f"Purchase plan ₹{data['total_investment']}: {names}. Estimated incremental profit ₹{data['expected_incremental_profit']}. Review and approve the saved plan."))
            elif step["kind"] == "clarify":
                texts.append(step["label"])
            else:
                texts.append(f"{step['label']}: {len(data.get('products', data.get('quotes', [])))} found.")
        text = " ".join(texts)
    else:
        text = "कृपया और जानकारी दें।" if language == "hi" else "Please provide more detail."
    final_status = ("needs_input" if state.get("clarification_needed") else "failed") if errors else status if status == "rejected" else "completed"
    resources_by_kind = {
        "sale": ["sales", "inventory", "analytics"],
        "sale_reverse": ["sales", "inventory", "analytics", "credit"],
        "stock_receipt": ["inventory", "analytics"],
        "stock_adjustment": ["inventory", "analytics"],
        "credit_charge": ["credit", "analytics"],
        "credit_repayment": ["credit", "analytics"],
        "expense": ["expenses", "analytics"],
        "expense_reverse": ["expenses", "analytics"],
        "supplier_payment": ["purchases", "analytics"],
        "purchase_create": ["purchases"],
        "product_create": ["products", "inventory", "analytics"],
        "product_alias": ["products"], "product_update": ["products", "inventory", "analytics"],
        "customer_create": ["customers", "credit"],
        "customer_alias": ["customers", "credit"], "customer_update": ["customers", "credit"],
    }
    writes = [result for result in results if result.get("write")] if final_status == "completed" else []
    resources = sorted({resource for result in writes
                        for resource in resources_by_kind.get(result["kind"], [])})
    if any(result["kind"] == "sale" and any(payment["method"] == "credit"
           for payment in result["data"].get("payments", [])) for result in writes):
        resources.append("credit")
    if any(result["kind"] == "purchase_create" and result["data"].get("status") == "received"
           for result in writes):
        resources.extend(["inventory", "analytics"])
    if any(result["kind"] == "product_create" and result["data"].get("purchase") for result in writes):
        resources.append("purchases")
    resources = sorted(set(resources))
    entities = [{"kind": result["kind"], "id": result["data"].get("id")}
                for result in writes if isinstance(result.get("data"), dict)]
    entities.extend({"kind": "purchase_create", "id": result["data"]["purchase"]["id"]}
                    for result in writes if result["kind"] == "product_create" and
                    result["data"].get("purchase"))
    transaction = next((entity["id"] for entity in entities if entity["kind"] in {
        "sale", "sale_reverse", "credit_charge", "credit_repayment", "expense", "expense_reverse",
        "supplier_payment", "purchase_create"}), None)
    return {"status": final_status,
            "text": text, "cards": [{"kind": step["kind"], "label": step["label"], "data": step.get("data", {})}
                                      for step in plan if not step["write"]] + [
                {"kind": result["kind"], "label": result["label"], "data": result["data"]}
                for result in writes],
            "results": results, "language": language,
            "request_id": state.get("request_id"),
            "transaction_id": transaction,
            "affected_resources": resources, "affected_entities": entities}


def build_graph(session_factory: async_sessionmaker[AsyncSession], provider: IntentProvider, checkpointer):
    async def validate(state: AssistantState) -> dict:
        if not state.get("latest_text", "").strip():
            raise ValueError("Message cannot be empty")
        async with session_factory() as session:
            member = await get_membership(session, UUID(state["shop_id"]), state["user_id"])
            if member is None:
                raise HTTPException(status_code=404, detail="Shop not found")
        return {"cursor": 0, "execution_plan": [], "tool_results": [], "validation_errors": [],
                "clarification_needed": False,
                "pending_confirmation": None, "selected_agents": [], "intents": [],
                "extracted_entities": [], "forecast_results": [], "optimization_results": [],
                "response_payload": {}, "execution_status": "processing", "edits": [], "quick_action": False}

    async def extract(state: AssistantState) -> dict:
        async with session_factory() as session:
            products = (await session.scalars(select(Product).where(
                Product.shop_id == UUID(state["shop_id"]), Product.active.is_(True)
            ).limit(500))).all()
            names = [f"{product.name} | aliases: {', '.join(product.aliases or [])}"
                     if product.aliases else product.name for product in products]
        batch = await provider.extract(state["latest_text"], state.get("messages", [])[:-1], names)
        intents = [intent.model_dump(mode="json") for intent in batch.intents]
        return {"detected_language": batch.language, "intents": intents,
                "extracted_entities": intents, "selected_agents": [DOMAIN[intent.kind] for intent in batch.intents]}

    async def agent_node(state: AssistantState) -> dict:
        intent = ExtractedIntent.model_validate(state["intents"][state["cursor"]])
        projected_credit = sum((Decimal(str(step["data"]["amount"])) for step in state["execution_plan"]
                                if step["kind"] == "credit_charge" and
                                step.get("customer_name", "").casefold() ==
                                (intent.customer_name or "").casefold()), Decimal("0"))
        async with session_factory() as session:
            member = await get_membership(session, UUID(state["shop_id"]), state["user_id"])
            if member is None:
                raise HTTPException(status_code=404, detail="Shop not found")
            try:
                planned_customers = {normalize_name(value)
                                     for previous in state["execution_plan"]
                                     if previous["kind"] == "customer_create"
                                     for value in [previous["intent"].get("customer_name") or "",
                                                   *previous["intent"].get("customer_variants", [])]}
                step = await prepare_intent(session, UUID(state["shop_id"]), member, intent,
                                            projected_credit=projected_credit if intent.kind == "credit_repayment" else Decimal("0"),
                                            planned_customers=planned_customers)
            except (ValueError, HTTPException) as exc:
                message = exc.detail if isinstance(exc, HTTPException) else str(exc)
                return {"cursor": state["cursor"] + 1,
                        "validation_errors": [*state["validation_errors"], message],
                        "clarification_needed": state.get("clarification_needed", False) or
                        isinstance(exc, (NeedsClarification, ResolutionError))}
        return {"cursor": state["cursor"] + 1,
                "execution_plan": [*state["execution_plan"], step],
                "tool_results": state["tool_results"] if step["write"] else [*state["tool_results"],
                    {"index": state["cursor"], "write": False, "kind": step["kind"], "data": step.get("data", {})}]}

    def next_agent(state: AssistantState) -> str:
        if state["cursor"] < len(state["intents"]):
            return DOMAIN[state["intents"][state["cursor"]]["kind"]] + "_agent"
        if state["validation_errors"]:
            return "respond"
        return "quick" if any(step["write"] for step in state["execution_plan"]) else "respond"

    async def quick(state: AssistantState) -> dict:
        if len(state["intents"]) != 1 or len(state["execution_plan"]) != 1:
            return {"quick_action": False}
        intent = ExtractedIntent.model_validate(state["intents"][0])
        step = state["execution_plan"][0]
        if (not intent.explicit_action or step.get("unverified_resolution") or
                step["kind"] not in {"sale", "stock_receipt", "expense", "credit_repayment"}):
            return {"quick_action": False}
        data = step["data"]
        if step["kind"] == "stock_receipt":
            value = Decimal(str(data["quantity"])) * Decimal(str(data["unit_cost"]))
        else:
            value = Decimal(str(step.get("total") or data.get("amount", 0)))
        async with session_factory() as session:
            settings = await session.get(ShopSettings, UUID(state["shop_id"]))
        allowed = bool(settings and settings.confirmation_mode == "quick" and value <= settings.quick_action_limit)
        return {"quick_action": allowed, "execution_status": "approved" if allowed else "processing"}

    def after_quick(state: AssistantState) -> str:
        return "execute" if state["quick_action"] else "review"

    def review(state: AssistantState) -> dict:
        decision = interrupt({"request_id": state["request_id"], "language": state["detected_language"],
                              "steps": [step for step in state["execution_plan"] if step["write"]]})
        if decision.get("decision") == "reject":
            return {"execution_status": "rejected", "pending_confirmation": None}
        return {"execution_status": "approved", "edits": decision.get("edits", []),
                "pending_confirmation": None}

    def after_review(state: AssistantState) -> str:
        return "execute" if state["execution_status"] == "approved" else "respond"

    async def execute(state: AssistantState) -> dict:
        read_results = list(state["tool_results"])
        results = list(read_results)
        final_plan = list(state["execution_plan"])
        errors: list[str] = []
        edits = {edit["index"]: StepEdit.model_validate(edit) for edit in state.get("edits", [])}
        async with session_factory() as session:
            session.info["defer_commit"] = True
            member = await get_membership(session, UUID(state["shop_id"]), state["user_id"])
            if member is None:
                errors.append("Shop access was removed before confirmation.")
            for index, original in enumerate(state["execution_plan"]):
                if errors or not original["write"]:
                    continue
                try:
                    # Recheck the exact proposal even when the user edited one
                    # field; an unrelated price or product change needs a new preview.
                    if not original.get("deferred_customer"):
                        fresh = await prepare_intent(
                            session, UUID(state["shop_id"]), member,
                            ExtractedIntent.model_validate(original["intent"]),
                        )
                        if fresh["data"] != original["data"]:
                            raise ValueError("Business data changed after preview. Please submit the command again.")
                    intent = apply_edit(ExtractedIntent.model_validate(original["intent"]), edits.get(index))
                    current = await prepare_intent(session, UUID(state["shop_id"]), member, intent)
                    result = await execute_step(session, UUID(state["shop_id"]), member,
                                                UUID(state["request_id"]), UUID(state["conversation_id"]),
                                                index, current)
                    results.append({"write": True, "kind": original["kind"],
                                    "label": current["label"], "data": result})
                except (ValueError, HTTPException) as exc:
                    errors.append(exc.detail if isinstance(exc, HTTPException) else str(exc))
            if not errors:
                for index, original in enumerate(state["execution_plan"]):
                    if original["write"] or original["kind"] not in {
                        "sales_summary", "profit", "purchase_spending", "top_product", "inventory",
                        "low_stock", "expiring", "credit_balance", "supplier_prices",
                    }:
                        continue
                    try:
                        current = await prepare_intent(session, UUID(state["shop_id"]), member,
                                                       ExtractedIntent.model_validate(original["intent"]))
                        final_plan[index] = current
                        read_results = [row for row in read_results if row.get("index") != index]
                        read_results.append({"index": index, "write": False, "kind": current["kind"],
                                             "data": current.get("data", {})})
                    except (ValueError, HTTPException) as exc:
                        errors.append(exc.detail if isinstance(exc, HTTPException) else str(exc))
                        break
            if errors:
                await session.rollback()
                results = list(state["tool_results"])
                final_plan = list(state["execution_plan"])
            else:
                await session.commit()
                results = [row for row in results if row.get("write")] + read_results
        return {"tool_results": results, "execution_plan": final_plan, "validation_errors": errors,
                "execution_status": "failed" if errors else "completed"}

    def respond(state: AssistantState) -> dict:
        return {"response_payload": summarize(state)}

    builder = StateGraph(AssistantState)
    builder.add_node("validate", validate)
    builder.add_node("extract", extract)
    builder.add_node("supervisor", lambda state: {})
    for domain in ("sales", "inventory", "credit", "expense", "supplier", "analytics", "forecast", "optimization"):
        builder.add_node(domain + "_agent", agent_node)
        builder.add_edge(domain + "_agent", "supervisor")
    builder.add_node("review", review)
    builder.add_node("quick", quick)
    builder.add_node("execute", execute)
    builder.add_node("respond", respond)
    builder.add_edge(START, "validate")
    builder.add_edge("validate", "extract")
    builder.add_edge("extract", "supervisor")
    builder.add_conditional_edges("supervisor", next_agent)
    builder.add_conditional_edges("quick", after_quick)
    builder.add_conditional_edges("review", after_review)
    builder.add_edge("execute", "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)
