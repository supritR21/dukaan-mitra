from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class InitialProduct(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=140)
    category: str | None = Field(default=None, max_length=80)
    unit: str = Field(default="piece", min_length=1, max_length=20)
    purchase_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    selling_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    quantity: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=3)
    minimum_stock: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=3)
    expiry_date: date | None = None

    @field_validator("sku", "name", "unit", mode="after")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class ShopCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=60)
    owner_name: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=200)
    preferred_language: str = Field(default="hi", pattern="^(hi|en)$")
    currency: str = Field(default="INR", pattern="^INR$")
    opening_hours: dict[str, str] = Field(default_factory=dict)
    categories: list[str] = Field(default_factory=list, max_length=20)
    initial_products: list[InitialProduct] = Field(default_factory=list, max_length=500)

    @field_validator("name", "category", "owner_name", "location", mode="after")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value

    @model_validator(mode="after")
    def unique_inputs(self):
        categories = [item.strip().casefold() for item in self.categories]
        skus = [item.sku.casefold() for item in self.initial_products]
        if len(categories) != len(set(categories)):
            raise ValueError("Categories must be unique")
        if len(skus) != len(set(skus)):
            raise ValueError("Product SKUs must be unique")
        return self


class ShopRead(BaseModel):
    id: UUID
    name: str
    category: str
    owner_name: str
    location: str
    currency: str
    preferred_language: str
    confirmation_mode: str
    quick_action_limit: Decimal
    role: str
    is_demo: bool
    demo_purchase_budget: Decimal | None


class MemberAdd(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class AssistantPreferencesUpdate(BaseModel):
    confirmation_mode: str = Field(pattern="^(always|quick)$")
    quick_action_limit: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class MemberRead(BaseModel):
    id: UUID
    user_id: str
    role: str


class ProductRead(BaseModel):
    id: UUID
    sku: str
    name: str
    unit: str
    purchase_price: Decimal
    selling_price: Decimal
    quantity: Decimal
    expiry_date: date | None
