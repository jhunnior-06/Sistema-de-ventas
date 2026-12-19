"""Configuración central leída de variables de entorno."""
import os

IS_VERCEL = bool(os.getenv("VERCEL"))

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY and IS_VERCEL:
    raise RuntimeError("Configura SECRET_KEY en Vercel.")
SECRET_KEY = SECRET_KEY or "solo-para-desarrollo-local"

BUSINESS = {
    "name": os.getenv("BUSINESS_NAME", "VentaFácil"),
    "ruc": os.getenv("BUSINESS_RUC", ""),
    "address": os.getenv("BUSINESS_ADDRESS", ""),
    "phone": os.getenv("BUSINESS_PHONE", ""),
    "whatsapp": os.getenv("BUSINESS_WHATSAPP", ""),
    # Comisión de la plataforma por cada venta de las tiendas (%). Registro gratis.
    "commission": os.getenv("PLATFORM_COMMISSION", "0"),
}

# Proveedor de pagos de la tienda web (ver app/payments).
PAYMENT_PROVIDER = os.getenv("PAYMENT_PROVIDER", "manual")

ROLE_LABELS = {"admin": "Administrador", "user": "Vendedor", "customer": "Cliente"}
STAFF_ROLES = {"admin", "user"}
PAGE_SIZE = 25
