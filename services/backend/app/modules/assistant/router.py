"""Authenticated conversation, confirmation, and SSE response endpoints."""

import json
import logging
from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership, get_user_id
from app.modules.assistant.graph import summarize
from app.modules.assistant.models import AssistantAudit, AssistantConversation, AssistantMessage, AssistantRequest
from app.modules.assistant.schemas import AssistantMessageInput, ConversationCreate, ExtractedIntent, ResumeInput, StepEdit
from app.modules.assistant.providers import MockProvider
from app.modules.assistant.tools import apply_edit, convert_quantity, prepare_intent, unique_row
from app.modules.catalog.models import Product
from app.modules.operations.idempotency import json_value
from app.modules.sales.router import money
from app.modules.shops.models import ShopMembership
from app.modules.shops.repository import get_membership

router = APIRouter(prefix="/shops/{shop_id}/assistant", tags=["assistant"])
logger = logging.getLogger(__name__)


def conversation_payload(row: AssistantConversation) -> dict:
    return json_value({"id": row.id, "title": row.title, "pending_request_id": row.pending_request_id,
                       "created_at": row.created_at, "updated_at": row.updated_at})


def message_payload(row: AssistantMessage) -> dict:
    return json_value({"id": row.id, "request_id": row.request_id, "role": row.role,
                       "content": row.content, "cards": row.cards, "created_at": row.created_at})


async def require_conversation(session: AsyncSession, shop_id: UUID, user_id: str,
                               conversation_id: UUID, *, lock: bool = False) -> AssistantConversation:
    query = select(AssistantConversation).where(
        AssistantConversation.id == conversation_id, AssistantConversation.shop_id == shop_id,
        AssistantConversation.user_id == user_id,
    )
    row = await session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return row


@router.get("/conversations")
async def list_conversations(shop_id: UUID, user_id: str = Depends(get_user_id),
                             _member: ShopMembership = Depends(get_shop_membership),
                             session: AsyncSession = Depends(get_session)):
    rows = (await session.scalars(select(AssistantConversation).where(
        AssistantConversation.shop_id == shop_id, AssistantConversation.user_id == user_id,
    ).order_by(AssistantConversation.updated_at.desc()).limit(100))).all()
    return [conversation_payload(row) for row in rows]


@router.post("/conversations", status_code=201)
async def create_conversation(shop_id: UUID, data: ConversationCreate,
                              user_id: str = Depends(get_user_id),
                              _member: ShopMembership = Depends(get_shop_membership),
                              session: AsyncSession = Depends(get_session)):
    row = AssistantConversation(shop_id=shop_id, user_id=user_id, title=data.title.strip())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return conversation_payload(row)


@router.get("/conversations/{conversation_id}")
async def get_conversation(shop_id: UUID, conversation_id: UUID,
                           user_id: str = Depends(get_user_id),
                           _member: ShopMembership = Depends(get_shop_membership),
                           session: AsyncSession = Depends(get_session)):
    row = await require_conversation(session, shop_id, user_id, conversation_id)
    messages = (await session.scalars(select(AssistantMessage).where(
        AssistantMessage.conversation_id == conversation_id,
        AssistantMessage.shop_id == shop_id,
    ).order_by(AssistantMessage.created_at, AssistantMessage.id).limit(200))).all()
    pending = None
    if row.pending_request_id:
        work = await session.get(AssistantRequest, row.pending_request_id)
        if work and work.status == "pending_confirmation":
            pending = work.result
    return {**conversation_payload(row), "messages": [message_payload(item) for item in messages], "pending": pending}


