"""Direcciones de entrega del cliente (varias por cuenta, como en AliExpress).

Cada dirección es detallada: quién recibe, celular, departamento, provincia,
distrito, calle y número, piso/depto, referencia y, opcionalmente, el punto en el
mapa para que el motorizado llegue sin perderse.
"""
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_customer
from app.geo import COUNTRIES, DEFAULT_COUNTRY, country_for, parse_phone
from app.models import PERU_DEPARTMENTS, CustomerAddress, User
from app.web import clean, redirect, render, safe_next

router = APIRouter()

OTHER_DISTRICT = "__otro"
# Ubigeo del Perú (departamento → provincia → distritos), datos de RENIEC vía el
# paquete geo-peru (licencia MIT). El navegador usa el mismo archivo para los desplegables.
UBIGEO_FILE = Path(__file__).resolve().parent.parent / "static" / "data" / "ubigeo-peru.json"


@lru_cache(maxsize=1)
def ubigeo() -> dict[str, dict[str, list[str]]]:
    return json.loads(UBIGEO_FILE.read_text(encoding="utf-8"))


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
    """Valida los campos de la dirección; lanza ValueError con el mensaje para el cliente.

    Primero el país: Perú usa departamento/provincia/distrito del ubigeo; los demás
    países, sus propias divisiones (estado, ciudad, comuna...) y código postal.
    """
    get = lambda key: clean(form.get(key)) or ""  # noqa: E731
    country = country_for(get("country") or DEFAULT_COUNTRY)
    if not country:
        raise ValueError("Elige el país de la lista.")
    data = {key: get(key) for key in ("label", "recipient_name", "street", "apartment", "reference")}
    data["country"] = country.name
    if country.code == "PE":
        data["department"], data["province"], data["district"] = get("department"), get("province"), get("district")
        if data["district"] == OTHER_DISTRICT:  # Distrito nuevo que aún no está en la lista.
            data["district"] = get("district_other")
        data["postal_code"] = None
    else:
        data["department"], data["province"], data["district"] = get("region"), get("city"), get("locality")
        data["postal_code"] = get("postal_code")[:20] or None
    required = {
        "recipient_name": "el nombre de quien recibe",
        "department": country.region.lower(), "province": country.city.lower(),
        "street": "la calle o avenida con número", "reference": "una referencia",
    }
    if country.locality and country.code == "PE":
        required["district"] = country.locality.lower()
    missing = [label for key, label in required.items() if not data[key]]
    if missing:
        raise ValueError("Completa " + ", ".join(missing) + ".")
    if country.code == "PE":
        if data["department"] not in PERU_DEPARTMENTS:
            raise ValueError("Elige un departamento de la lista.")
        if data["province"] not in ubigeo().get(data["department"], {}):
            raise ValueError("Elige una provincia de la lista.")
    data["recipient_phone"] = parse_phone(form.get("recipient_phone_country") or country.code,
                                          form.get("recipient_phone"))
    limits = {"label": 40, "recipient_name": 160, "department": 40, "province": 80, "district": 80,
              "street": 200, "apartment": 100, "reference": 255}
    for key, size in limits.items():
        data[key] = data[key][:size]
    data["label"] = data["label"] or "Casa"
    data["apartment"] = data["apartment"] or None
    data["district"] = data["district"] or ""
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
                  countries=list(COUNTRIES.values()), next=safe_next(request.query_params.get("next")),
                  categories=store_categories(db))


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
