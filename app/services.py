import secrets
import uuid
from collections import OrderedDict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    CHANNEL_STORE,
    CHANNEL_WEB,
    NEARBY_DELIVERY,
    NO_GUIDE_CARRIERS,
    OWN_DELIVERY,
    PAYMENT_PAID,
    PAYMENT_PENDING,
    PAYMENT_REFUNDED,
    SALE_CANCELLED,
    SALE_COMPLETED,
    SALE_SHIPPED,
    SALE_STATUSES,
    SHIPPING_CARRIERS,
    Customer,
    InventoryMovement,
    OrderEvent,
    Product,
    Sale,
    SaleItem,
)
from app.schemas import SaleCreate
from app.timeutils import local_range_utc, to_local, utcnow

MONEY = Decimal("0.01")
ZERO = Decimal("0")


def money(value: Decimal | int | float) -> Decimal:
    return Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP)


def record_movement(
    db: Session, product: Product, movement_type: str, quantity: int,
    user_name: str, note: str | None = None, sale_id: int | None = None,
) -> InventoryMovement:
    movement = InventoryMovement(
        product_id=product.id, movement_type=movement_type, quantity=quantity,
        stock_after=product.stock, note=note, user_name=user_name, sale_id=sale_id,
    )
    db.add(movement)
    return movement


def create_sale(
    db: Session, payload: SaleCreate, seller_name: str, *,
    channel: str = CHANNEL_STORE, status: str = SALE_COMPLETED, store_id: int | None = None,
    commission_percent: Decimal = ZERO,
) -> Sale:
    """Registra una venta de UNA tienda. Con store_id, todos los productos deben ser suyos."""
    # Une líneas repetidas del mismo producto para validar bien el stock.
    quantities: "OrderedDict[int, int]" = OrderedDict()
    for line in payload.items:
        quantities[line.product_id] = quantities.get(line.product_id, 0) + line.quantity

    products = {
        product.id: product
        for product in db.scalars(
            select(Product)
            .where(Product.id.in_(quantities.keys()), Product.active.is_(True))
            .with_for_update()
        ).all()
    }
    if len(products) != len(quantities):
        raise ValueError("Uno o más productos no existen o están inactivos.")
    if store_id is not None and any(p.owner_id != store_id for p in products.values()):
        raise ValueError("Solo puedes vender productos de tu propia tienda.")

    subtotal = ZERO
    prepared_items: list[tuple[Product, int, Decimal]] = []
    for product_id, quantity in quantities.items():
        product = products[product_id]
        if product.stock < quantity:
            raise ValueError(f"Stock insuficiente para: {product.name} (disponible: {product.stock}).")
        line_total = money(product.price * quantity)
        subtotal += line_total
        prepared_items.append((product, quantity, line_total))

    subtotal = money(subtotal)
    discount = money(Decimal(payload.discount))
    if discount > subtotal:
        raise ValueError("El descuento no puede superar el subtotal.")

    customer = None
    if payload.customer_id:
        customer = db.get(Customer, payload.customer_id)
        if not customer:
            raise ValueError("El cliente seleccionado no existe.")

    customer_name = (payload.customer_name or "").strip() or (customer.name if customer else None)
    sale = Sale(
        invoice_number=f"TMP-{uuid.uuid4().hex[:20]}",
        customer_name=customer_name,
        customer_id=customer.id if customer else None,
        seller_name=seller_name,
        payment_method=payload.payment_method,
        subtotal=subtotal,
        discount=discount,
        total=money(subtotal - discount),
        status=status,
        channel=channel,
        payment_status=PAYMENT_PAID if status == SALE_COMPLETED else PAYMENT_PENDING,
        notes=(payload.notes or "").strip() or None,
        delivery_method=payload.delivery_method,
        shipping_address=(payload.shipping_address or "").strip() or None,
        contact_phone=(payload.contact_phone or "").strip() or None,
        contact_email=(payload.contact_email or "").strip().lower() or None,
        created_at=utcnow(),
        store_id=store_id,
        commission=money((subtotal - discount) * Decimal(commission_percent) / 100),
    )
    db.add(sale)
    db.flush()
    if channel == CHANNEL_WEB:
        db.add(OrderEvent(sale_id=sale.id, status=status, note="Recibimos tu pedido"))
    prefix = "P" if channel == CHANNEL_WEB else "V"
    sale.invoice_number = f"{prefix}-{sale.id:06d}"

    for product, quantity, line_total in prepared_items:
        product.stock -= quantity
        db.add(SaleItem(
            sale_id=sale.id, product_id=product.id, product_name=product.name,
            quantity=quantity, unit_price=money(product.price), line_total=line_total,
            unit_cost=product.cost_price,
        ))
        record_movement(db, product, "venta", -quantity, seller_name,
                        note=sale.invoice_number, sale_id=sale.id)

    db.commit()
    db.refresh(sale)
    return sale


