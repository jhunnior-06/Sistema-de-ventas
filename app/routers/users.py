"""Cuentas de usuario y roles."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import ROLE_LABELS
from app.database import get_db
from app.deps import (
    require_admin,
)
from app.models import (
    Customer,
    User,
)
from app.security import hash_password
from app.web import (
    redirect,
    render,
    valid_username,
)

router = APIRouter()

@router.get("/usuarios", response_class=HTMLResponse)
def users_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    users = db.scalars(select(User).order_by(User.role, User.display_name)).all()
    return render(request, "users.html", current_user=current_user, users=users)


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
    if user.id == current_user.id:
        return redirect("/usuarios", error="No puedes desactivar tu propia cuenta")
    user.active = not user.active
    db.commit()
    return redirect("/usuarios", ok="Estado actualizado")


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
    if user.id == current_user.id:
        return redirect("/usuarios", error="No puedes eliminar tu propia cuenta")
    if user.customer:
        user.customer.user_id = None  # Conserva la ficha y su historial.
    db.delete(user)
    db.commit()
    return redirect("/usuarios", ok="Cuenta eliminada")
