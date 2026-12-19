"""Tienda pública: catálogo, producto, reseñas, carrito, checkout y pedidos del cliente."""
import re
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.business import business
from app.config import STAFF_ROLES
from app.database import get_db
from app.deps import (
    approved_stores,
    customer_profile,
    get_sale,
    home_for,
    public_products,
    require_admin,
    require_customer,
    session_user,
)
from app.geo import parse_phone
from app.images import process_image
from app.models import (
    CHANNEL_WEB,
    DELIVERY_METHODS,
    SALE_CANCELLED,
    SALE_PENDING,
    CartItem,
    Customer,
    CustomerAddress,
    Favorite,
    Product,
    Review,
    ReviewPhoto,
    Sale,
    SaleItem,
    User,
)
from app.payments import PROVIDERS, get_provider
from app.schemas import CartUpdate, FavoritesUpdate, SaleCreate, SaleLine
from app.services import (
    cancel_sale,
    create_sale,
)
from app.web import (
    category_icon,
    clean,
    redirect,
    render,
)

router = APIRouter()

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MIN_PHONE_DIGITS = 7

STORE_SORTS = {
    "relevancia": "Más relevantes",
    "vendidos": "Más vendidos",
    "precio_asc": "Precio: menor a mayor",
    "precio_desc": "Precio: mayor a menor",
    "nuevos": "Más recientes",
    "valorados": "Mejor valorados",
}


def rating_map(db: Session) -> dict[int, tuple[float, int]]:
    rows = db.execute(select(Review.product_id, func.avg(Review.rating), func.count(Review.id))
                      .group_by(Review.product_id)).all()
    return {r[0]: (round(float(r[1]), 1), r[2]) for r in rows}


def sold_map(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(SaleItem.product_id, func.coalesce(func.sum(SaleItem.quantity), 0))
        .join(Sale, Sale.id == SaleItem.sale_id).where(Sale.status != SALE_CANCELLED)
        .group_by(SaleItem.product_id)
    ).all()
    return {r[0]: int(r[1]) for r in rows}


def store_categories(db: Session) -> list[str]:
    return [c for c in db.scalars(
        select(Product.category).where(public_products(), Product.category.is_not(None))
        .distinct().order_by(Product.category)
    ).all() if c]


def store_page(request: Request, db: Session):
    current_user = session_user(request, db)
    if current_user and current_user.role in STAFF_ROLES and request.url.path == "/":
        return RedirectResponse(home_for(current_user), status_code=303)
    params = request.query_params
    q = (params.get("q") or "").strip()
    category = params.get("categoria") or ""
    sort = params.get("orden") if params.get("orden") in STORE_SORTS else "relevancia"
    only_offers = params.get("ofertas") == "1"

    seller = None
    seller_id = params.get("tienda") or ""
    catalog = select(Product).where(public_products())
    if seller_id.isdigit():
        seller = db.scalar(select(User).where(User.id == int(seller_id), User.id.in_(approved_stores())))
        if seller:
            catalog = catalog.where(Product.owner_id == seller.id)
    products = list(db.scalars(catalog).all())
    if q:
        terms = q.lower().split()
        products = [p for p in products if all(
            t in f"{p.name} {p.category or ''} {p.description or ''} {p.code or ''}".lower() for t in terms)]
    if category:
        products = [p for p in products if p.category == category]
    if only_offers:
        products = [p for p in products if p.has_offer]

    ratings, sold = rating_map(db), sold_map(db)
    sorters = {
        "relevancia": lambda p: (p.stock <= 0, not p.featured, -sold.get(p.id, 0), p.name.lower()),
        "vendidos": lambda p: (-sold.get(p.id, 0), p.name.lower()),
        "precio_asc": lambda p: (p.price, p.name.lower()),
        "precio_desc": lambda p: (-p.price, p.name.lower()),
        "nuevos": lambda p: (-(p.id or 0),),
        "valorados": lambda p: (-ratings.get(p.id, (0, 0))[0], -ratings.get(p.id, (0, 0))[1]),
    }
    products.sort(key=sorters[sort])

    showcase = not (q or category or only_offers or params.get("orden") or seller)
    active = [p for p in db.scalars(select(Product).where(public_products(), Product.stock > 0)).all()]
    offers = sorted([p for p in active if p.has_offer], key=lambda p: -p.discount_percent)[:8]
    best_sellers = sorted([p for p in active if sold.get(p.id)], key=lambda p: -sold[p.id])[:8]
    featured = [p for p in active if p.featured][:8]
    return render(
        request, "store.html", current_user=current_user, products=products, q=q,
        category=category, sort=sort, sorts=STORE_SORTS, only_offers=only_offers,
        categories=store_categories(db), ratings=ratings, sold=sold, showcase=showcase,
        offers=offers, best_sellers=best_sellers, featured=featured, seller=seller,
    )


