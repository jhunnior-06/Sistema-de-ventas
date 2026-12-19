"""Direcciones de entrega del cliente (varias por cuenta, como en AliExpress).

Cada dirección es detallada: quién recibe, celular, departamento, provincia,
distrito, calle y número, piso/depto, referencia y, opcionalmente, el punto en el
mapa para que el motorizado llegue sin perderse.
"""
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_customer
from app.models import PERU_DEPARTMENTS, CustomerAddress, User
from app.web import clean, redirect, render, safe_next

router = APIRouter()

MIN_PHONE_DIGITS = 7
LIMA_PROVINCES = ("Lima", "Barranca", "Cajatambo", "Canta", "Cañete", "Huaral", "Huarochirí",
                  "Huaura", "Oyón", "Yauyos")
# Sugerencias para Lima Metropolitana y Callao (en otras zonas se escribe libremente).
DISTRICT_SUGGESTIONS = {
    "Lima": (
        "Ancón", "Ate", "Barranco", "Breña", "Carabayllo", "Cercado de Lima", "Chaclacayo",
        "Chorrillos", "Cieneguilla", "Comas", "El Agustino", "Independencia", "Jesús María",
        "La Molina", "La Victoria", "Lince", "Los Olivos", "Lurigancho", "Lurín", "Magdalena del Mar",
        "Miraflores", "Pachacámac", "Pucusana", "Pueblo Libre", "Puente Piedra", "Punta Hermosa",
        "Punta Negra", "Rímac", "San Bartolo", "San Borja", "San Isidro", "San Juan de Lurigancho",
        "San Juan de Miraflores", "San Luis", "San Martín de Porres", "San Miguel", "Santa Anita",
        "Santa María del Mar", "Santa Rosa", "Santiago de Surco", "Surquillo", "Villa El Salvador",
        "Villa María del Triunfo",
    ),
    "Callao": ("Bellavista", "Callao", "Carmen de la Legua Reynoso", "La Perla", "La Punta",
               "Mi Perú", "Ventanilla"),
}
MAX_ADDRESSES = 10


def user_addresses(db: Session, user: User) -> list[CustomerAddress]:
    return list(db.scalars(select(CustomerAddress).where(CustomerAddress.user_id == user.id)
                           .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id)).all())


def own_address(db: Session, user: User, address_id: int) -> CustomerAddress:
    address = db.scalar(select(CustomerAddress).where(CustomerAddress.id == address_id,
                                                      CustomerAddress.user_id == user.id))
    if not address:
        raise HTTPException(404, "Dirección no encontrada")
    return address


def parse_coordinate(value: str | None, limit: float) -> float | None:
    try:
        number = float(value) if clean(value) else None
    except ValueError:
        return None
    return number if number is not None and -limit <= number <= limit else None


def address_fields(form: dict) -> dict:
    """Valida los campos de la dirección; lanza ValueError con el mensaje para el cliente."""
    data = {key: (clean(form.get(key)) or "") for key in (
        "label", "recipient_name", "recipient_phone", "department", "province", "district",
        "street", "apartment", "reference")}
    required = {
        "recipient_name": "el nombre de quien recibe", "recipient_phone": "el celular de quien recibe",
        "department": "el departamento", "province": "la provincia", "district": "el distrito",
        "street": "la calle o avenida con número", "reference": "una referencia",
    }
    missing = [label for key, label in required.items() if not data[key]]
    if missing:
        raise ValueError("Completa " + ", ".join(missing) + ".")
    if data["department"] not in PERU_DEPARTMENTS:
        raise ValueError("Elige un departamento de la lista.")
    if len(re.sub(r"\D", "", data["recipient_phone"])) < MIN_PHONE_DIGITS:
        raise ValueError("El celular de quien recibe no es válido.")
    limits = {"label": 40, "recipient_name": 160, "recipient_phone": 30, "province": 80,
              "district": 80, "street": 200, "apartment": 100, "reference": 255}
    for key, size in limits.items():
        data[key] = data[key][:size]
    data["label"] = data["label"] or "Casa"
    data["apartment"] = data["apartment"] or None
    lat, lng = parse_coordinate(form.get("lat"), 90), parse_coordinate(form.get("lng"), 180)
    data["lat"], data["lng"] = (lat, lng) if lat is not None and lng is not None else (None, None)
    return data


def back_url(request: Request, next_url: str | None = None) -> str:
    return safe_next(next_url or request.query_params.get("next")) or "/mis-direcciones"


@router.get("/mis-direcciones", response_class=HTMLResponse)
def addresses_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    from app.routers.store import store_categories  # Evita una importación circular.
    return render(request, "addresses.html", current_user=current_user,
                  addresses=user_addresses(db, current_user), departments=PERU_DEPARTMENTS,
                  lima_provinces=LIMA_PROVINCES, district_suggestions=DISTRICT_SUGGESTIONS,
                  next=safe_next(request.query_params.get("next")), categories=store_categories(db))


def make_default(db: Session, user: User, address: CustomerAddress) -> None:
    db.execute(update(CustomerAddress).where(CustomerAddress.user_id == user.id)
               .values(is_default=False))
    address.is_default = True


@router.post("/mis-direcciones")
async def create_address(request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    form = await request.form()
    next_url = form.get("next")
    existing = user_addresses(db, current_user)
    if len(existing) >= MAX_ADDRESSES:
        return redirect(back_url(request, next_url), error=f"Puedes guardar hasta {MAX_ADDRESSES} direcciones")
    try:
        data = address_fields(dict(form))
    except ValueError as error:
        retry = f"/mis-direcciones?next={quote(safe_next(next_url))}" if safe_next(next_url) else "/mis-direcciones"
        return redirect(retry, error=str(error))
    address = CustomerAddress(user_id=current_user.id, **data)
    db.add(address)
    db.flush()
    if not existing or form.get("is_default"):
        make_default(db, current_user, address)
    db.commit()
    return redirect(back_url(request, next_url), ok="Dirección guardada")


@router.post("/mis-direcciones/{address_id}/editar")
async def update_address(address_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    address = own_address(db, current_user, address_id)
    form = await request.form()
    try:
        data = address_fields(dict(form))
    except ValueError as error:
        return redirect("/mis-direcciones", error=str(error))
    for key, value in data.items():
        setattr(address, key, value)
    if form.get("is_default"):
        make_default(db, current_user, address)
    db.commit()
    return redirect("/mis-direcciones", ok="Dirección actualizada")


@router.post("/mis-direcciones/{address_id}/principal")
def default_address(address_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    make_default(db, current_user, own_address(db, current_user, address_id))
    db.commit()
    return redirect("/mis-direcciones", ok="Dirección principal actualizada")


@router.post("/mis-direcciones/{address_id}/eliminar")
def delete_address(address_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    address = own_address(db, current_user, address_id)
    was_default = address.is_default
    db.delete(address)
    db.flush()
    if was_default:
        remaining = user_addresses(db, current_user)
        if remaining:
            remaining[0].is_default = True
    db.commit()
    return redirect("/mis-direcciones", ok="Dirección eliminada")
