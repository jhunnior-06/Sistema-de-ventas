"""Plantillas, filtros y utilidades compartidas por las rutas."""
import hashlib
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from app.business import business
from app.config import ROLE_LABELS
from app.geo import COUNTRIES, split_phone, whatsapp_digits
from app.models import (
    DELIVERY_METHODS,
    MOVEMENT_TYPES,
    ORDER_FLOW,
    ORDER_STEP_LABELS,
    PAYMENT_METHODS,
    PAYMENT_STATUSES,
    SALE_STATUSES,
    SHIPPING_CARRIERS,
)
from app.product_details import load_specs
from app.timeutils import to_local

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
STATIC_DIR = BASE_DIR / "static"


def _asset_version() -> str:
    """Huella de los archivos estáticos: cambia en cada publicación con cambios.

    Se añade como ``?v=`` a cada CSS/JS/icono para que el navegador descargue
    la versión nueva tras un despliegue en vez de usar la que tenía guardada.
    """
    commit = os.getenv("VERCEL_GIT_COMMIT_SHA", "")[:10]
    if commit:
        return commit
    digest = hashlib.sha1()
    for path in sorted(STATIC_DIR.rglob("*")):
        if path.is_file():
            digest.update(str(path.relative_to(STATIC_DIR)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


ASSET_VERSION = _asset_version()


def asset(path: str) -> str:
    """URL versionada de un archivo de /static."""
    return f"/static/{path.lstrip('/')}?v={ASSET_VERSION}"


def format_currency(value) -> str:
    return f"S/ {Decimal(value or 0):,.2f}"


# Palabras clave -> icono para mostrar cada categoría sin depender de imágenes.
CATEGORY_ICONS = (
    (("tecno", "electr", "celular", "audio", "comput"), "headphones"),
    (("belleza", "cuidado", "cosm", "maquill"), "sparkles"),
    (("deport", "fitness", "gym"), "dumbbell"),
    (("hogar", "casa", "mueble", "decor"), "sofa"),
    (("moda", "ropa", "calzado", "vestir"), "shirt"),
    (("comida", "aliment", "bebida", "cocina", "abarrote"), "utensils"),
    (("libro", "escolar", "oficina", "papel"), "book"),
    (("juguete", "juego", "gamer"), "gamepad"),
    (("bebé", "bebe", "niño", "infantil"), "baby"),
    (("mascota",), "paw"),
    (("auto", "moto", "vehí"), "car"),
    (("salud", "farmacia"), "pill"),
    (("herramienta", "ferreter"), "wrench"),
)


# Categorías sugeridas al crear productos (se suman a las que ya existen en el catálogo).
DEFAULT_CATEGORIES = (
    "Tecnología", "Celulares y accesorios", "Computación", "Audio", "Electrohogar",
    "Moda", "Calzado", "Accesorios de moda", "Belleza y cuidado personal", "Salud",
    "Hogar", "Cocina", "Decoración", "Deportes", "Juguetes", "Bebés", "Mascotas",
    "Alimentos y bebidas", "Abarrotes", "Librería y oficina", "Ferretería y herramientas",
    "Automotriz", "Videojuegos", "Regalos", "Otros",
)


def category_options(existing: list[str]) -> list[str]:
    """Une las categorías ya usadas con las sugeridas, sin repetir (ignora mayúsculas)."""
    seen: dict[str, str] = {}
    for name in [*existing, *DEFAULT_CATEGORIES]:
        key = name.strip().casefold()
        if key and key not in seen:
            seen[key] = name.strip()
    return sorted(seen.values(), key=str.casefold)


def category_icon(category: str | None) -> str:
    name = (category or "").lower()
    for keywords, icon_name in CATEGORY_ICONS:
        if any(word in name for word in keywords):
            return icon_name
    return "tag"


def icon(name: str, cls: str = "", label: str | None = None) -> Markup:
    """Icono SVG del sprite /static/icons.svg (hereda el color del texto)."""
    aria = f'role="img" aria-label="{escape(label)}"' if label else 'aria-hidden="true"'
    return Markup(
        f'<svg class="ic {escape(cls)}" {aria} focusable="false">'
        f'<use href="{asset("icons.svg")}#{escape(name)}"></use></svg>'
    )


def format_datetime(value, fmt: str = "%d/%m/%Y %H:%M") -> str:
    local = to_local(value)
    return local.strftime(fmt) if local else ""


templates.env.filters["currency"] = format_currency
templates.env.filters["localdt"] = format_datetime
templates.env.filters["split_phone"] = split_phone
templates.env.filters["wa"] = whatsapp_digits
templates.env.globals.update(
    business=business, role_labels=ROLE_LABELS, payment_methods=PAYMENT_METHODS,
    sale_statuses=SALE_STATUSES, movement_types=MOVEMENT_TYPES, order_flow=ORDER_FLOW,
    order_step_labels=ORDER_STEP_LABELS, delivery_methods=DELIVERY_METHODS,
    shipping_carriers=SHIPPING_CARRIERS, phone_countries=list(COUNTRIES.values()),
    payment_statuses=PAYMENT_STATUSES, icon=icon, category_icon=category_icon,
    asset=asset, asset_version=ASSET_VERSION, load_specs=load_specs,
)


def render(request: Request, name: str, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, name, context)


def redirect(path: str, ok: str | None = None, error: str | None = None) -> RedirectResponse:
    params = {k: v for k, v in (("ok", ok), ("error", error)) if v}
    if params:
        path += ("&" if "?" in path else "?") + urlencode(params, quote_via=quote)
    return RedirectResponse(path, status_code=303)


def valid_username(username: str) -> bool:
    return len(username) >= 3 and username.replace("_", "").replace(".", "").isalnum()


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def to_decimal(value: str | None, default: str = "0") -> Decimal:
    try:
        return Decimal((value or "").strip() or default)
    except InvalidOperation as error:
        raise ValueError("Número inválido") from error


def safe_next(value: str | None) -> str:
    """Solo permite redirecciones internas tras iniciar sesión."""
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return ""