@router.get("/tienda", response_class=HTMLResponse)
def store(request: Request, db: Session = Depends(get_db)):
    return store_page(request, db)


@router.get("/comprar")
def shop_redirect():
    return RedirectResponse("/tienda", status_code=303)


@router.get("/producto/{product_id}", response_class=HTMLResponse)
def product_detail(product_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = session_user(request, db)
    product = db.scalar(select(Product).where(Product.id == product_id, public_products()))
    if not product:
        raise HTTPException(404, "Producto no encontrado")
    reviews = db.scalars(select(Review).where(Review.product_id == product_id)
                         .options(selectinload(Review.photos))
                         .order_by(Review.created_at.desc())).all()
    # Galería "Fotos de clientes" (como en los marketplaces), con su reseña.
    review_photos = [(photo, review) for review in reviews for photo in review.photos]
    ratings, sold = rating_map(db), sold_map(db)
    related_query = select(Product).where(public_products(), Product.stock > 0,
                                          Product.id != product_id)
    if product.category:
        related_query = related_query.where(Product.category == product.category)
    related = db.scalars(related_query.limit(4)).all()
    distribution = {star: sum(1 for r in reviews if r.rating == star) for star in range(5, 0, -1)}
    already_reviewed = bool(current_user and any(r.user_id == current_user.id for r in reviews))
    return render(
        request, "product_detail.html", current_user=current_user, product=product,
        reviews=reviews, rating=ratings.get(product.id, (0, 0)), sold=sold.get(product.id, 0),
        related=related, ratings=ratings, distribution=distribution, categories=store_categories(db),
        review_photos=review_photos, max_review_photos=MAX_REVIEW_PHOTOS,
        can_review=bool(current_user and current_user.can_shop and product.owner_id != current_user.id
                        and not already_reviewed),
    )


def customer_bought(db: Session, user: User, product_id: int) -> bool:
    customer = db.scalar(select(Customer).where(Customer.user_id == user.id))
    if not customer:
        return False
    return bool(db.scalar(
        select(func.count(SaleItem.id)).join(Sale, Sale.id == SaleItem.sale_id)
        .where(Sale.customer_id == customer.id, SaleItem.product_id == product_id,
               Sale.status != SALE_CANCELLED)
    ))


MAX_REVIEW_PHOTOS = 5


@router.post("/producto/{product_id}/resena")
def add_review(
    product_id: int, request: Request, rating: int = Form(...), comment: str | None = Form(None),
    photos: list[UploadFile] = File(default=[]), db: Session = Depends(get_db),
):
    current_user = require_customer(request, db)
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(404, "Producto no encontrado")
    if product.owner_id == current_user.id:
        return redirect(f"/producto/{product_id}#resenas", error="No puedes calificar tus propios productos")
    if not 1 <= rating <= 5:
        return redirect(f"/producto/{product_id}#resenas", error="Elige de 1 a 5 estrellas")
    if db.scalar(select(Review).where(Review.product_id == product_id, Review.user_id == current_user.id)):
        return redirect(f"/producto/{product_id}#resenas", error="Ya calificaste este producto")
    uploads = [p for p in photos if p.filename]
    if len(uploads) > MAX_REVIEW_PHOTOS:
        return redirect(f"/producto/{product_id}#resenas", error=f"Puedes subir hasta {MAX_REVIEW_PHOTOS} fotos")
    try:
        images = [process_image(upload.file.read()) for upload in uploads]
    except ValueError as error:
        return redirect(f"/producto/{product_id}#resenas", error=str(error))
    db.add(Review(product_id=product_id, user_id=current_user.id, author_name=current_user.display_name,
                  rating=rating, comment=(clean(comment) or "")[:1000] or None,
                  verified=customer_bought(db, current_user, product_id),
                  photos=[ReviewPhoto(data=data) for data in images]))
    db.commit()
    return redirect(f"/producto/{product_id}#resenas", ok="¡Gracias por tu opinión!")


@router.get("/imagenes/resenas/{photo_id}")
def review_photo(photo_id: int, db: Session = Depends(get_db)):
    """Foto de una reseña (pública, como la reseña)."""
    photo = db.get(ReviewPhoto, photo_id)
    if not photo:
        raise HTTPException(404, "Imagen no encontrada")
    return Response(photo.data, media_type=photo.content_type,
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.post("/resenas/{review_id}/eliminar")
def delete_review(review_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    review = db.get(Review, review_id)
    if not review:
        raise HTTPException(404, "Reseña no encontrada")
    if not current_user.is_owner and review.product.owner_id != current_user.id:
        return redirect(f"/producto/{review.product_id}#resenas",
                        error="Solo la tienda del producto puede moderar sus opiniones")
    product_id = review.product_id
    db.delete(review)
    db.commit()
    return redirect(f"/producto/{product_id}#resenas", ok="Reseña eliminada")


@router.get("/api/tienda/productos")
def store_products_api(request: Request, db: Session = Depends(get_db)):
    """Datos públicos de productos para mostrar el carrito y los favoritos."""
    raw = request.query_params.get("ids", "")
    ids = [int(x) for x in raw.split(",") if x.strip().isdigit()][:100]
    if not ids:
        return []
    products = db.scalars(select(Product).where(Product.id.in_(ids), public_products())).all()
    return [{
        "id": p.id, "name": p.name, "category": p.category, "image_url": p.image_url,
        "icon": category_icon(p.category),
        "price": float(p.price), "sale_price": float(p.sale_price), "has_offer": p.has_offer,
        "discount_percent": p.discount_percent, "stock": p.stock, "code": p.code,
        "description": (p.description or "")[:2000], "details": p.details.as_dict(),
        "store_id": p.owner_id, "store_name": p.owner.store_label if p.owner else None,
    } for p in products]


# Favoritos y carrito de cada cuenta. Se guardan en la base de datos para que
# otra cuenta en el mismo dispositivo no los vea; los visitantes sin sesión los
# guardan en su navegador y se pasan a su cuenta al iniciar sesión.
def account_user(request: Request, db: Session) -> User:
    user = session_user(request, db)
    if not user:
        raise HTTPException(401, "Inicia sesión para guardar tus favoritos y tu carrito.")
    return user


def existing_product_ids(db: Session, ids) -> set[int]:
    ids = {int(i) for i in ids}
    if not ids:
        return set()
    return set(db.scalars(select(Product.id).where(Product.id.in_(ids), public_products())))


def account_store_data(db: Session, user: User) -> dict:
    favorites = db.scalars(select(Favorite.product_id).where(Favorite.user_id == user.id)
                           .order_by(Favorite.created_at, Favorite.id)).all()
    cart = db.execute(select(CartItem.product_id, CartItem.quantity).where(CartItem.user_id == user.id)
                      .order_by(CartItem.id)).all()
    return {"favorites": list(favorites), "cart": {str(pid): qty for pid, qty in cart}}


@router.get("/api/mi-cuenta/tienda")
def account_store(request: Request, db: Session = Depends(get_db)):
    return account_store_data(db, account_user(request, db))


@router.put("/api/mi-cuenta/favoritos")
def save_favorites(request: Request, payload: FavoritesUpdate, db: Session = Depends(get_db)):
    user = account_user(request, db)
    valid = existing_product_ids(db, payload.ids)
    wanted = list(dict.fromkeys(i for i in payload.ids if i in valid))
    current = {f.product_id: f for f in db.scalars(select(Favorite).where(Favorite.user_id == user.id))}
    for product_id, favorite in current.items():
        if product_id not in wanted:
            db.delete(favorite)
    for product_id in wanted:
        if product_id not in current:
            db.add(Favorite(user_id=user.id, product_id=product_id))
    db.commit()
    return account_store_data(db, user)


@router.put("/api/mi-cuenta/carrito")
def save_cart(request: Request, payload: CartUpdate, db: Session = Depends(get_db)):
    user = account_user(request, db)
    valid = existing_product_ids(db, payload.items)
    wanted = {pid: min(qty, 999) for pid, qty in payload.items.items() if pid in valid and qty > 0}
    current = {c.product_id: c for c in db.scalars(select(CartItem).where(CartItem.user_id == user.id))}
    for product_id, item in current.items():
        if product_id in wanted:
            item.quantity = wanted[product_id]
        else:
            db.delete(item)
    for product_id, quantity in wanted.items():
        if product_id not in current:
            db.add(CartItem(user_id=user.id, product_id=product_id, quantity=quantity))
    db.commit()
    return account_store_data(db, user)


@router.get("/carrito", response_class=HTMLResponse)
def cart_page(request: Request, db: Session = Depends(get_db)):
    current_user = session_user(request, db)
    is_customer = bool(current_user and current_user.can_shop)
    customer = customer_profile(db, current_user) if is_customer else None
    addresses = list(db.scalars(select(CustomerAddress).where(CustomerAddress.user_id == current_user.id)
                                .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id))) if is_customer else []
    return render(request, "cart.html", current_user=current_user, customer=customer,
                  addresses=addresses, categories=store_categories(db))


@router.get("/favoritos", response_class=HTMLResponse)
def favorites_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "favorites.html", current_user=session_user(request, db),
                  categories=store_categories(db))


@router.post("/api/compras")
def create_customer_purchase(request: Request, payload: SaleCreate, db: Session = Depends(get_db)):
    current_user = session_user(request, db)
    if not current_user or not current_user.can_shop:
        raise HTTPException(401, "Inicia sesión como cliente para comprar.")
    delivery = payload.delivery_method if payload.delivery_method in DELIVERY_METHODS else "recojo"
    saved_address = None
    if delivery == "delivery":
        # Como en los marketplaces: el envío va a una dirección detallada guardada.
        saved_address = db.scalar(select(CustomerAddress).where(
            CustomerAddress.id == (payload.address_id or 0), CustomerAddress.user_id == current_user.id))
        if not saved_address:
            raise HTTPException(400, "Elige o agrega una dirección de entrega detallada.")
    address = saved_address.full_text if saved_address else None
    email = (clean(payload.contact_email) or "").lower()
    try:
        phone = parse_phone(payload.contact_phone_country, payload.contact_phone)
    except ValueError as error:
        raise HTTPException(400, f"{error} El vendedor te contactará a ese número.") from error
    if not EMAIL_RE.fullmatch(email):
        raise HTTPException(400, "Ingresa un correo electrónico válido para que el vendedor te contacte.")
    customer = customer_profile(db, current_user)
    # Guarda los datos de entrega para la próxima compra.
    customer.phone = phone
    customer.email = email
    if address:
        customer.address = address
    try:
        groups = split_by_store(db, payload.items)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if current_user.id in groups:
        raise HTTPException(400, "No puedes comprar productos de tu propia tienda. Quítalos del carrito.")
    commission = Decimal(business.get("commission") or "0")
    provider = get_provider()
    sales, results = [], []
    # Como en los marketplaces: un pedido por tienda, cada una lo prepara y lo envía.
    for store_id, lines in groups.items():
        order = SaleCreate(
            customer_name=current_user.display_name, customer_id=customer.id,
            payment_method="Pedido web", discount=Decimal("0"), notes=payload.notes,
            delivery_method=delivery, shipping_address=address if delivery == "delivery" else None,
            contact_phone=phone, contact_email=email, items=lines,
        )
        try:
            sale = create_sale(db, order, "Compra web", channel=CHANNEL_WEB, status=SALE_PENDING,
                               store_id=store_id, commission_percent=commission)
        except ValueError as error:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(error)) from error
        if saved_address:
            sale.recipient_name = saved_address.recipient_name
            sale.shipping_lat, sale.shipping_lng = saved_address.lat, saved_address.lng
        result = provider.start_payment(db, sale)
        sale.payment_provider = provider.name
        sale.payment_status = result.status
        sale.payment_reference = result.reference
        sales.append(sale)
        results.append(result)
    # Lo comprado sale del carrito guardado en la cuenta.
    bought = [line.product_id for line in payload.items]
    db.execute(delete(CartItem).where(CartItem.user_id == current_user.id, CartItem.product_id.in_(bought)))
    db.commit()
    first, result = sales[0], results[0]
    if len(sales) == 1:
        redirect_url = result.redirect_url or f"/mis-pedidos/{first.id}?nuevo=1"
        message = "Pedido recibido correctamente."
    else:
        redirect_url = "/mis-pedidos?nuevo=1"
        message = f"Tu compra se dividió en {len(sales)} pedidos, uno por cada tienda."
    return {
        "message": message, "id": first.id,
        "invoice_number": ", ".join(s.invoice_number for s in sales),
        "total": float(sum(Decimal(s.total) for s in sales)),
        "orders": [{"id": s.id, "invoice_number": s.invoice_number, "store": s.store.store_label
                    if s.store else None, "total": float(s.total)} for s in sales],
        "redirect_url": redirect_url,
        "instructions": result.instructions,
    }


