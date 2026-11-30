from decimal import Decimal
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Language = Literal["en", "hi", "hinglish"]
IntentKind = Literal[
    "sale", "sale_reverse", "stock_receipt", "stock_adjustment", "credit_charge", "credit_repayment", "expense", "expense_reverse",
    "supplier_payment", "purchase_create", "sales_summary", "profit", "top_product", "inventory", "low_stock",
    "expiring", "credit_balance", "supplier_prices", "purchase_spending", "forecast", "purchase_plan", "clarify",
    "product_create", "customer_create", "product_alias", "customer_alias", "product_update", "customer_update",
]


class ProductMention(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    search_variants: list[str] = Field(default_factory=list, max_length=8)
    quantity: Decimal | None = None
    unit: str | None = None
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class ExtractedIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: IntentKind
    explicit_action: bool = False
    items: list[ProductMention] = Field(default_factory=list)
    product_name: str | None = None
    product_variants: list[str] = Field(default_factory=list, max_length=8)
    customer_name: str | None = None
    customer_variants: list[str] = Field(default_factory=list, max_length=8)
    supplier_name: str | None = None
    alias_name: str | None = None
    sku: str | None = None
    product_unit: str | None = None
    purchase_price: Decimal | None = None
    selling_price: Decimal | None = None
    customer_phone: str | None = None
    receive_inventory: bool = False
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
    unit: str | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    payment_method: Literal["cash", "upi", "credit"] | None = None
    add_items: list[ProductMention] = Field(default_factory=list, max_length=10)

    @model_validator(mode="before")
    @classmethod
    def split_quantity_unit(cls, value):
        if isinstance(value, dict) and isinstance(value.get("quantity"), str):
            match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s+([\w\u0900-\u097f]+)\s*", value["quantity"])
            if match:
                return {**value, "quantity": match.group(1), "unit": value.get("unit") or match.group(2)}
        return value


class ResumeInput(BaseModel):
    decision: Literal["approve", "reject"]
    edits: list[StepEdit] = Field(default_factory=list, max_length=5)


class PendingReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject", "edit", "question"]
    edits: list[StepEdit] = Field(default_factory=list, max_length=5)
    message: str | None = None