def cancel_sale(db: Session, sale: Sale, user_name: str, reason: str | None = None) -> Sale:
    """Anula una venta o pedido y devuelve los productos al inventario."""
    if sale.status == SALE_CANCELLED:
        raise ValueError("La venta ya está anulada.")
    for item in sale.items:
        product = db.get(Product, item.product_id)
        if product:
            product.stock += item.quantity
            record_movement(db, product, "anulacion", item.quantity, user_name,
                            note=sale.invoice_number, sale_id=sale.id)
    if sale.payment_status == PAYMENT_PAID and sale.channel == CHANNEL_WEB:
        sale.payment_status = PAYMENT_REFUNDED
    sale.status = SALE_CANCELLED
    sale.cancelled_at = sale.updated_at = utcnow()
    sale.cancel_reason = (reason or "").strip()[:255] or None
    if sale.channel == CHANNEL_WEB:
        db.add(OrderEvent(sale_id=sale.id, status=SALE_CANCELLED, note=sale.cancel_reason))
    db.commit()
    return sale


def advance_order(
    db: Session, sale: Sale, payment_method: str | None = None, *,
    carrier: str | None = None, tracking_number: str | None = None, tracking_url: str | None = None,
) -> Sale:
    """Avanza un pedido al siguiente paso: pendiente → confirmado → en camino → entregado.

    Todo envío a domicilio necesita la empresa de envío y su número de rastreo.
    """
    next_status = sale.next_status
    if not next_status:
        raise ValueError("Este pedido ya no puede avanzar.")
    note = None
    if next_status == SALE_SHIPPED and sale.delivery_method == "delivery":
        carrier = (carrier or "").strip()
        tracking_number = (tracking_number or "").strip()[:80]
        tracking_url = (tracking_url or "").strip()[:500] or None
        if carrier not in SHIPPING_CARRIERS:
            raise ValueError("Elige la empresa de envío.")
        if carrier not in NO_GUIDE_CARRIERS and not tracking_number:
            raise ValueError("Ingresa el número de guía o de rastreo del envío.")
        if tracking_url and not tracking_url.lower().startswith(("https://", "http://")):
            raise ValueError("El enlace de rastreo debe empezar con https://")
        sale.shipping_carrier = carrier
        sale.tracking_number = tracking_number or None
        sale.tracking_url = tracking_url
        sale.shipped_at = utcnow()
        if carrier == OWN_DELIVERY:
            # Enlace secreto para que el motorizado comparta su ubicación en vivo.
            sale.courier_token = secrets.token_urlsafe(24)
        note = {
            OWN_DELIVERY: "Tu pedido va en camino con un motorizado: síguelo en el mapa",
            NEARBY_DELIVERY: "El vendedor coordinará la entrega contigo por WhatsApp",
        }.get(carrier, f"Enviado con {carrier}" + (f" · N.° {tracking_number}" if tracking_number else ""))
    elif next_status == SALE_SHIPPED:
        note = "Listo para recoger en tienda"
    sale.status = next_status
    sale.updated_at = utcnow()
    db.add(OrderEvent(sale_id=sale.id, status=next_status, note=note))
    if next_status == SALE_COMPLETED:
        sale.payment_status = PAYMENT_PAID
        if payment_method:
            sale.payment_method = payment_method
    db.commit()
    return sale


def status_label(status: str) -> str:
    return SALE_STATUSES.get(status, status)


