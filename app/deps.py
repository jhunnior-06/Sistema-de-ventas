"""Sesión del usuario y control de acceso por rol."""
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import ColumnElement, false, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import STAFF_ROLES
from app.models import STORE_APPROVED, Customer, Product, Sale, User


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
    """Cuenta que compra: cliente o tienda (una tienda también puede comprar a otras)."""
    user = session_user(request, db)
    if not user:
        raise Redirect(login_redirect(request.url.path))
    if not user.can_shop:
        raise Redirect(RedirectResponse(home_for(user), status_code=303))
    return user


def api_staff(request: Request, db: Session) -> User:
    user = session_user(request, db)
    if not user:
        raise HTTPException(401, "Inicia sesión para continuar.")
    if user.role not in STAFF_ROLES:
        raise HTTPException(403, "Los clientes no pueden registrar ventas.")
    return user


def require_owner(request: Request, db: Session) -> User:
    """Dueño de la plataforma: aprueba y suspende tiendas y configura el negocio."""
    user = require_admin(request, db)
    if not user.is_owner:
        raise Redirect(RedirectResponse("/", status_code=303))
    return user


# ---------------------------------------------------------------- marketplace
# Cada admin es una tienda aparte (como un vendedor de AliExpress): en el panel
# solo ve sus productos, ventas, pedidos, reportes, clientes y vendedores.

def store_of(user: User) -> int | None:
    """Tienda con la que trabaja la cuenta: el propio admin o el admin del vendedor."""
    if user.role == "admin":
        return user.id
    if user.role == "user":
        return user.store_id
    return None


def products_visible_to(user: User) -> ColumnElement[bool]:
    store_id = store_of(user)
    return Product.owner_id == store_id if store_id is not None else false()


def approved_stores():
    """Subconsulta con las tiendas que pueden vender (aprobadas y con cuenta activa)."""
    return select(User.id).where(User.role == "admin", User.active.is_(True),
                                 or_(User.store_status.is_(None), User.store_status == STORE_APPROVED))


def public_products() -> ColumnElement[bool]:
    """Productos que ve el público: visibles y de una tienda aprobada."""
    return Product.active.is_(True) & Product.owner_id.in_(approved_stores())


def store_selling_user(user: User, db: Session) -> User | None:
    """Admin dueño de la tienda con la que trabaja la cuenta."""
    store_id = store_of(user)
    if store_id is None:
        return None
    return user if store_id == user.id else db.get(User, store_id)


def customers_visible_to(user: User) -> ColumnElement[bool]:
    """Clientes que registró la tienda o que le compraron (cuentas web incluidas)."""
    store_id = store_of(user)
    if store_id is None:
        return false()
    bought = select(Sale.customer_id).where(Sale.store_id == store_id, Sale.customer_id.is_not(None))
    return or_(Customer.store_id == store_id, Customer.id.in_(bought))


def store_sale(db: Session, sale_id: int, user: User) -> Sale:
    """Venta o pedido de la tienda de la cuenta; los de otra tienda no existen para ella."""
    sale = get_sale(db, sale_id)
    if sale.store_id is None or sale.store_id != store_of(user):
        raise HTTPException(404, "Venta no encontrada")
    return sale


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