async def run_message(request: Request, session: AsyncSession, shop_id: UUID, user_id: str,
                      conversation_id: UUID, data: AssistantMessageInput) -> dict:
    conversation = await require_conversation(session, shop_id, user_id, conversation_id, lock=True)
    existing = await session.get(AssistantRequest, data.request_id)
    if existing:
        if existing.conversation_id != conversation_id or existing.shop_id != shop_id or existing.user_id != user_id:
            raise HTTPException(status_code=409, detail="Request ID is already in use")
        original = await session.scalar(select(AssistantMessage).where(
            AssistantMessage.request_id == data.request_id, AssistantMessage.role == "user",
        ))
        if original and original.content != data.text.strip():
            raise HTTPException(status_code=409, detail="Request ID belongs to a different message")
        return existing.result if existing.status != "processing" else {"status": "processing", "request_id": str(existing.id)}
    if conversation.pending_request_id:
        return await reply_to_pending(request, session, shop_id, user_id, conversation_id,
                                      conversation.pending_request_id, data)
    work = AssistantRequest(id=data.request_id, conversation_id=conversation_id, shop_id=shop_id,
                            user_id=user_id, status="processing", plan=[], result={})
    session.add(work)
    await session.flush()
    session.add(AssistantMessage(conversation_id=conversation_id, shop_id=shop_id, request_id=data.request_id,
                                 role="user", content=data.text.strip(), cards=[]))
    conversation.pending_request_id = data.request_id
    if conversation.title == "New conversation":
        conversation.title = data.text.strip()[:120]
    await session.commit()
    try:
        history = (await session.scalars(select(AssistantMessage).where(
            AssistantMessage.conversation_id == conversation_id, AssistantMessage.shop_id == shop_id,
        ).order_by(AssistantMessage.created_at.desc(), AssistantMessage.id.desc()).limit(12))).all()
        graph_input = {"user_id": user_id, "shop_id": str(shop_id), "conversation_id": str(conversation_id),
                       "request_id": str(data.request_id), "latest_text": data.text.strip(),
                       "messages": [{"role": row.role, "content": row.content} for row in reversed(history)]}
        result = await request.app.state.assistant_graph.ainvoke(
            graph_input, {"configurable": {"thread_id": str(conversation_id)}}
        )
        if result.get("__interrupt__"):
            steps = [{**step, "index": index} for index, step in enumerate(result["execution_plan"]) if step["write"]]
            payload = {"status": "pending_confirmation", "request_id": str(data.request_id),
                       "text": "कृपया इन बदलावों को जाँचकर मंज़ूर करें।" if result["detected_language"] == "hi" else "Review these changes before they are recorded.",
                       "steps": steps,
                       "cards": [{"kind": step["kind"], "label": step["label"], "data": step.get("data", {})}
                                 for step in result["execution_plan"] if not step["write"]],
                       "language": result["detected_language"]}
            work.status = "pending_confirmation"
        else:
            payload = result["response_payload"]
            work.status = payload["status"]
            conversation.pending_request_id = None
        work.plan = result.get("execution_plan", [])
        work.result = json_value(payload)
        session.add(AssistantMessage(conversation_id=conversation_id, shop_id=shop_id, request_id=data.request_id,
                                     role="assistant", content=payload["text"], cards=payload.get("cards", [])))
        await session.commit()
        if payload["status"] == "completed" and payload.get("affected_resources"):
            try:
                await request.app.state.redis.incr(f"analytics:version:{shop_id}")
            except Exception:
                logger.warning("Assistant analytics cache invalidation failed", exc_info=True)
        return work.result
    except Exception:
        logger.exception("Assistant request failed", extra={"request_id": str(data.request_id)})
        await session.rollback()
        work = await session.get(AssistantRequest, data.request_id)
        conversation = await require_conversation(session, shop_id, user_id, conversation_id, lock=True)
        if work:
            work.status = "failed"
            work.result = {"status": "failed", "request_id": str(data.request_id),
                           "text": "The assistant could not process this request. Please try a new message."}
        conversation.pending_request_id = None
        await session.commit()
        raise