def split_by_store(db: Session, items: list[SaleLine]) -> dict[int, list[SaleLine]]:
    """Agrupa el carrito por tienda y valida todo antes de crear ningún pedido."""
    quantities: dict[int, int] = {}
    for line in items:
        quantities[line.product_id] = quantities.get(line.product_id, 0) + line.quantity
    products = {p.id: p for p in db.scalars(
        select(Product).where(Product.id.in_(quantities), public_products())).all()}
    if len(products) != len(quantities):
        raise ValueError("Uno o más productos ya no están disponibles.")
    groups: dict[int, list[SaleLine]] = {}
    for product_id, quantity in quantities.items():
        product = products[product_id]
        if product.stock < quantity:
            raise ValueError(f"Stock insuficiente para: {product.name} (disponible: {product.stock}).")
        groups.setdefault(product.owner_id, []).append(SaleLine(product_id=product_id, quantity=quantity))
    return groups


@router.post("/api/pagos/webhook/{provider_name}")
async def payment_webhook(provider_name: str, request: Request, db: Session = Depends(get_db)):
    """Punto de entrada para notificaciones de la pasarela de pago."""
    if provider_name not in PROVIDERS:
        raise HTTPException(404, "Proveedor no encontrado")
    payload = await request.json()
    sale = get_provider(provider_name).handle_webhook(db, request, payload)
    return {"received": True, "sale": sale.invoice_number if sale else None}


