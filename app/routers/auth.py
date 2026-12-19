"""Acceso: inicio de sesión, registro de clientes y datos de la cuenta."""
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.business import business
from app.database import get_db
from app.deps import (
    customer_profile,
    home_for,
    login_redirect,
    session_user,
)
from app.geo import parse_phone, whatsapp_digits
from app.models import (
    Customer,
    User,
)
from app.security import hash_password, verify_password
from app.timeutils import utcnow
from app.web import (
    clean,
    redirect,
    render,
    safe_next,
    valid_username,
)

router = APIRouter()



def inactive_account_message() -> str:
    contact = business.get("whatsapp") or business.get("phone")
    message = "Tu cuenta está desactivada. Comunícate con la tienda y la reactivaremos"
    return f"{message} ({contact})." if contact else f"{message}."

@router.get("/admin")
@router.get("/cliente")
def legacy_access():
    """Enlaces antiguos de acceso por perfil: ahora hay un solo inicio de sesión."""
    return RedirectResponse("/login", status_code=303)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if user:
        return RedirectResponse(home_for(user), status_code=303)
    return render(request, "login.html", next=safe_next(request.query_params.get("next")))


@router.post("/login")
def login(
    request: Request, username: str = Form(...), password: str = Form(...),
    next: str | None = Form(None), db: Session = Depends(get_db),
):
    """Clientes, vendedores y administradores ingresan por aquí; el rol decide su área."""
    next_url = safe_next(next)
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    back = "/login" + (f"?next={quote(next_url)}" if next_url else "")
    if not user or not verify_password(password, user.password_hash):
        return redirect(back, error="Usuario o contraseña incorrectos")
    if not user.active:
        if not user.reactivates_on_login:
            return redirect(back, error=inactive_account_message())
        user.active = True  # Cliente que vuelve: se reactiva solo.
        user.disabled_reason = None
    user.last_login_at = utcnow()
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse(next_url or home_for(user), status_code=303)


@router.get("/registro", response_class=HTMLResponse)
def customer_register_page(request: Request):
    return render(request, "customer_register.html", next=safe_next(request.query_params.get("next")))


@router.post("/registro")
def customer_register(
    request: Request, display_name: str = Form(...), username: str = Form(...), password: str = Form(...),
    phone: str | None = Form(None), phone_country: str | None = Form(None),
    next: str | None = Form(None), db: Session = Depends(get_db),
):
    username = username.strip().lower()
    try:
        phone_value = parse_phone(phone_country, phone) if clean(phone) else None
    except ValueError as error:
        return redirect("/registro", error=str(error))
    if not valid_username(username):
        return redirect("/registro", error="El usuario solo admite letras, números, punto o guion bajo")
    if len(password) < 8:
        return redirect("/registro", error="La contraseña debe tener al menos 8 caracteres")
    if db.scalar(select(User).where(User.username == username)):
        return redirect("/registro", error="El usuario ya existe")
    user = User(display_name=display_name.strip(), username=username,
                password_hash=hash_password(password), role="customer", last_login_at=utcnow())
    db.add(user)
    db.flush()
    db.add(Customer(name=user.display_name, phone=phone_value, user_id=user.id))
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
    address: str | None = Form(None), store_name: str | None = Form(None),
    store_whatsapp: str | None = Form(None), store_whatsapp_country: str | None = Form(None),
    phone_country: str | None = Form(None), db: Session = Depends(get_db),
):
    user = session_user(request, db)
    if not user:
        return login_redirect()
    user.display_name = display_name.strip()[:160] or user.display_name
    if user.role == "admin":
        whatsapp = None
        if clean(store_whatsapp):
            try:
                whatsapp = whatsapp_digits(parse_phone(store_whatsapp_country, store_whatsapp))
            except ValueError as error:
                return redirect("/cuenta", error=f"WhatsApp de la tienda: {error}")
        user.store_name = (clean(store_name) or "")[:120] or user.store_name
        user.store_whatsapp = whatsapp
    if user.role == "customer":
        customer = customer_profile(db, user)
        customer.name = user.display_name
        try:
            customer.phone = parse_phone(phone_country, phone) if clean(phone) else None
        except ValueError as error:
            return redirect("/cuenta", error=str(error))
        customer.email = clean(email)
        customer.document = clean(document)
        if address is not None:
            customer.address = clean(address)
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
