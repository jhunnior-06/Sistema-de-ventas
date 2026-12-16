from abc import ABC, abstractmethod
from dataclasses import dataclass

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import Sale


@dataclass
class PaymentResult:
    """Lo que la tienda necesita saber después de iniciar un pago."""

    status: str  # "pendiente" o "pagado" (ver app.models.PAYMENT_STATUSES)
    reference: str | None = None
    redirect_url: str | None = None  # Si la pasarela tiene página de pago propia.
    instructions: str | None = None  # Texto para mostrar al cliente.


class PaymentProvider(ABC):
    name: str = ""
    label: str = ""

    @abstractmethod
    def start_payment(self, db: Session, sale: Sale) -> PaymentResult:
        """Se llama justo después de crear el pedido web."""

    def handle_webhook(self, db: Session, request: Request, payload: dict) -> Sale | None:
        """Confirma pagos notificados por la pasarela. Devuelve la venta actualizada."""
        return None
