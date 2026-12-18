"""Configuración del negocio: nombre y datos de contacto que ve el cliente."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.business import business, normalize_whatsapp, save_settings
from app.database import get_db
from app.deps import require_admin
from app.web import clean, redirect, render

router = APIRouter()

MIN_WHATSAPP_DIGITS = 8


@router.get("/configuracion", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    business.invalidate()  # Mostrar siempre lo último guardado.
    return render(request, "settings.html", current_user=current_user)


@router.post("/configuracion")
def save_business_settings(
    request: Request,
    name: str = Form(...),
    ruc: str = Form(""),
    address: str = Form(""),
    phone: str = Form(""),
    whatsapp: str = Form(""),
    db: Session = Depends(get_db),
):
    require_admin(request, db)
    name = (name or "").strip()
    if not name:
        return redirect("/configuracion", error="El nombre del negocio es obligatorio.")
    whatsapp_number = normalize_whatsapp(whatsapp)
    if whatsapp_number and len(whatsapp_number) < MIN_WHATSAPP_DIGITS:
        return redirect("/configuracion", error="El número de WhatsApp no es válido.")
    save_settings(db, {
        "name": name[:120],
        "ruc": (clean(ruc) or "")[:20],
        "address": (clean(address) or "")[:255],
        "phone": (clean(phone) or "")[:30],
        "whatsapp": whatsapp_number,
    })
    return redirect("/configuracion", ok="Datos del negocio guardados.")
