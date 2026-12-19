"""Punto de entrada: crea la aplicación FastAPI y registra los módulos."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from starlette.middleware.sessions import SessionMiddleware

from app.business import business
from app.config import IS_VERCEL, SECRET_KEY
from app.database import SessionLocal, init_db
from app.deps import Redirect
from app.models import STORE_APPROVED, Customer, Product, Sale, User
from app.routers import (
    addresses,
    auth,
    courier,
    customers,
    dashboard,
    products,
    pwa,
    reports,
    sales,
    settings,
    store,
    stores,
    users,
)
from app.security import get_admin_reset_password, get_initial_admin, hash_password
from app.web import BASE_DIR, render

logger = logging.getLogger(__name__)
MIN_PASSWORD_LENGTH = 8


def create_initial_admin() -> None:
    username, display_name, password = get_initial_admin()
    with SessionLocal() as db:
        if not db.scalar(select(User).where(User.username == username)):
            db.add(User(username=username, display_name=display_name,
                        password_hash=hash_password(password), role="admin"))
            db.commit()


def setup_marketplace() -> None:
    """Prepara el modo marketplace (cada admin es una tienda) sin perder datos anteriores.

    El admin inicial es el dueño de la plataforma. Lo que se creó antes de separar
    tiendas (productos, ventas, clientes de caja y vendedores) pasa a su tienda, y
    los admins que ya existían quedan aprobados.
    """
    username, _, _ = get_initial_admin()
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.is_owner.is_(True), User.role == "admin"))
        if owner is None:
            owner = db.scalar(select(User).where(User.username == username, User.role == "admin"))
        if owner is None:
            owner = db.scalar(select(User).where(User.role == "admin").order_by(User.id))
        if owner is None:
            return
        owner.is_owner = True
        owner.store_status = STORE_APPROVED
        db.execute(update(User).where(User.role == "admin", User.store_status.is_(None))
                   .values(store_status=STORE_APPROVED))
        db.execute(update(User).where(User.role == "user", User.store_id.is_(None))
                   .values(store_id=owner.id))
        db.execute(update(Product).where(Product.owner_id.is_(None)).values(owner_id=owner.id))
        db.execute(update(Sale).where(Sale.store_id.is_(None)).values(store_id=owner.id))
        db.execute(update(Customer).where(Customer.store_id.is_(None), Customer.user_id.is_(None))
                   .values(store_id=owner.id))
        db.commit()


def reset_admin_password() -> None:
    """Si existe ADMIN_RESET_PASSWORD, restablece la contraseña del admin al arrancar.

    Sirve para recuperar el acceso cuando se olvidó la contraseña. También reactiva
    la cuenta. Mientras la variable exista, se aplica en cada arranque, por eso
    debe borrarse en cuanto se recupere el acceso.
    """
    new_password = get_admin_reset_password()
    if not new_password:
        return
    if len(new_password) < MIN_PASSWORD_LENGTH:
        logger.warning("ADMIN_RESET_PASSWORD ignorada: debe tener al menos %s caracteres.",
                       MIN_PASSWORD_LENGTH)
        return
    username, _, _ = get_initial_admin()
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.username == username))
        if admin is None:
            return
        admin.password_hash = hash_password(new_password)
        admin.role = "admin"
        admin.active = True
        db.commit()
    logger.warning("Contraseña del admin '%s' restablecida con ADMIN_RESET_PASSWORD. "
                   "Borra esa variable en Vercel.", username)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    create_initial_admin()
    reset_admin_password()
    setup_marketplace()
    business.invalidate()
    yield


app = FastAPI(title="Sistema de Ventas", version="2.0.0", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, same_site="lax", https_only=IS_VERCEL)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    """Evita que el navegador muestre archivos viejos después de publicar.

    Los estáticos llevan ``?v=<versión>`` en la URL, así que se pueden guardar
    un año: al publicar cambia la URL y el navegador baja la versión nueva.
    Sin ``v`` se revalidan siempre. Las páginas HTML nunca se guardan.
    """
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if request.query_params.get("v") else "no-cache"
        )
    elif response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-store"
    return response

for module in (addresses, auth, courier, dashboard, products, pwa, customers, users, sales, reports, store, stores, settings):
    app.include_router(module.router)


@app.exception_handler(Redirect)
async def redirect_handler(_: Request, exc: Redirect):
    return exc.response


@app.exception_handler(404)
async def not_found(request: Request, exc):
    detail = getattr(exc, "detail", None) or "Página no encontrada"
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": detail}, status_code=404)
    response = render(request, "error.html", code=404, message=detail)
    response.status_code = 404
    return response


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return RedirectResponse("/static/favicon.svg", status_code=301)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
