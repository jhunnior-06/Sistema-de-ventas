"""Sesión del usuario y control de acceso por rol."""
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import ColumnElement, select, true
from sqlalchemy.orm import Session, selectinload

from app.config import STAFF_ROLES
from app.models import Customer, Product, Sale, User


def session_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    user = db.get(User, user_id)
    if not user or not user.active:
        request.session.clear()
        return None
    return user


def login_redirect(next_path: str | None = None) -> RedirectResponse:
    """Un solo inicio de sesión para todos: el rol de la cuenta decide a dónde entra."""
    target = "/login"
    if next_path and next_path not in ("/", "/login"):
        target += f"?next={quote(next_path)}"
    return RedirectResponse(target, status_code=303)


def access_area_for_host(request: Request) -> str | None:
    hostname = (request.url.hostname or "").lower()
    if hostname.startswith("admin."):
        return "admin"
    if hostname.startswith("tienda."):
        return "customer"
    return None


def home_for(user: User) -> str:
    if user.role == "customer":
        return "/tienda"
    return "/" if user.role == "admin" else "/ventas"


class Redirect(Exception):
    """Se lanza desde las dependencias para redirigir (manejado en app.main)."""

    def __init__(self, response: RedirectResponse):
        self.response = response


def require_admin(request: Request, db: Session) -> User:
    user = session_user(request, db)
    if not user:
        raise Redirect(login_redirect(request.url.path))
    if user.role != "admin":
        raise Redirect(RedirectResponse(home_for(user), status_code=303))
    return user


def require_staff(request: Request, db: Session) -> User:
    user = session_user(request, db)
    if not user:
        raise Redirect(login_redirect(request.url.path))
    if user.role not in STAFF_ROLES:
        raise Redirect(RedirectResponse(home_for(user), status_code=303))
    return user


def require_customer(request: Request, db: Session) -> User:
    user = session_user(request, db)
    if not user:
        raise Redirect(login_redirect(request.url.path))
    if user.role != "customer":
        raise Redirect(RedirectResponse(home_for(user), status_code=303))
    return user


def api_staff(request: Request, db: Session) -> User:
    user = session_user(request, db)
    if not user:
        raise HTTPException(401, "Inicia sesión para continuar.")
    if user.role not in STAFF_ROLES:
        raise HTTPException(403, "Los clientes no pueden registrar ventas.")
    return user


def products_visible_to(user: User) -> ColumnElement[bool]:
    """Cada admin es una tienda aparte: en el panel solo ve sus propios productos.
    Los vendedores de caja (rol user) siguen viendo todo el catálogo."""
    if user.role == "admin":
        return Product.owner_id == user.id
    return true()


def customer_profile(db: Session, user: User) -> Customer:
    """Ficha de cliente vinculada a la cuenta web (se crea si no existe)."""
    customer = db.scalar(select(Customer).where(Customer.user_id == user.id))
    if not customer:
        customer = Customer(name=user.display_name, user_id=user.id)
        db.add(customer)
        db.commit()
        db.refresh(customer)
    return customer


def get_sale(db: Session, sale_id: int) -> Sale:
    sale = db.scalar(select(Sale).options(selectinload(Sale.items), selectinload(Sale.customer))
                     .where(Sale.id == sale_id))
    if not sale:
        raise HTTPException(404, "Venta no encontrada")
    return sale