async def reply_to_pending(request: Request, session: AsyncSession, shop_id: UUID, user_id: str,
                           conversation_id: UUID, request_id: UUID, data: AssistantMessageInput) -> dict:
    """Accept spoken confirmation or a safe preview edit for the pending request."""
    work = await session.scalar(select(AssistantRequest).where(
        AssistantRequest.id == request_id, AssistantRequest.shop_id == shop_id,
        AssistantRequest.conversation_id == conversation_id, AssistantRequest.user_id == user_id,
    ).with_for_update())
    if work is None or work.status != "pending_confirmation":
        raise HTTPException(status_code=409, detail="Request is not awaiting confirmation")
    text = data.text.strip()
    provider = getattr(request.app.state, "assistant_provider", None) or MockProvider()
    reply = await provider.interpret_pending(text, work.result.get("steps", []))
    session.add(AssistantMessage(conversation_id=conversation_id, shop_id=shop_id,
                                 request_id=request_id, role="user", content=text, cards=[]))
    if reply.action in {"approve", "reject"}:
        return await resume_request(request, shop_id, conversation_id, request_id,
                                    ResumeInput(decision=reply.action), user_id,
                                    await get_membership(session, shop_id, user_id), session)
    if reply.action == "edit":
        if not reply.edits:
            raise HTTPException(status_code=422, detail="Describe what to change in the preview")
        previous = {edit["index"]: edit for edit in work.result.get("edits", [])}
        steps = list(work.result["steps"])
        member = await get_membership(session, shop_id, user_id)
        if member is None:
            raise HTTPException(status_code=404, detail="Shop not found")
        for patch in reply.edits:
            if patch.index >= len(work.plan) or not work.plan[patch.index]["write"]:
                raise HTTPException(status_code=422, detail="Edit index must point to a proposed write")
            changes = patch.model_dump(mode="json", exclude_defaults=True)
            saved = previous.get(patch.index, {"index": patch.index})
            if patch.add_items:
                changes["add_items"] = [*saved.get("add_items", []), *changes["add_items"]]
            updated = {**saved, **changes}
            original = work.plan[patch.index]
            if patch.add_items and original["kind"] == "sale" and "amount" not in updated:
                base_intent = ExtractedIntent.model_validate(original["intent"])
                if base_intent.amount is not None:
                    added_total = Decimal("0")
                    for item in updated["add_items"]:
                        mention = item if isinstance(item, dict) else item.model_dump()
                        product = await unique_row(session, Product, shop_id, mention["name"], "product")
                        if mention.get("quantity") is None:
                            raise HTTPException(status_code=422, detail=f"How many {product.name} should be added?")
                        quantity = convert_quantity(Decimal(str(mention["quantity"])), mention.get("unit"), product.unit)
                        added_total += money(quantity * product.selling_price)
                    base_total = base_intent.amount
                    if updated.get("quantity") is not None and base_intent.items[0].quantity:
                        base_total = money(base_total * Decimal(str(updated["quantity"])) / base_intent.items[0].quantity)
                    updated["amount"] = str(money(base_total + added_total))
            edit = StepEdit.model_validate(updated)
            current = await prepare_intent(session, shop_id, member,
                                           apply_edit(ExtractedIntent.model_validate(original["intent"]), edit))
            steps = [current | {"index": patch.index} if step["index"] == patch.index else step
                     for step in steps]
            previous[patch.index] = edit.model_dump(mode="json", exclude_defaults=True)
        response = {**work.result, "text": "Updated the preview. Confirm or cancel this transaction.",
                    "steps": steps, "edits": list(previous.values())}
    else:
        response = {**work.result, "text": reply.message or "Confirm, cancel, or describe a change to the preview."}
        products = (await session.scalars(select(Product).where(
            Product.shop_id == shop_id, Product.active.is_(True)).limit(500))).all()
        catalog = [f"{product.name} | aliases: {', '.join(product.aliases or [])}"
                   if product.aliases else product.name for product in products]
        batch = await provider.extract(text, [], catalog)
        read_kinds = {"sales_summary", "profit", "purchase_spending", "top_product", "inventory",
                      "low_stock", "expiring", "credit_balance", "supplier_prices"}
        if all(intent.kind in read_kinds for intent in batch.intents):
            member = await get_membership(session, shop_id, user_id)
            if member is None:
                raise HTTPException(status_code=404, detail="Shop not found")
            steps = [await prepare_intent(session, shop_id, member, intent) for intent in batch.intents]
            answer = summarize({"detected_language": batch.language, "execution_plan": steps,
                                "tool_results": [], "validation_errors": [], "execution_status": "completed"})
            response = {**response, "text": answer["text"], "cards": answer["cards"]}
    work.result = json_value(response)
    session.add(AssistantMessage(conversation_id=conversation_id, shop_id=shop_id,
                                 request_id=request_id, role="assistant", content=response["text"],
                                 cards=response.get("cards", []) if reply.action == "question" else []))
    await session.commit()
    return work.result


@router.post("/conversations/{conversation_id}/messages")
async def post_message(request: Request, shop_id: UUID, conversation_id: UUID,
                       data: AssistantMessageInput, user_id: str = Depends(get_user_id),
                       _member: ShopMembership = Depends(get_shop_membership),
                       session: AsyncSession = Depends(get_session)):
    return await run_message(request, session, shop_id, user_id, conversation_id, data)


