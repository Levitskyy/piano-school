from typing import Literal
from uuid import UUID

from pydantic import BaseModel, field_validator


class PurchasePaymentIn(BaseModel):
    offer_id: UUID
    slot_id: UUID
    promo_code: str | None = None
    payment_provider: Literal["yookassa", "prodamus"] = "yookassa"
    terms_accepted: bool

    @field_validator("terms_accepted")
    @classmethod
    def require_terms(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError(
                "Необходимо принять условия Публичной оферты и Политики конфиденциальности"
            )
        return value


class PurchasePaymentOut(BaseModel):
    order_id: UUID
    status: str
    total_minor: int
    discount_minor: int
    currency: str
    confirmation_url: str


class PaymentStatusOut(BaseModel):
    order_id: UUID
    status: str
    total_minor: int
    discount_minor: int
    currency: str
