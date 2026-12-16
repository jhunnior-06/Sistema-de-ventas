"""Acceso: inicio de sesión, registro de clientes y datos de la cuenta."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import STAFF_ROLES
from app.database import get_db
from app.deps import (
    customer_profile,
    home_for,
    login_redirect,
    session_user,
)
from app.models import (
    Customer,
    User,
)
from app.security import hash_password, verify_password
from app.web import (
    clean,
    redirect,
    render,
    safe_next,
    valid_username,
)

router = APIRouter()

@router.get("/admin", response_class=HTMLResponse)
def admin_access(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if user:
        return RedirectResponse(home_for(user), status_code=303)
    return render(request, "access.html", area="admin")


@router.get("/cliente", response_class=HTMLResponse)
def customer_access(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if user:
        return RedirectResponse(home_for(user), status_code=303)
    return render(request, "access.html", area="customer")


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if user:
        return RedirectResponse(home_for(user), status_code=303)
    area = request.query_params.get("area", "admin")
    return render(request, "login.html", area="customer" if area == "customer" else "admin",
                  next=safe_next(request.query_params.get("next")))


@router.post("/login")
def login(
    request: Request, username: str = Form(...), password: str = Form(...),
    area: str | None = Form(None), next: str | None = Form(None), db: Session = Depends(get_db),
):
    area = "customer" if area == "customer" else "admin"
    next_url = safe_next(next)
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if not user or not user.active or not verify_password(password, user.password_hash):
        back = f"/login?area={area}" + (f"&next={quote(next_url)}" if next_url else "")
        return redirect(back, error="Usuario o contraseña incorrectos")
    if area == "admin" and user.role not in STAFF_ROLES:
        return redirect("/login?area=admin", error="Esta cuenta es de cliente. Usa el acceso de clientes.")
    if area == "customer" and user.role != "customer":
        return redirect("/login?area=customer", error="Usa el acceso de administrador.")
    request.session.clear()
    request.session["user_id"] = user.id
    if next_url and user.role == "customer":
        return RedirectResponse(next_url, status_code=303)
    return RedirectResponse(home_for(user), status_code=303)


@router.get("/registro", response_class=HTMLResponse)
def customer_register_page(request: Request):
    return render(request, "customer_register.html", next=safe_next(request.query_params.get("next")))


@router.post("/registro")
def customer_register(
    request: Request, display_name: str = Form(...), username: str = Form(...), password: str = Form(...),
    phone: str | None = Form(None), next: str | None = Form(None), db: Session = Depends(get_db),
):
    username = username.strip().lower()
    if not valid_username(username):
        return redirect("/registro", error="El usuario solo admite letras, números, punto o guion bajo")
    if len(password) < 8:
        return redirect("/registro", error="La contraseña debe tener al menos 8 caracteres")
    if db.scalar(select(User).where(User.username == username)):
        return redirect("/registro", error="El usuario ya existe")
    user = User(display_name=display_name.strip(), username=username,
                password_hash=hash_password(password), role="customer")
    db.add(user)
    db.flush()
    db.add(Customer(name=user.display_name, phone=clean(phone), user_id=user.id))
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    return redirect(safe_next(next) or "/tienda", ok=f"¡Bienvenido, {user.display_name}! Tu cuenta está lista.")


@router.post("/salir")
def logout(request: Request):
    request.session.clear()
    return login_redirect()


@router.get("/cuenta", response_class=HTMLResponse)
def account_page(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if not user:
        return login_redirect()
    customer = customer_profile(db, user) if user.role == "customer" else None
    template = "customer_account.html" if user.role == "customer" else "account.html"
    return render(request, template, current_user=user, customer=customer)


@router.post("/cuenta/datos")
def account_update(
    request: Request, display_name: str = Form(...), phone: str | None = Form(None),
    email: str | None = Form(None), document: str | None = Form(None),
    address: str | None = Form(None), db: Session = Depends(get_db),
):
    user = session_user(request, db)
    if not user:
        return login_redirect()
    user.display_name = display_name.strip()[:160] or user.display_name
    if user.role == "customer":
        customer = customer_profile(db, user)
        customer.name = user.display_name
        customer.phone, customer.email = clean(phone), clean(email)
        customer.document, customer.address = clean(document), clean(address)
    db.commit()
    return redirect("/cuenta", ok="Datos actualizados")


@router.post("/cuenta/clave")
def account_password(
    request: Request, current_password: str = Form(...), new_password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = session_user(request, db)
    if not user:
        return login_redirect()
    if not verify_password(current_password, user.password_hash):
        return redirect("/cuenta", error="La contraseña actual no es correcta")
    if len(new_password) < 8:
        return redirect("/cuenta", error="La nueva contraseña debe tener al menos 8 caracteres")
    user.password_hash = hash_password(new_password)
    db.commit()
    return redirect("/cuenta", ok="Contraseña actualizada")
