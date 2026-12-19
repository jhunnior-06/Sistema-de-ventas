"""Punto de venta, historial, pedidos web y comprobantes."""
import math
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import PAGE_SIZE
from app.database import get_db
from app.deps import (
    api_staff,
    customer_profile,
    customers_visible_to,
    get_sale,
    login_redirect,
    products_visible_to,
    require_admin,
    require_staff,
    session_user,
    store_of,
    store_sale,
    store_selling_user,
)
from app.models import (
    CHANNEL_STORE,
    CHANNEL_WEB,
    ORDER_FLOW,
    ORDER_STEP_LABELS,
    PAYMENT_METHODS,
    SALE_CANCELLED,
    SALE_STATUSES,
    Customer,
    Product,
    Sale,
)
from app.schemas import SaleCreate
from app.services import (
    advance_order,
    cancel_sale,
    create_sale,
)
from app.timeutils import local_day_start_utc, local_today, parse_date
from app.web import (
    redirect,
    render,
)

router = APIRouter()

@router.get("/ventas", response_class=HTMLResponse)
def sales_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_staff(request, db)
    products = db.scalars(select(Product).where(Product.active.is_(True), Product.stock > 0,
                                                products_visible_to(current_user))
                          .order_by(Product.name)).all()
    customers = db.scalars(select(Customer).where(customers_visible_to(current_user))
                           .order_by(Customer.name)).all()
    return render(request, "sales.html", current_user=current_user, products=products,
                  customers=customers)


@router.post("/api/ventas")
def register_sale(request: Request, payload: SaleCreate, db: Session = Depends(get_db)):
    current_user = api_staff(request, db)
    if payload.payment_method not in PAYMENT_METHODS:
        raise HTTPException(400, "Método de pago inválido.")
    store = store_selling_user(current_user, db)
    if store is None:
        raise HTTPException(403, "Tu cuenta no está asignada a ninguna tienda.")
    if not store.store_can_sell:
        raise HTTPException(403, "Tu tienda todavía no está aprobada para vender.")
    ids = {line.product_id for line in payload.items}
    allowed = set(db.scalars(select(Product.id).where(Product.id.in_(ids),
                                                     products_visible_to(current_user))).all())
    if ids - allowed:
        raise HTTPException(403, "Solo puedes vender productos de tu propia tienda.")
    if payload.customer_id and not db.scalar(select(Customer.id).where(
            Customer.id == payload.customer_id, customers_visible_to(current_user))):
        raise HTTPException(400, "El cliente seleccionado no existe.")
    try:
        sale = create_sale(db, payload, current_user.display_name, store_id=store.id)
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"message": "Venta registrada correctamente", "id": sale.id,
            "invoice_number": sale.invoice_number, "total": float(sale.total)}


@router.get("/api/productos")
def product_api(request: Request, db: Session = Depends(get_db)):
    current_user = api_staff(request, db)
    products = db.scalars(select(Product).where(Product.active.is_(True), Product.stock > 0,
                                                products_visible_to(current_user))
                          .order_by(Product.name)).all()
    return [{"id": p.id, "code": p.code, "name": p.name, "category": p.category,
             "sale_price": float(p.sale_price), "stock": p.stock} for p in products]


@router.get("/api/ventas-recientes")
def recent_sales_api(request: Request, db: Session = Depends(get_db)):
    current_user = api_staff(request, db)
    if current_user.role != "admin":
        raise HTTPException(403, "Solo el administrador puede consultar el historial.")
    sales = db.scalars(select(Sale).options(selectinload(Sale.items))
                       .where(Sale.store_id == current_user.id)
                       .order_by(Sale.created_at.desc()).limit(30)).all()
    return [{
        "id": sale.id, "invoice_number": sale.invoice_number, "customer_name": sale.customer_name,
        "seller_name": sale.seller_name, "payment_method": sale.payment_method,
        "status": sale.status, "channel": sale.channel,
        "total": float(sale.total), "created_at": sale.created_at.isoformat(),
        "items": [{"product": item.product_name, "quantity": item.quantity} for item in sale.items],
    } for sale in sales]


# ---------------------------------------------------------------- historial y pedidos

