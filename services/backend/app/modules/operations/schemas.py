from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

Money = Decimal
Quantity = Decimal
PaymentMethod = Literal["cash", "upi", "credit"]
CashMethod = Literal["cash", "upi"]


class CategoryInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ProductInput(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=140)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    category_id: UUID | None = None
    unit: str = Field(default="piece", min_length=1, max_length=20)
    purchase_price: Money = Field(ge=0, max_digits=14, decimal_places=2)
    selling_price: Money = Field(ge=0, max_digits=14, decimal_places=2)
    minimum_stock: Quantity = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=3)

    @field_validator("sku", "name", "unit")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value

    @field_validator("aliases")
    @classmethod
    def clean_aliases(cls, values: list[str]) -> list[str]:
        aliases = [value.strip() for value in values]
        if any(not value or len(value) > 140 for value in aliases):
            raise ValueError("Each alias must be 1 to 140 characters")
        return aliases


class ProductUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=140)
    aliases: list[str] | None = Field(default=None, max_length=20)
    category_id: UUID | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    purchase_price: Money | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    selling_price: Money | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    minimum_stock: Quantity | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    active: bool | None = None

    @field_validator("aliases")
    @classmethod
    def clean_aliases(cls, values: list[str] | None) -> list[str] | None:
        return ProductInput.clean_aliases(values) if values is not None else None


class SupplierInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


class SupplierQuoteInput(BaseModel):
    product_id: UUID
    quoted_price: Money = Field(ge=0, max_digits=14, decimal_places=2)
    minimum_order_quantity: Quantity = Field(default=Decimal("1"), gt=0, max_digits=14, decimal_places=3)
    pack_size: Quantity = Field(default=Decimal("1"), gt=0, max_digits=14, decimal_places=3)
    lead_time_days: int = Field(default=0, ge=0, le=365)


class StockReceiptInput(BaseModel):
    product_id: UUID
    quantity: Quantity = Field(gt=0, max_digits=14, decimal_places=3)
    unit_cost: Money = Field(ge=0, max_digits=14, decimal_places=2)
    expiry_date: date | None = None


class StockAdjustmentInput(BaseModel):
    batch_id: UUID
    quantity_change: Quantity = Field(max_digits=14, decimal_places=3)
    reason: Literal["count_correction", "damage", "wastage", "return"]

    @model_validator(mode="after")
    def check_sign(self):
        if self.quantity_change == 0:
            raise ValueError("Quantity change cannot be zero")
        if self.reason in ("damage", "wastage") and self.quantity_change > 0:
            raise ValueError("Damage and wastage must reduce stock")
        return self


class SaleLineInput(BaseModel):
    product_id: UUID
    quantity: Quantity = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Money | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)


class SalePaymentInput(BaseModel):
    method: PaymentMethod
    amount: Money = Field(gt=0, max_digits=14, decimal_places=2)


class SaleInput(BaseModel):
    items: list[SaleLineInput] = Field(min_length=1, max_length=100)
    discount_amount: Money = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    payments: list[SalePaymentInput] = Field(min_length=1, max_length=3)
    customer_id: UUID | None = None
    due_at: datetime | None = None
    occurred_at: datetime | None = None

    @model_validator(mode="after")
    def validate_lines(self):
        ids = [item.product_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Each product may appear only once per sale")
        methods = [payment.method for payment in self.payments]
        if len(methods) != len(set(methods)):
            raise ValueError("Combine amounts for the same payment method")
        if "credit" in methods and self.customer_id is None:
            raise ValueError("Credit sales require a customer")
        return self


class HistoricalSaleRow(BaseModel):
    occurred_on: date
    sku: str = Field(min_length=1, max_length=80)
    quantity: Quantity = Field(gt=0, max_digits=14, decimal_places=3)
    unit_price: Money = Field(ge=0, max_digits=14, decimal_places=2)
    unit_cost: Money = Field(ge=0, max_digits=14, decimal_places=2)
    payment_method: PaymentMethod
    customer_name: str | None = Field(default=None, max_length=120)
    due_on: date | None = None

    @field_validator("sku")
    @classmethod
    def strip_sku(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("SKU cannot be blank")
        return value

    @field_validator("customer_name")
    @classmethod
    def strip_customer(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def validate_credit(self):
        if self.payment_method == "credit" and not self.customer_name:
            raise ValueError("Credit rows require customer_name")
        if self.due_on and self.payment_method != "credit":
            raise ValueError("Due date is only valid for credit")
        return self


class HistoricalSalesImport(BaseModel):
    rows: list[HistoricalSaleRow] = Field(min_length=1, max_length=5000)


class CustomerInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    aliases: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("aliases")
    @classmethod
    def clean_aliases(cls, values: list[str]) -> list[str]:
        aliases = [value.strip() for value in values]
        if any(not value or len(value) > 120 for value in aliases):
            raise ValueError("Each alias must be 1 to 120 characters")
        return aliases


class CreditChargeInput(BaseModel):
    customer_id: UUID
    amount: Money = Field(gt=0, max_digits=14, decimal_places=2)
    due_at: datetime | None = None


class CreditRepaymentInput(BaseModel):
    customer_id: UUID
    amount: Money = Field(gt=0, max_digits=14, decimal_places=2)
    method: CashMethod


class ExpenseInput(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    amount: Money = Field(gt=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=300)
    occurred_at: datetime | None = None


class PurchaseLineInput(BaseModel):
    product_id: UUID
    quantity: Quantity = Field(gt=0, max_digits=14, decimal_places=3)
    unit_cost: Money = Field(ge=0, max_digits=14, decimal_places=2)
    expiry_date: date | None = None


class PurchaseInput(BaseModel):
    supplier_id: UUID
    items: list[PurchaseLineInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_products(self):
        ids = [item.product_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Each product may appear only once per purchase")
        return self


class SupplierPaymentInput(BaseModel):
    amount: Money = Field(gt=0, max_digits=14, decimal_places=2)
    method: CashMethod
