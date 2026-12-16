from sqlalchemy.orm import Session

from app.models import PAYMENT_PENDING, Sale
from app.payments.base import PaymentProvider, PaymentResult


class ManualPaymentProvider(PaymentProvider):
    """Pago coordinado con el negocio (efectivo contra entrega, Yape/Plin o transferencia).

    El administrador marca el pedido como pagado al entregarlo.
    """

    name = "manual"
    label = "Pago al recibir / Yape / transferencia"

    def start_payment(self, db: Session, sale: Sale) -> PaymentResult:
        return PaymentResult(
            status=PAYMENT_PENDING,
            reference=sale.invoice_number,
            instructions="Te contactaremos para coordinar el pago y la entrega.",
        )
