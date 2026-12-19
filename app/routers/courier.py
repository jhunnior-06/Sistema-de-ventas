"""Rastreo en vivo del motorizado.

Al marcar un pedido "En camino" con motorizado, la tienda recibe un enlace secreto
para el motorizado. Desde su celular, esa página comparte su ubicación (GPS del
navegador) y el cliente la ve en Google Maps dentro de su seguimiento. El enlace
deja de funcionar cuando el pedido se entrega o se anula.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import customer_profile, session_user, store_of
from app.models import SALE_SHIPPED, Sale
from app.timeutils import utcnow
from app.web import render

router = APIRouter()


class CourierPosition(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


def courier_sale(db: Session, token: str) -> Sale:
    sale = db.scalar(select(Sale).where(Sale.courier_token == token)) if token else None
    if not sale:
        raise HTTPException(404, "Enlace de reparto no válido")
    return sale


@router.get("/reparto/{token}", response_class=HTMLResponse)
def courier_page(token: str, request: Request, db: Session = Depends(get_db)):
    sale = courier_sale(db, token)
    return render(request, "courier.html", sale=sale, token=token)


@router.post("/api/reparto/{token}/ubicacion")
def courier_update(token: str, position: CourierPosition, db: Session = Depends(get_db)):
    sale = courier_sale(db, token)
    if sale.status != SALE_SHIPPED:
        raise HTTPException(409, "Este pedido ya no está en camino.")
    sale.courier_lat, sale.courier_lng = position.lat, position.lng
    sale.courier_seen_at = utcnow()
    db.commit()
    return {"ok": True}


@router.get("/api/pedidos/{sale_id}/ubicacion")
def courier_position(sale_id: int, request: Request, db: Session = Depends(get_db)):
    """Última ubicación del motorizado: la ven el cliente del pedido y su tienda."""
    user = session_user(request, db)
    sale = db.get(Sale, sale_id)
    if not user or not sale:
        raise HTTPException(404, "Pedido no encontrado")
    if user.role == "customer":
        allowed = sale.customer_id == customer_profile(db, user).id
    else:
        allowed = sale.store_id is not None and sale.store_id == store_of(user)
    if not allowed:
        raise HTTPException(404, "Pedido no encontrado")
    has_position = sale.live_tracking and sale.courier_lat is not None
    return {
        "live": sale.live_tracking,
        "lat": sale.courier_lat if has_position else None,
        "lng": sale.courier_lng if has_position else None,
        "updated_at": sale.courier_seen_at.isoformat() + "Z" if has_position and sale.courier_seen_at else None,
    }
