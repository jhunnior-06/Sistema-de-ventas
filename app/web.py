"""Plantillas, filtros y utilidades compartidas por las rutas."""
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import BUSINESS, ROLE_LABELS
from app.models import (
    DELIVERY_METHODS,
    MOVEMENT_TYPES,
    ORDER_FLOW,
    ORDER_STEP_LABELS,
    PAYMENT_METHODS,
    PAYMENT_STATUSES,
    SALE_STATUSES,
)
from app.timeutils import to_local

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def format_currency(value) -> str:
    return f"S/ {Decimal(value or 0):,.2f}"


def format_datetime(value, fmt: str = "%d/%m/%Y %H:%M") -> str:
    local = to_local(value)
    return local.strftime(fmt) if local else ""


templates.env.filters["currency"] = format_currency
templates.env.filters["localdt"] = format_datetime
templates.env.globals.update(
    business=BUSINESS, role_labels=ROLE_LABELS, payment_methods=PAYMENT_METHODS,
    sale_statuses=SALE_STATUSES, movement_types=MOVEMENT_TYPES, order_flow=ORDER_FLOW,
    order_step_labels=ORDER_STEP_LABELS, delivery_methods=DELIVERY_METHODS,
    payment_statuses=PAYMENT_STATUSES,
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