@router.get("/mis-pedidos", response_class=HTMLResponse)
def my_orders(request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    customer = customer_profile(db, current_user)
    orders = db.scalars(select(Sale).options(selectinload(Sale.items))
                        .where(Sale.customer_id == customer.id).order_by(Sale.created_at.desc())).all()
    return render(request, "my_orders.html", current_user=current_user, orders=orders,
                  categories=store_categories(db))


def own_order(db: Session, user: User, sale_id: int) -> Sale:
    customer = customer_profile(db, user)
    sale = get_sale(db, sale_id)
    if sale.customer_id != customer.id:
        raise HTTPException(404, "Pedido no encontrado")
    return sale


@router.get("/mis-pedidos/{sale_id}", response_class=HTMLResponse)
def my_order_detail(sale_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    sale = own_order(db, current_user, sale_id)
    return render(request, "order_tracking.html", current_user=current_user, sale=sale,
                  categories=store_categories(db))


@router.post("/mis-pedidos/{sale_id}/cancelar")
def cancel_my_order(sale_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_customer(request, db)
    sale = own_order(db, current_user, sale_id)
    if sale.status != SALE_PENDING:
        return redirect(f"/mis-pedidos/{sale_id}", error="Solo puedes cancelar pedidos que aún no fueron confirmados")
    cancel_sale(db, sale, current_user.display_name, "Cancelado por el cliente")
    return redirect(f"/mis-pedidos/{sale_id}", ok=f"Pedido {sale.invoice_number} cancelado")
