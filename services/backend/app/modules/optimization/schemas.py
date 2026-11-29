from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Objective = Literal["profit", "revenue", "essential", "low_risk"]
Quantity = Decimal


class PlanInput(BaseModel):
    budget: Decimal = Field(gt=0, le=10_000_000, max_digits=10, decimal_places=2)
    horizon_days: Literal[7, 14, 30] = 7
    objective: Objective = "profit"
    product_ids: list[UUID] | None = Field(default=None, max_length=100)
    essential_product_ids: list[UUID] = Field(default_factory=list, max_length=100)
    essential_minimums: dict[UUID, Quantity] = Field(default_factory=dict, max_length=100)
    storage_capacities: dict[UUID, Quantity] = Field(default_factory=dict, max_length=100)
    shelf_life_days: dict[UUID, int] = Field(default_factory=dict, max_length=100)


class PlanEdit(BaseModel):
    product_id: UUID
    quantity: Quantity = Field(ge=0, max_digits=14, decimal_places=3)


class PlanDecision(BaseModel):
    decision: Literal["approve", "reject"]
    edits: list[PlanEdit] = Field(default_factory=list, max_length=100)
