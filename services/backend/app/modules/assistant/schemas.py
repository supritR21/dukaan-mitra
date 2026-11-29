from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["en", "hi", "hinglish"]
IntentKind = Literal[
    "sale", "sale_reverse", "stock_receipt", "stock_adjustment", "credit_charge", "credit_repayment", "expense", "expense_reverse",
    "supplier_payment", "purchase_create", "sales_summary", "profit", "top_product", "inventory", "low_stock",
    "expiring", "credit_balance", "supplier_prices", "purchase_spending", "forecast", "purchase_plan", "clarify",
]


class ProductMention(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    quantity: Decimal | None = None
    unit: str | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class ExtractedIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: IntentKind
    items: list[ProductMention] = Field(default_factory=list)
    product_name: str | None = None
    customer_name: str | None = None
    supplier_name: str | None = None
    record_id: UUID | None = None
    amount: Decimal | None = None
    payment_method: Literal["cash", "upi", "credit"] | None = None
    category: str | None = None
    adjustment_reason: Literal["count_correction", "damage", "wastage", "return"] | None = None
    period: Literal["today", "month"] | None = None
    horizon_days: Literal[7, 14, 30] | None = None
    objective: Literal["profit", "revenue", "essential", "low_risk"] | None = None
    question: str | None = None


class IntentBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Language
    intents: list[ExtractedIntent] = Field(min_length=1, max_length=5)


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=120)


class AssistantMessageInput(BaseModel):
    request_id: UUID
    text: str = Field(min_length=1, max_length=2000)


class StepEdit(BaseModel):
    index: int = Field(ge=0, le=4)
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    payment_method: Literal["cash", "upi", "credit"] | None = None


class ResumeInput(BaseModel):
    decision: Literal["approve", "reject"]
    edits: list[StepEdit] = Field(default_factory=list, max_length=5)
