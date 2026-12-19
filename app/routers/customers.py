"""Directorio de clientes."""
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import (
    customers_visible_to,
    require_admin,
    require_staff,
    store_of,
)
from app.models import (
    SALE_CANCELLED,
    Customer,
    Sale,
    User,
)
from app.services import (
    money,
)
from app.web import (
    clean,
    redirect,
    render,
)

router = APIRouter()

def customer_stats(db: Session, store_id: int | None) -> dict[int, dict]:
    """Compras de cada cliente en esta tienda."""
    rows = db.execute(
        select(Sale.customer_id, func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0), func.max(Sale.created_at))
        .where(Sale.store_id == store_id, Sale.customer_id.is_not(None), Sale.status != SALE_CANCELLED)
        .group_by(Sale.customer_id)
    ).all()
    return {r[0]: {"count": r[1], "total": r[2], "last": r[3]} for r in rows}


def visible_customer(db: Session, customer_id: int, user: User) -> Customer:
    """Cliente de la tienda de la cuenta; los de otras tiendas no existen para ella."""
    customer = db.scalar(select(Customer).where(Customer.id == customer_id, customers_visible_to(user)))
    if not customer:
        raise HTTPException(404, "Cliente no encontrado")
    return customer


@router.get("/clientes", response_class=HTMLResponse)
def customers_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_staff(request, db)
    # Las cuentas web antiguas sin ficha reciben una al abrir el directorio.
    orphan_users = db.scalars(
        select(User).where(User.role == "customer", ~User.id.in_(
            select(Customer.user_id).where(Customer.user_id.is_not(None))))
    ).all()
    for user in orphan_users:
        db.add(Customer(name=user.display_name, user_id=user.id))
    if orphan_users:
        db.commit()
    q = (request.query_params.get("q") or "").strip()
    query = (select(Customer).options(selectinload(Customer.user))
             .where(customers_visible_to(current_user)).order_by(Customer.name))
    if q:
        like = f"%{q}%"
        query = query.where(or_(Customer.name.ilike(like), Customer.document.ilike(like),
                                Customer.phone.ilike(like), Customer.email.ilike(like)))
    customers = db.scalars(query).all()
    return render(request, "customers.html", current_user=current_user, customers=customers,
                  stats=customer_stats(db, store_of(current_user)), q=q)


@router.post("/clientes")
def create_customer(
    request: Request, name: str = Form(...), document: str | None = Form(None),
    phone: str | None = Form(None), email: str | None = Form(None),
    address: str | None = Form(None), notes: str | None = Form(None), db: Session = Depends(get_db),
):
    current_user = require_staff(request, db)
    if not name.strip():
        return redirect("/clientes", error="El nombre es obligatorio")
    db.add(Customer(name=name.strip()[:160], document=clean(document), phone=clean(phone),
                    email=clean(email), address=clean(address), notes=clean(notes),
                    store_id=store_of(current_user)))
    db.commit()
    return redirect("/clientes", ok="Cliente registrado")


@router.get("/clientes/{customer_id}", response_class=HTMLResponse)
def customer_detail(customer_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_staff(request, db)
    customer = visible_customer(db, customer_id, current_user)
    sales = db.scalars(select(Sale).where(Sale.customer_id == customer_id,
                                          Sale.store_id == store_of(current_user))
                       .order_by(Sale.created_at.desc())).all()
    valid = [s for s in sales if s.counts_as_revenue]
    total = sum((Decimal(s.total) for s in valid), Decimal("0"))
    return render(request, "customer_detail.html", current_user=current_user, customer=customer,
                  sales=sales, total=money(total), count=len(valid))


@router.post("/clientes/{customer_id}/editar")
def update_customer(
    customer_id: int, request: Request, name: str = Form(...), document: str | None = Form(None),
    phone: str | None = Form(None), email: str | None = Form(None),
    address: str | None = Form(None), notes: str | None = Form(None), db: Session = Depends(get_db),
):
    current_user = require_staff(request, db)
    customer = visible_customer(db, customer_id, current_user)
    customer.name = name.strip()[:160] or customer.name
    customer.document, customer.phone = clean(document), clean(phone)
    customer.email, customer.address, customer.notes = clean(email), clean(address), clean(notes)
    db.commit()
    return redirect(f"/clientes/{customer_id}", ok="Cliente actualizado")


@router.post("/clientes/{customer_id}/eliminar")
def delete_customer(customer_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    customer = visible_customer(db, customer_id, current_user)
    if customer.store_id != current_user.id:
        return redirect(f"/clientes/{customer_id}", error="Solo puedes eliminar clientes que registró tu tienda")
    if customer.user_id:
        return redirect(f"/clientes/{customer_id}", error="Este cliente tiene cuenta web. Desactívala desde Usuarios.")
    for sale in customer.sales:
        sale.customer_id = None
    db.delete(customer)
    db.commit()
    return redirect("/clientes", ok="Cliente eliminado (sus ventas se conservan)")
