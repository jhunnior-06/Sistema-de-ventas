"""Panel principal del administrador."""
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import (
    access_area_for_host,
    customers_visible_to,
    home_for,
    login_redirect,
    products_visible_to,
    session_user,
)
from app.models import (
    CHANNEL_WEB,
    ORDER_FLOW,
    Customer,
    Product,
    Sale,
)
from app.routers.store import store_page
from app.services import (
    build_report,
    money,
    sales_in_range,
)
from app.timeutils import local_today
from app.web import (
    render,
)

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    current_user = session_user(request, db)
    if not current_user:
        if access_area_for_host(request) == "admin":
            return login_redirect()
        return store_page(request, db)
    if current_user.role != "admin":
        return RedirectResponse(home_for(current_user), status_code=303)

    today = local_today()
    month_start = today.replace(day=1)
    store_id = current_user.id  # Cada admin ve el resumen de su propia tienda.
    week = build_report(db, today - timedelta(days=6), today, store_id)
    month = build_report(db, month_start, today, store_id)
    today_sales = sales_in_range(db, today, today, store_id=store_id)
    yesterday_sales = sales_in_range(db, today - timedelta(days=1), today - timedelta(days=1),
                                     store_id=store_id)
    today_total = sum((Decimal(s.total) for s in today_sales), Decimal("0"))
    yesterday_total = sum((Decimal(s.total) for s in yesterday_sales), Decimal("0"))
    change = None
    if yesterday_total:
        change = round(float((today_total - yesterday_total) / yesterday_total * 100))

    mine = products_visible_to(current_user)
    low_stock = db.scalars(
        select(Product).where(mine, Product.active.is_(True), Product.stock <= Product.min_stock)
        .order_by(Product.stock).limit(6)
    ).all()
    low_stock_count = db.scalar(select(func.count(Product.id)).where(
        mine, Product.active.is_(True), Product.stock <= Product.min_stock))
    pending_orders = db.scalar(select(func.count(Sale.id)).where(
        Sale.store_id == store_id, Sale.channel == CHANNEL_WEB, Sale.status.in_(ORDER_FLOW[:-1])))
    product_count = db.scalar(select(func.count(Product.id)).where(mine, Product.active.is_(True)))
    customer_count = db.scalar(select(func.count(Customer.id)).where(customers_visible_to(current_user)))
    recent_sales = db.scalars(select(Sale).where(Sale.store_id == store_id)
                              .order_by(Sale.created_at.desc()).limit(8)).all()
    week_max = max((d["total"] for d in week["by_day"]), default=Decimal("0")) or Decimal("1")
    return render(
        request, "dashboard.html", current_user=current_user,
        today_total=money(today_total), today_count=len(today_sales), change=change,
        month=month, week=week, week_max=week_max, low_stock=low_stock,
        low_stock_count=low_stock_count, pending_orders=pending_orders,
        product_count=product_count, customer_count=customer_count, recent_sales=recent_sales,
    )
