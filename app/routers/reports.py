"""Reportes de ventas y exportación a CSV."""
import csv
import io
from datetime import timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import (
    require_admin,
)
from app.models import (
    CHANNEL_WEB,
)
from app.services import (
    build_report,
    sales_in_range,
)
from app.timeutils import local_today, parse_date
from app.web import (
    format_datetime,
    render,
)

router = APIRouter()

@router.get("/reportes", response_class=HTMLResponse)
def reports_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    today = local_today()
    start = parse_date(request.query_params.get("desde"), today.replace(day=1))
    end = parse_date(request.query_params.get("hasta"), today)
    if start > end:
        start, end = end, start
    if (end - start).days > 366:
        start = end - timedelta(days=366)
    report = build_report(db, start, end, current_user.id)
    day_max = max((d["total"] for d in report["by_day"]), default=Decimal("0")) or Decimal("1")
    return render(request, "reports.html", current_user=current_user, report=report,
                  start=start, end=end, day_max=day_max)


@router.get("/reportes/ventas.csv")
def reports_csv(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    today = local_today()
    start = parse_date(request.query_params.get("desde"), today.replace(day=1))
    end = parse_date(request.query_params.get("hasta"), today)
    sales = sales_in_range(db, start, end, include_cancelled=True, store_id=current_user.id)
    buffer = io.StringIO()
    buffer.write("﻿")  # Excel reconoce las tildes.
    writer = csv.writer(buffer)
    writer.writerow(["Comprobante", "Fecha", "Cliente", "Vendedor", "Canal", "Pago", "Estado",
                     "Productos", "Subtotal", "Descuento", "Total"])
    for sale in sales:
        writer.writerow([
            sale.invoice_number, format_datetime(sale.created_at), sale.customer_name or "Venta general",
            sale.seller_name, "Web" if sale.channel == CHANNEL_WEB else "Tienda", sale.payment_method,
            sale.status_label, "; ".join(f"{i.quantity} x {i.product_name}" for i in sale.items),
            sale.subtotal, sale.discount, sale.total,
        ])
    buffer.seek(0)
    filename = f"ventas_{start.isoformat()}_{end.isoformat()}.csv"
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})
