"""Cuentas de usuario y roles."""

from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.config import ROLE_LABELS
from app.database import get_db
from app.deps import (
    require_admin,
)
from app.models import (
    DISABLED_BY_ADMIN,
    DISABLED_INACTIVITY,
    CartItem,
    Customer,
    Favorite,
    InventoryMovement,
    Sale,
    User,
)
from app.security import hash_password
from app.timeutils import utcnow
from app.web import (
    redirect,
    render,
    valid_username,
)

router = APIRouter()

# Opciones del filtro "sin entrar hace más de N meses".
INACTIVITY_MONTHS = (3, 6, 12)
DAYS_PER_MONTH = 30


def inactivity_cutoff(months: int):
    return utcnow() - timedelta(days=months * DAYS_PER_MONTH)


def parse_months(value: str | None) -> int | None:
    try:
        months = int(value or 0)
    except ValueError:
        return None
    return months if months in INACTIVITY_MONTHS else None


def inactive_since_query(months: int):
    """Cuentas cuyo último ingreso (o su creación, si nunca entraron) es anterior al corte."""
    cutoff = inactivity_cutoff(months)
    return select(User).where(func.coalesce(User.last_login_at, User.created_at) < cutoff)


def has_history(db: Session, user: User) -> bool:
    """True si la cuenta tiene compras, ventas o movimientos que no deben perderse."""
    if user.customer and db.scalar(select(func.count(Sale.id)).where(Sale.customer_id == user.customer.id)):
        return True
    if user.role == "customer":
        return False
    name = user.display_name
    sold = db.scalar(select(func.count(Sale.id)).where(Sale.seller_name == name))
    moved = db.scalar(select(func.count(InventoryMovement.id)).where(InventoryMovement.user_name == name))
    return bool(sold or moved)


@router.get("/usuarios", response_class=HTMLResponse)
def users_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    months = parse_months(request.query_params.get("inactivos"))
    only_disabled = request.query_params.get("estado") == "desactivadas"
    query = inactive_since_query(months) if months else select(User)
    if only_disabled:
        query = query.where(User.active.is_(False))
    users = db.scalars(query.options(selectinload(User.customer))
                       .order_by(User.role, User.display_name)).all()
    deletable = {u.id for u in users if u.id != current_user.id and not has_history(db, u)}
    bulk_count = sum(1 for u in users if u.active and u.role != "admin" and u.id != current_user.id)
    return render(request, "users.html", current_user=current_user, users=users, months=months,
                  inactivity_months=INACTIVITY_MONTHS, deletable=deletable, bulk_count=bulk_count,
                  only_disabled=only_disabled, filter_query=filter_query(months, only_disabled))


@router.post("/usuarios/desactivar-inactivas")
def deactivate_inactive(request: Request, months: str = Form(...), db: Session = Depends(get_db)):
    """Desactiva de una vez las cuentas sin ingresar. No toca administradores ni la cuenta propia."""
    current_user = require_admin(request, db)
    valid_months = parse_months(months)
    if not valid_months:
        return redirect("/usuarios", error="Elige un periodo válido")
    users = db.scalars(inactive_since_query(valid_months).where(
        User.active.is_(True), User.role != "admin", User.id != current_user.id,
    )).all()
    for user in users:
        user.active = False
        user.disabled_reason = DISABLED_INACTIVITY
    db.commit()
    back = f"/usuarios?inactivos={valid_months}"
    if not users:
        return redirect(back, ok="No había cuentas inactivas para desactivar")
    return redirect(back, ok=(f"{len(users)} cuenta(s) desactivada(s). Sus pedidos y ventas se conservan; "
                              "los clientes se reactivan solos si vuelven a iniciar sesión."))


@router.post("/usuarios")
def create_user(
    request: Request, display_name: str = Form(...), username: str = Form(...),
    password: str = Form(...), role: str = Form("user"), db: Session = Depends(get_db),
):
    require_admin(request, db)
    username = username.strip().lower()
    if not valid_username(username):
        return redirect("/usuarios", error="Usuario inválido")
    if len(password) < 8:
        return redirect("/usuarios", error="La contraseña debe tener al menos 8 caracteres")
    if role not in ROLE_LABELS:
        return redirect("/usuarios", error="Rol inválido")
    if db.scalar(select(User).where(User.username == username)):
        return redirect("/usuarios", error="El usuario ya existe")
    user = User(display_name=display_name.strip(), username=username,
                password_hash=hash_password(password), role=role)
    db.add(user)
    db.flush()
    if role == "customer":
        db.add(Customer(name=user.display_name, user_id=user.id))
    db.commit()
    return redirect("/usuarios", ok="Usuario creado")


@router.post("/usuarios/{user_id}/estado")
def toggle_user(user_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Usuario no encontrado")
    back = safe_back(request)
    if user.id == current_user.id:
        return redirect(back, error="No puedes desactivar tu propia cuenta")
    user.active = not user.active
    user.disabled_reason = None if user.active else DISABLED_BY_ADMIN
    db.commit()
    state = "reactivada" if user.active else "desactivada"
    return redirect(back, ok=f"Cuenta de {user.display_name} {state}")


@router.post("/usuarios/{user_id}/clave")
def reset_user_password(
    user_id: int, request: Request, password: str = Form(...), db: Session = Depends(get_db),
):
    require_admin(request, db)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Usuario no encontrado")
    if len(password) < 8:
        return redirect("/usuarios", error="La contraseña debe tener al menos 8 caracteres")
    user.password_hash = hash_password(password)
    db.commit()
    return redirect("/usuarios", ok=f"Contraseña de {user.display_name} actualizada")


@router.post("/usuarios/{user_id}/eliminar")
def delete_user(user_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Usuario no encontrado")
    back = safe_back(request)
    if user.id == current_user.id:
        return redirect(back, error="No puedes eliminar tu propia cuenta")
    if has_history(db, user):
        return redirect(back, error=(f"{user.display_name} tiene pedidos o ventas registrados: "
                                     "desactívala en lugar de eliminarla para no perder el historial"))
    if user.customer:
        db.delete(user.customer)  # Ficha sin compras: no hay historial que conservar.
    db.execute(delete(Favorite).where(Favorite.user_id == user.id))
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))
    db.delete(user)
    db.commit()
    return redirect(back, ok="Cuenta eliminada")


def filter_query(months: int | None, only_disabled: bool) -> str:
    params = {}
    if months:
        params["inactivos"] = months
    if only_disabled:
        params["estado"] = "desactivadas"
    return urlencode(params)


def safe_back(request: Request) -> str:
    """Vuelve a la lista de usuarios conservando el filtro activo."""
    query = filter_query(parse_months(request.query_params.get("inactivos")),
                         request.query_params.get("estado") == "desactivadas")
    return f"/usuarios?{query}" if query else "/usuarios"
