"""Authenticated conversation, confirmation, and SSE response endpoints."""

import json
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_session, get_shop_membership, get_user_id
from app.modules.assistant.models import AssistantAudit, AssistantConversation, AssistantMessage, AssistantRequest
from app.modules.assistant.schemas import AssistantMessageInput, ConversationCreate, ResumeInput
from app.modules.operations.idempotency import json_value
from app.modules.shops.models import ShopMembership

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
        raise HTTPException(status_code=409, detail="Approve or reject the pending transaction first")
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
    work.status = "processing"
    await session.commit()
    try:
        result = await request.app.state.assistant_graph.ainvoke(
            Command(resume=data.model_dump(mode="json")),
            {"configurable": {"thread_id": str(conversation_id)}},
        )
        if result.get("__interrupt__"):
            raise RuntimeError("Assistant remained interrupted after resume")
        payload = json_value(result["response_payload"])
        work.status = payload["status"]
        work.result = payload
        conversation.pending_request_id = None
        if data.decision == "reject":
            session.add(AssistantAudit(shop_id=shop_id, conversation_id=conversation_id,
                                       request_id=request_id, step_index=-1, action="confirmation",
                                       status="rejected", payload=data.model_dump(mode="json"), result=payload))
        session.add(AssistantMessage(conversation_id=conversation_id, shop_id=shop_id, request_id=request_id,
                                     role="assistant", content=payload["text"], cards=payload.get("cards", [])))
        await session.commit()
        return payload
    except Exception:
        logger.exception("Assistant resume failed", extra={"request_id": str(request_id)})
        await session.rollback()
        work = await session.get(AssistantRequest, request_id)
        if work:
            work.status = "pending_confirmation"
            await session.commit()
        raise
