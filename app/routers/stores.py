"""Marketplace: solicitudes de tienda y panel del dueño de la plataforma.

Cualquiera puede pedir abrir su tienda gratis; queda "en revisión" y solo vende
cuando el dueño de la plataforma la aprueba. El dueño también puede suspenderla.
La plataforma cobra una comisión (%) por cada pedido web, configurable.
"""
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.business import business
from app.database import get_db
from app.deps import customer_profile, home_for, require_owner, session_user
from app.geo import parse_phone, whatsapp_digits
from app.models import (
    SALE_CANCELLED,
    STORE_APPROVED,
    STORE_PENDING,
    STORE_REJECTED,
    STORE_SUSPENDED,
    Product,
    Sale,
    User,
)
from app.security import hash_password
from app.services import money
from app.timeutils import utcnow
from app.web import clean, redirect, render, valid_username

router = APIRouter()


@router.get("/abrir-tienda", response_class=HTMLResponse)
def open_store_page(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if user and user.role == "admin":
        return redirect(home_for(user))
    if user and user.role != "customer":
        return redirect(home_for(user), error="Las cuentas de vendedor de una tienda no pueden abrir otra")
    # Un cliente abre su tienda con la misma cuenta: no vuelve a registrarse.
    customer = customer_profile(db, user) if user else None
    return render(request, "store_register.html", current_user=user, customer=customer)


@router.post("/abrir-tienda")
def open_store(
    request: Request, store_name: str = Form(...), display_name: str = Form(""),
    username: str = Form(""), password: str = Form(""), store_whatsapp: str = Form(""),
    store_whatsapp_country: str | None = Form(None), db: Session = Depends(get_db),
):
    store_name = (clean(store_name) or "")[:120]
    if not store_name:
        return redirect("/abrir-tienda", error="Escribe el nombre de tu tienda")
    try:
        whatsapp = whatsapp_digits(parse_phone(store_whatsapp_country, store_whatsapp))
    except ValueError as error:
        return redirect("/abrir-tienda", error=f"WhatsApp de la tienda: {error}")
    current = session_user(request, db)
    if current and current.role == "customer":
        return upgrade_customer(db, current, store_name, whatsapp)
    if current:
        return redirect(home_for(current))
    username = username.strip().lower()
    if not display_name.strip():
        return redirect("/abrir-tienda", error="Escribe tu nombre")
    if not valid_username(username):
        return redirect("/abrir-tienda", error="El usuario solo admite letras, números, punto o guion bajo")
    if len(password) < 8:
        return redirect("/abrir-tienda", error="La contraseña debe tener al menos 8 caracteres")
    if db.scalar(select(User).where(User.username == username)):
        return redirect("/abrir-tienda", error="El usuario ya existe")
    user = User(display_name=display_name.strip()[:160] or store_name, username=username,
                password_hash=hash_password(password), role="admin", store_name=store_name,
                store_status=STORE_PENDING, store_whatsapp=whatsapp, last_login_at=utcnow())
    db.add(user)
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    return redirect("/productos", ok=(f"¡Tu tienda {store_name} fue creada! Carga tus productos: "
                                      "se publicarán cuando la plataforma apruebe tu tienda."))


def upgrade_customer(db: Session, user: User, store_name: str, whatsapp: str):
    """El cliente pasa a ser también tienda con su misma cuenta.

    Conserva sus pedidos, favoritos, carrito y direcciones (siguen ligados a su
    usuario) y puede seguir comprando; vende cuando el dueño apruebe la tienda.
    """
    user.role = "admin"
    user.store_name = store_name
    user.store_whatsapp = whatsapp
    user.store_status = STORE_PENDING
    db.commit()
    return redirect("/productos", ok=(f"¡Solicitud enviada! Tu tienda {store_name} está en revisión. "
                                      "Ya puedes cargar tus productos y tus compras siguen en tu cuenta."))


def store_summary(db: Session) -> list[dict]:
    """Cada tienda con sus productos, ventas y la comisión que le corresponde a la plataforma."""
    stores = db.scalars(select(User).where(User.role == "admin")
                        .order_by(User.is_owner.desc(), User.created_at)).all()
    products = dict(db.execute(select(Product.owner_id, func.count(Product.id))
                               .where(Product.active.is_(True)).group_by(Product.owner_id)).all())
    sales = {row[0]: row[1:] for row in db.execute(
        select(Sale.store_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0),
               func.coalesce(func.sum(Sale.commission), 0))
        .where(Sale.status != SALE_CANCELLED).group_by(Sale.store_id)).all()}
    return [{
        "user": store,
        "products": products.get(store.id, 0),
        "count": sales.get(store.id, (0, 0, 0))[0],
        "total": money(Decimal(sales.get(store.id, (0, 0, 0))[1])),
        "commission": money(Decimal(sales.get(store.id, (0, 0, 0))[2])),
    } for store in stores]


@router.get("/tiendas", response_class=HTMLResponse)
def stores_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_owner(request, db)
    summary = store_summary(db)
    pending = [s for s in summary if s["user"].store_status == STORE_PENDING]
    others = [s for s in summary if s["user"].store_status != STORE_PENDING]
    total_commission = money(sum((s["commission"] for s in summary), Decimal("0")))
    return render(request, "stores.html", current_user=current_user, pending=pending, stores=others,
                  total_commission=total_commission, commission=business.get("commission") or "0")


STORE_ACTIONS = {
    "aprobar": (STORE_APPROVED, "aprobada: ya puede vender"),
    "suspender": (STORE_SUSPENDED, "suspendida: sus productos ya no se muestran"),
    "reactivar": (STORE_APPROVED, "reactivada"),
    "rechazar": (STORE_REJECTED, "rechazada: no podrá vender"),
}


@router.post("/tiendas/{store_id}/{action}")
def change_store_status(store_id: int, action: str, request: Request, db: Session = Depends(get_db)):
    require_owner(request, db)
    if action not in STORE_ACTIONS:
        raise HTTPException(404, "Acción no encontrada")
    store = db.scalar(select(User).where(User.id == store_id, User.role == "admin"))
    if not store:
        raise HTTPException(404, "Tienda no encontrada")
    if store.is_owner:
        return redirect("/tiendas", error="No puedes suspender la tienda principal de la plataforma")
    status, message = STORE_ACTIONS[action]
    store.store_status = status
    db.commit()
    return redirect("/tiendas", ok=f"Tienda {store.store_label} {message}")
