"""Datos del negocio (nombre, contacto...) editables por el administrador.

Las variables de entorno BUSINESS_* son solo el valor inicial: lo que el admin
guarde en Configuración tiene prioridad. Se lee de la base de datos con una caché
corta para no consultar en cada uso y para que, con varias instancias (Vercel),
todas vean el cambio en pocos segundos.
"""
import logging
import re
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import BUSINESS as DEFAULTS
from app.database import SessionLocal
from app.models import Setting

logger = logging.getLogger(__name__)

EDITABLE_FIELDS = ("name", "ruc", "address", "phone", "whatsapp", "commission")
MAX_COMMISSION = 50
CACHE_SECONDS = 30
PERU_CODE = "51"
MIN_WHATSAPP_DIGITS = 8


def normalize_whatsapp(value: str | None) -> str:
    """Deja solo dígitos y añade el código de Perú a los celulares de 9 dígitos."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 9 and digits.startswith("9"):
        digits = PERU_CODE + digits
    return digits


def parse_commission(value: str | None) -> str:
    """Comisión de la plataforma por venta, en %, como texto con hasta 2 decimales."""
    text_value = (value or "0").strip().replace(",", ".").rstrip("%").strip() or "0"
    try:
        percent = round(float(text_value), 2)
    except ValueError as error:
        raise ValueError("La comisión debe ser un número, por ejemplo 8 o 8.5") from error
    if not 0 <= percent <= MAX_COMMISSION:
        raise ValueError(f"La comisión debe estar entre 0 y {MAX_COMMISSION} %")
    return f"{percent:g}"


class BusinessInfo(dict):
    """Diccionario que se recarga solo desde la tabla settings."""

    def __init__(self):
        super().__init__(DEFAULTS)
        self._loaded_at = 0.0

    def invalidate(self) -> None:
        self._loaded_at = 0.0

    def _refresh(self) -> None:
        if time.monotonic() - self._loaded_at < CACHE_SECONDS:
            return
        self._loaded_at = time.monotonic()
        try:
            with SessionLocal() as db:
                stored = load_settings(db)
        except Exception:  # La tabla aún no existe o la BD no responde: usar lo último conocido.
            logger.warning("No se pudo leer la configuración del negocio", exc_info=True)
            return
        values = dict(DEFAULTS)
        values.update({k: v for k, v in stored.items() if v is not None})
        super().clear()
        super().update(values)

    def __getitem__(self, key):
        self._refresh()
        return super().__getitem__(key)

    def get(self, key, default=None):
        self._refresh()
        return super().get(key, default)


def load_settings(db: Session) -> dict[str, str | None]:
    rows = db.scalars(select(Setting).where(Setting.key.in_(EDITABLE_FIELDS))).all()
    return {row.key: row.value for row in rows}


def save_settings(db: Session, values: dict[str, str | None]) -> None:
    for key, value in values.items():
        if key not in EDITABLE_FIELDS:
            continue
        row = db.get(Setting, key)
        if row:
            row.value = value
        else:
            db.add(Setting(key=key, value=value))
    db.commit()
    business.invalidate()


business = BusinessInfo()
