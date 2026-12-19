from decimal import Decimal

from pydantic import BaseModel, Field


class SaleLine(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=100_000)


class SaleCreate(BaseModel):
    customer_name: str | None = Field(default=None, max_length=160)
    customer_id: int | None = None
    payment_method: str = Field(default="Efectivo", max_length=30)
    discount: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = Field(default=None, max_length=500)
    delivery_method: str | None = Field(default=None, max_length=20)
    shipping_address: str | None = Field(default=None, max_length=255)
    contact_phone: str | None = Field(default=None, max_length=30)
    contact_email: str | None = Field(default=None, max_length=160)
    contact_phone_country: str | None = Field(default=None, max_length=2)
    address_id: int | None = None
    items: list[SaleLine] = Field(min_length=1)


class FavoritesUpdate(BaseModel):
    """Lista completa de favoritos de la cuenta."""

    ids: list[int] = Field(default_factory=list, max_length=200)


class CartUpdate(BaseModel):
    """Carrito completo de la cuenta: id de producto -> cantidad."""

    items: dict[int, int] = Field(default_factory=dict, max_length=200)