def event(name: str, payload: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/conversations/{conversation_id}/messages/stream")
async def stream_message(request: Request, shop_id: UUID, conversation_id: UUID,
                         data: AssistantMessageInput, user_id: str = Depends(get_user_id),
                         _member: ShopMembership = Depends(get_shop_membership)):
    async def stream() -> AsyncIterator[str]:
        yield event("status", {"status": "thinking"})
        try:
            async with request.app.state.session_factory() as session:
                payload = await run_message(request, session, shop_id, user_id, conversation_id, data)
            if payload.get("status") == "completed" and payload.get("affected_resources"):
                yield event("mutation", {"request_id": payload["request_id"],
                                         "transaction_id": payload.get("transaction_id"),
                                         "affected_resources": payload["affected_resources"],
                                         "affected_entities": payload.get("affected_entities", [])})
            for word in payload.get("text", "").split(" "):
                yield event("delta", {"text": word + " "})
            yield event("done", payload)
        except HTTPException as exc:
            yield event("error", {"status": exc.status_code, "detail": exc.detail})
        except Exception:
            yield event("error", {"status": 500, "detail": "Assistant request failed"})
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/conversations/{conversation_id}/requests/{request_id}/resume")
async def resume_request(request: Request, shop_id: UUID, conversation_id: UUID, request_id: UUID,
                         data: ResumeInput, user_id: str = Depends(get_user_id),
                         _member: ShopMembership = Depends(get_shop_membership),
                         session: AsyncSession = Depends(get_session)):
    conversation = await require_conversation(session, shop_id, user_id, conversation_id, lock=True)
    work = await session.scalar(select(AssistantRequest).where(
        AssistantRequest.id == request_id, AssistantRequest.conversation_id == conversation_id,
        AssistantRequest.shop_id == shop_id, AssistantRequest.user_id == user_id,
    ).with_for_update())
    if work is None:
        raise HTTPException(status_code=404, detail="Assistant request not found")
    if work.status in ("completed", "rejected", "partial", "failed"):
        return work.result
    if work.status != "pending_confirmation" or conversation.pending_request_id != request_id:
        raise HTTPException(status_code=409, detail="Request is not awaiting confirmation")
    for edit in data.edits:
        if edit.index >= len(work.plan) or not work.plan[edit.index]["write"]:
            raise HTTPException(status_code=422, detail="Edit index must point to a proposed write")
    saved_edits = {edit["index"]: edit for edit in work.result.get("edits", [])}
    for edit in data.edits:
        saved_edits[edit.index] = {**saved_edits.get(edit.index, {}),
                                  **edit.model_dump(mode="json", exclude_defaults=True)}
    decision = ResumeInput(decision=data.decision,
                           edits=[StepEdit.model_validate(edit) for edit in saved_edits.values()]
                           if data.decision == "approve" else [])
    work.status = "processing"
    await session.commit()
    try:
        result = await request.app.state.assistant_graph.ainvoke(
            Command(resume=decision.model_dump(mode="json")),
            {"configurable": {"thread_id": str(conversation_id)}},
        )
        if result.get("__interrupt__"):
            raise RuntimeError("Assistant remained interrupted after resume")
        payload = json_value(result["response_payload"])
        work.status = payload["status"]
        work.result = payload
        conversation.pending_request_id = None
        if decision.decision == "reject":
            session.add(AssistantAudit(shop_id=shop_id, conversation_id=conversation_id,
                                       request_id=request_id, step_index=-1, action="confirmation",
                                       status="rejected", payload=decision.model_dump(mode="json"), result=payload))
        session.add(AssistantMessage(conversation_id=conversation_id, shop_id=shop_id, request_id=request_id,
                                     role="assistant", content=payload["text"], cards=payload.get("cards", [])))
        await session.commit()
        # A streaming HTTP response is returned before its body performs the
        # operation, so middleware invalidation runs too early in that path.
        if payload["status"] == "completed" and payload.get("affected_resources"):
            try:
                await request.app.state.redis.incr(f"analytics:version:{shop_id}")
            except Exception:
                logger.warning("Assistant analytics cache invalidation failed", exc_info=True)
        return payload
    except Exception:
        logger.exception("Assistant resume failed", extra={"request_id": str(request_id)})
        await session.rollback()
        work = await session.get(AssistantRequest, request_id)
        if work:
            work.status = "pending_confirmation"
            await session.commit()
        raise
