"""Pasarela de pagos desacoplada.

La tienda solo conoce la interfaz ``PaymentProvider``. Para conectar una pasarela real
(Culqi, Mercado Pago, Niubiz, Stripe...) crea una clase que la implemente en este paquete,
regístrala en ``PROVIDERS`` y define la variable de entorno ``PAYMENT_PROVIDER``.
"""
from app.payments.base import PaymentProvider, PaymentResult
from app.payments.manual import ManualPaymentProvider

PROVIDERS: dict[str, type[PaymentProvider]] = {
    ManualPaymentProvider.name: ManualPaymentProvider,
}


def get_provider(name: str | None = None) -> PaymentProvider:
    from app.config import PAYMENT_PROVIDER

    key = name or PAYMENT_PROVIDER
    provider_class = PROVIDERS.get(key)
    if not provider_class:
        raise RuntimeError(f"Proveedor de pago desconocido: {key}")
    return provider_class()


__all__ = ["PaymentProvider", "PaymentResult", "get_provider", "PROVIDERS"]