def sales_query(request: Request, user):
    params = request.query_params
    today = local_today()
    start = parse_date(params.get("desde"), today - timedelta(days=29))
    end = parse_date(params.get("hasta"), today)
    status = params.get("estado") or ""
    channel = params.get("canal") or ""
    q = (params.get("q") or "").strip()
    query = select(Sale).where(
        Sale.store_id == store_of(user),
        Sale.created_at >= local_day_start_utc(start),
        Sale.created_at < local_day_start_utc(end + timedelta(days=1)),
    )
    if status in SALE_STATUSES:
        query = query.where(Sale.status == status)
    if channel in {CHANNEL_STORE, CHANNEL_WEB}:
        query = query.where(Sale.channel == channel)
    if q:
        like = f"%{q}%"
        query = query.where(or_(Sale.invoice_number.ilike(like), Sale.customer_name.ilike(like),
                                Sale.seller_name.ilike(like)))
    filters = {"desde": start.isoformat(), "hasta": end.isoformat(), "estado": status,
               "canal": channel, "q": q}
    return query, filters


@router.get("/historial", response_class=HTMLResponse)
def history_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_staff(request, db)
    query, filters = sales_query(request, current_user)
    total_count = db.scalar(select(func.count()).select_from(query.subquery()))
    valid = query.where(Sale.status != SALE_CANCELLED).subquery()
    total_amount = db.scalar(select(func.coalesce(func.sum(valid.c.total), 0)))
    pages = max(1, math.ceil(total_count / PAGE_SIZE))
    try:
        page = min(max(1, int(request.query_params.get("pagina", 1))), pages)
    except ValueError:
        page = 1
    sales = db.scalars(query.order_by(Sale.created_at.desc())
                       .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
    base_qs = urlencode({k: v for k, v in filters.items() if v})
    return render(request, "history.html", current_user=current_user, sales=sales,
                  filters=filters, page=page, pages=pages, total_count=total_count,
                  total_amount=total_amount, base_qs=base_qs)


@router.get("/pedidos", response_class=HTMLResponse)
def orders_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_staff(request, db)
    orders = db.scalars(
        select(Sale).options(selectinload(Sale.items))
        .where(Sale.store_id == store_of(current_user), Sale.channel == CHANNEL_WEB,
               Sale.status.in_(ORDER_FLOW[:-1]))
        .order_by(Sale.created_at)
    ).all()
    columns = {status: [o for o in orders if o.status == status] for status in ORDER_FLOW[:-1]}
    return render(request, "orders.html", current_user=current_user, columns=columns)


@router.get("/historial/{sale_id}", response_class=HTMLResponse)
def sale_detail(sale_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_staff(request, db)
    sale = store_sale(db, sale_id, current_user)
    return render(request, "sale_detail.html", current_user=current_user, sale=sale)


@router.post("/historial/{sale_id}/anular")
def cancel_sale_route(
    sale_id: int, request: Request, reason: str | None = Form(None), db: Session = Depends(get_db),
):
    current_user = require_admin(request, db)
    sale = store_sale(db, sale_id, current_user)
    try:
        cancel_sale(db, sale, current_user.display_name, reason)
    except ValueError as error:
        return redirect(f"/historial/{sale_id}", error=str(error))
    return redirect(f"/historial/{sale_id}", ok="Venta anulada y stock devuelto al inventario")


@router.post("/historial/{sale_id}/avanzar")
def advance_order_route(
    sale_id: int, request: Request, payment_method: str | None = Form(None),
    carrier: str | None = Form(None), tracking_number: str | None = Form(None),
    tracking_url: str | None = Form(None), db: Session = Depends(get_db),
):
    current_user = require_staff(request, db)
    sale = store_sale(db, sale_id, current_user)
    method = payment_method if payment_method in PAYMENT_METHODS else None
    try:
        advance_order(db, sale, method, carrier=carrier, tracking_number=tracking_number,
                      tracking_url=tracking_url)
    except ValueError as error:
        return redirect(f"/historial/{sale_id}", error=str(error))
    return redirect(f"/historial/{sale_id}", ok=f"Pedido actualizado: {ORDER_STEP_LABELS[sale.status]}")


@router.get("/comprobante/{sale_id}", response_class=HTMLResponse)
def receipt(sale_id: int, request: Request, db: Session = Depends(get_db)):
    user = session_user(request, db)
    if not user:
        return login_redirect()
    if user.role == "customer":
        sale = get_sale(db, sale_id)
        customer = customer_profile(db, user)
        if sale.customer_id != customer.id:
            raise HTTPException(404, "Comprobante no encontrado")
    else:
        sale = store_sale(db, sale_id, user)
    return render(request, "receipt.html", current_user=user, sale=sale)
