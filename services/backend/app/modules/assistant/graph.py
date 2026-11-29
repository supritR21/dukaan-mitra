"""Checkpointed supervisor graph with domain nodes and a human approval interrupt."""

from typing import TypedDict
from uuid import UUID

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.assistant.providers import IntentProvider
from app.modules.assistant.schemas import ExtractedIntent, StepEdit
from app.modules.assistant.tools import DOMAIN, apply_edit, execute_step, prepare_intent
from app.modules.catalog.models import Product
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
    forecast_results: list[dict]
    optimization_results: list[dict]
    response_payload: dict
    execution_status: str
    cursor: int
    edits: list[dict]


def summarize(state: AssistantState) -> dict:
    language = state.get("detected_language", "en")
    errors = state.get("validation_errors", [])
    results = state.get("tool_results", [])
    plan = state.get("execution_plan", [])
    status = state.get("execution_status", "completed")
    if status == "rejected":
        text = "मैंने कोई बदलाव दर्ज नहीं किया।" if language == "hi" else "I did not record any changes."
    elif errors:
        prefix = "कृपया जाँचें: " if language == "hi" else "Please check: "
        text = prefix + "; ".join(errors)
        if any(result.get("write") for result in results):
            text += (" कुछ पहले के कदम दर्ज हो चुके हैं।" if language == "hi" else " Some earlier steps were recorded.")
    elif any(step["write"] for step in plan):
        labels = [step["label"] for step in plan if step["write"]]
        text = ("दर्ज किया: " if language == "hi" else "Recorded: ") + "; ".join(labels)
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
    final_status = ("partial" if errors and any(result.get("write") for result in results)
                    else "failed" if errors else status if status == "rejected" else "completed")
    return {"status": final_status,
            "text": text, "cards": [{"kind": step["kind"], "label": step["label"], "data": step.get("data", {})}
                                      for step in plan if not step["write"]],
            "results": results, "language": language}


def build_graph(session_factory: async_sessionmaker[AsyncSession], provider: IntentProvider, checkpointer):
    async def validate(state: AssistantState) -> dict:
        if not state.get("latest_text", "").strip():
            raise ValueError("Message cannot be empty")
        async with session_factory() as session:
            member = await get_membership(session, UUID(state["shop_id"]), state["user_id"])
            if member is None:
                raise HTTPException(status_code=404, detail="Shop not found")
        return {"cursor": 0, "execution_plan": [], "tool_results": [], "validation_errors": [],
                "pending_confirmation": None, "selected_agents": [], "intents": [],
                "extracted_entities": [], "forecast_results": [], "optimization_results": [],
                "response_payload": {}, "execution_status": "processing", "edits": []}

    async def extract(state: AssistantState) -> dict:
        async with session_factory() as session:
            names = (await session.scalars(select(Product.name).where(
                Product.shop_id == UUID(state["shop_id"]), Product.active.is_(True)
            ).limit(500))).all()
        batch = await provider.extract(state["latest_text"], state.get("messages", [])[:-1], names)
        intents = [intent.model_dump(mode="json") for intent in batch.intents]
        return {"detected_language": batch.language, "intents": intents,
                "extracted_entities": intents, "selected_agents": [DOMAIN[intent.kind] for intent in batch.intents]}

    async def agent_node(state: AssistantState) -> dict:
        intent = ExtractedIntent.model_validate(state["intents"][state["cursor"]])
        async with session_factory() as session:
            member = await get_membership(session, UUID(state["shop_id"]), state["user_id"])
            if member is None:
                raise HTTPException(status_code=404, detail="Shop not found")
            try:
                step = await prepare_intent(session, UUID(state["shop_id"]), member, intent)
            except (ValueError, HTTPException) as exc:
                message = exc.detail if isinstance(exc, HTTPException) else str(exc)
                return {"cursor": state["cursor"] + 1,
                        "validation_errors": [*state["validation_errors"], message]}
        return {"cursor": state["cursor"] + 1,
                "execution_plan": [*state["execution_plan"], step],
                "tool_results": state["tool_results"] if step["write"] else [*state["tool_results"], {"write": False, "kind": step["kind"], "data": step.get("data", {})}]}

    def next_agent(state: AssistantState) -> str:
        if state["cursor"] < len(state["intents"]):
            return DOMAIN[state["intents"][state["cursor"]]["kind"]] + "_agent"
        if state["validation_errors"]:
            return "respond"
        return "review" if any(step["write"] for step in state["execution_plan"]) else "respond"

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
        results = list(state["tool_results"])
        errors: list[str] = []
        edits = {edit["index"]: StepEdit.model_validate(edit) for edit in state.get("edits", [])}
        for index, original in enumerate(state["execution_plan"]):
            if not original["write"]:
                continue
            async with session_factory() as session:
                member = await get_membership(session, UUID(state["shop_id"]), state["user_id"])
                if member is None:
                    errors.append("Shop access was removed before confirmation.")
                    break
                try:
                    intent = apply_edit(ExtractedIntent.model_validate(original["intent"]), edits.get(index))
                    current = await prepare_intent(session, UUID(state["shop_id"]), member, intent)
                    if index not in edits and current["data"] != original["data"]:
                        raise ValueError("Business data changed after preview. Please submit the command again.")
                    result = await execute_step(session, UUID(state["shop_id"]), member,
                                                UUID(state["request_id"]), UUID(state["conversation_id"]),
                                                index, current)
                    results.append({"write": True, "kind": original["kind"], "data": result})
                except (ValueError, HTTPException) as exc:
                    errors.append(exc.detail if isinstance(exc, HTTPException) else str(exc))
                    break
        return {"tool_results": results, "validation_errors": errors,
                "execution_status": "partial" if errors and any(row.get("write") for row in results) else "failed" if errors else "completed"}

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
    builder.add_node("execute", execute)
    builder.add_node("respond", respond)
    builder.add_edge(START, "validate")
    builder.add_edge("validate", "extract")
    builder.add_edge("extract", "supervisor")
    builder.add_conditional_edges("supervisor", next_agent)
    builder.add_conditional_edges("review", after_review)
    builder.add_edge("execute", "respond")
    builder.add_edge("respond", END)
    return builder.compile(checkpointer=checkpointer)
