from typing import Literal

from pydantic import BaseModel, Field


class PosStaffMemberOut(BaseModel):
    id: int
    staff_name: str
    role: str
    location_id: int | None = None
    location_name: str | None = None


class PosStaffPublicOut(BaseModel):
    """Працівник на екрані вибору POS (публічний список, без ролей і закладів)."""

    id: int
    staff_name: str


# --- Меню POS (GET /pos/menu): категорії → страви → варіанти та групи додатків ---


class PosMenuVariantOut(BaseModel):
    id: int
    product_id: int
    label: str
    price: float
    weight: str | None = None
    is_available: bool
    sort_order: int


class PosMenuOptionItemOut(BaseModel):
    """Один додаток у групі: `id` — запис option_group_items, `variant_id` — те, що йде в замовлення."""

    id: int
    variant_id: int
    name: str
    price: float


class PosMenuOptionGroupOut(BaseModel):
    group_id: int
    name: str
    min_select: int
    max_select: int
    free_count: int
    items: list[PosMenuOptionItemOut]


class PosMenuProductOut(BaseModel):
    id: int
    category_id: int
    name: str
    description: str | None = None
    image_url: str | None = None
    is_available: bool
    sort_order: int
    variants: list[PosMenuVariantOut]
    option_groups: list[PosMenuOptionGroupOut]


class PosMenuCategoryOut(BaseModel):
    id: int
    name: str
    icon: str | None = None
    parent_id: int | None = None
    sort_order: int
    products: list[PosMenuProductOut]


class PosPinAuthIn(BaseModel):
    staff_id: int  # обов'язковий: PIN перевіряється лише для обраного працівника
    pin: str = Field(..., min_length=4, max_length=10)


class PosAuthOut(BaseModel):
    token: str
    staff: PosStaffMemberOut


class PosCustomerLookupOut(BaseModel):
    found: bool
    telegram_id: int | None = None
    first_name: str | None = None
    phone: str | None = None
    bonus_balance: int = 0
    orders_count: int = 0


class PosCustomerRegisterIn(BaseModel):
    phone: str = Field(..., min_length=6, max_length=30)
    name: str = Field("Client", max_length=100)


class PosCustomerRegisterOut(BaseModel):
    success: bool
    message: str
    customer: PosCustomerLookupOut


class PosOrderItemIn(BaseModel):
    variant_id: int
    qty: int = Field(..., ge=1, le=100)
    option_variant_ids: list[int] = Field(default_factory=list)
    comment: str | None = Field(None, max_length=200)


class PosOrderCreateIn(BaseModel):
    location_id: int
    fulfillment_type: Literal["dine_in", "pickup"] = "dine_in"
    table_number: str | None = Field(None, max_length=32)
    staff_id: int | None = None
    staff_name: str = Field("Персонал", max_length=100)
    customer_phone: str | None = None
    customer_name: str | None = None
    payment_method: Literal["cash", "card", "pending"] = "pending"
    bonus_spent: int = Field(0, ge=0)
    discount_percent: int = Field(0, ge=0, le=100)
    comment: str | None = Field(None, max_length=500)
    items: list[PosOrderItemIn] = Field(..., min_length=1)


class PosAddItemsIn(BaseModel):
    items: list[PosOrderItemIn] = Field(..., min_length=1)


class PosProductAvailabilityIn(BaseModel):
    is_available: bool


class PosCloseTableIn(BaseModel):
    payment_method: Literal["cash", "card", "mixed"] = "cash"
    cash_amount: float | None = None
    card_amount: float | None = None
    bonus_spent: int = Field(0, ge=0)
    discount_percent: int = Field(0, ge=0, le=100)
    customer_phone: str | None = None
    customer_name: str | None = None


class PosOrderCancelIn(BaseModel):
    reason: str = Field(..., min_length=2, max_length=300)
    staff_name: str | None = None  # ігнорується: ім'я береться з токена
    # Скасування погоджує адміністратор/керуючий своїм PIN — перевіряється на сервері
    approver_staff_id: int
    approver_pin: str = Field(..., min_length=4, max_length=10)


class PosOrderItemUpdateQtyIn(BaseModel):
    qty: int = Field(..., ge=1, le=100)


class PosShiftOpenIn(BaseModel):
    location_id: int
    opened_by_id: int | None = None
    opened_by_name: str = Field("Персонал", max_length=100)
    opening_cash: float = Field(0.0, ge=0.0)
    notes: str | None = None


class PosShiftCashOpIn(BaseModel):
    location_id: int
    staff_name: str = Field("Персонал", max_length=100)
    operation_type: Literal["cash_in", "cash_out"]
    amount: float = Field(..., gt=0.0)
    reason: str = Field(..., min_length=2, max_length=250)


class PosShiftCloseIn(BaseModel):
    location_id: int
    closed_by_id: int | None = None
    closed_by_name: str = Field("Персонал", max_length=100)
    closing_cash_actual: float = Field(..., ge=0.0)
    notes: str | None = None