def adjust_stock(
    db: Session, product: Product, movement_type: str, quantity: int,
    user_name: str, note: str | None = None, new_cost: Decimal | None = None,
) -> InventoryMovement:
    """Registra entradas, salidas o ajustes (quantity = stock final en ajustes)."""
    if movement_type == "entrada":
        if quantity <= 0:
            raise ValueError("La cantidad de entrada debe ser mayor a cero.")
        delta = quantity
        if new_cost is not None and new_cost >= 0:
            product.cost_price = money(new_cost)
    elif movement_type == "salida":
        if quantity <= 0:
            raise ValueError("La cantidad de salida debe ser mayor a cero.")
        if quantity > product.stock:
            raise ValueError("No hay stock suficiente para esa salida.")
        delta = -quantity
    elif movement_type == "ajuste":
        if quantity < 0:
            raise ValueError("El stock final no puede ser negativo.")
        delta = quantity - product.stock
        if delta == 0:
            raise ValueError("El stock ya tiene ese valor.")
    else:
        raise ValueError("Tipo de movimiento inválido.")
    product.stock += delta
    movement = record_movement(db, product, movement_type, delta, user_name, note=note)
    db.commit()
    return movement


def sales_in_range(
    db: Session, start: date, end: date, include_cancelled: bool = False, store_id: int | None = None,
) -> list[Sale]:
    """Ventas del rango; con store_id, solo las de esa tienda."""
    start_utc, end_utc = local_range_utc(start, end)
    query = (
        select(Sale).options(selectinload(Sale.items))
        .where(Sale.created_at >= start_utc, Sale.created_at < end_utc)
        .order_by(Sale.created_at)
    )
    if not include_cancelled:
        query = query.where(Sale.status != SALE_CANCELLED)
    if store_id is not None:
        query = query.where(Sale.store_id == store_id)
    return list(db.scalars(query).all())


def build_report(db: Session, start: date, end: date, store_id: int | None = None) -> dict:
    sales = sales_in_range(db, start, end, store_id=store_id)
    cost_by_product = {p.id: Decimal(p.cost_price or 0) for p in db.scalars(select(Product)).all()}

    total = sum((Decimal(s.total) for s in sales), ZERO)
    discount = sum((Decimal(s.discount or 0) for s in sales), ZERO)
    cost = ZERO
    units = 0
    by_day: "OrderedDict[date, Decimal]" = OrderedDict()
    day = start
    while day <= end:
        by_day[day] = ZERO
        day += timedelta(days=1)
    by_payment: dict[str, Decimal] = {}
    by_channel: dict[str, Decimal] = {}
    products: dict[str, dict] = {}
    categories: dict[str, Decimal] = {}
    category_of = {p.id: (p.category or "Sin categoría") for p in db.scalars(select(Product)).all()}

    for sale in sales:
        local_day = to_local(sale.created_at).date()
        if local_day in by_day:
            by_day[local_day] += Decimal(sale.total)
        by_payment[sale.payment_method] = by_payment.get(sale.payment_method, ZERO) + Decimal(sale.total)
        channel = "Tienda web" if sale.channel == CHANNEL_WEB else "Punto de venta"
        by_channel[channel] = by_channel.get(channel, ZERO) + Decimal(sale.total)
        for item in sale.items:
            unit_cost = Decimal(item.unit_cost) if item.unit_cost is not None else cost_by_product.get(item.product_id, ZERO)
            cost += unit_cost * item.quantity
            units += item.quantity
            entry = products.setdefault(item.product_name, {"name": item.product_name, "quantity": 0, "total": ZERO})
            entry["quantity"] += item.quantity
            entry["total"] += Decimal(item.line_total)
            category = category_of.get(item.product_id, "Sin categoría")
            categories[category] = categories.get(category, ZERO) + Decimal(item.line_total)

    count = len(sales)
    return {
        "sales": sales,
        "count": count,
        "total": money(total),
        "discount": money(discount),
        "cost": money(cost),
        "profit": money(total - cost),
        "units": units,
        "average": money(total / count) if count else ZERO,
        "by_day": [{"day": d, "total": money(v)} for d, v in by_day.items()],
        "by_payment": sorted(({"name": k, "total": money(v)} for k, v in by_payment.items()), key=lambda x: -x["total"]),
        "by_channel": sorted(({"name": k, "total": money(v)} for k, v in by_channel.items()), key=lambda x: -x["total"]),
        "by_category": sorted(({"name": k, "total": money(v)} for k, v in categories.items()), key=lambda x: -x["total"]),
        "top_products": sorted(products.values(), key=lambda x: (-x["quantity"], -x["total"]))[:10],
    }
