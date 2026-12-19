"""Productos, precios, ofertas e inventario."""
import time
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.deps import (
    require_admin,
)
from app.images import process_image
from app.models import (
    CartItem,
    Favorite,
    InventoryMovement,
    Product,
    ProductImage,
    User,
)
from app.product_details import lines_text, specs_json
from app.services import (
    adjust_stock,
    money,
    record_movement,
)
from app.web import (
    category_options,
    clean,
    redirect,
    render,
    to_decimal,
)

router = APIRouter()

def product_form(
    name: str, sale_price: str, cost_price: str | None, stock: str | None, min_stock: str | None,
) -> tuple[Decimal, Decimal, int, int]:
    try:
        sale = to_decimal(sale_price)
        cost = to_decimal(cost_price)
        stock_value = int(stock or 0)
        min_value = int(min_stock or 0)
    except ValueError as error:
        raise ValueError("Revisa los precios y cantidades") from error
    if not name.strip():
        raise ValueError("El nombre es obligatorio")
    if sale < 0 or cost < 0 or stock_value < 0 or min_value < 0:
        raise ValueError("Los valores no pueden ser negativos")
    return money(sale), money(cost), stock_value, min_value


UPLOADED_PREFIX = "/imagenes/productos/"


def valid_image_url(value: str | None) -> str | None:
    url = clean(value)
    if url and not url.lower().startswith(("https://", "http://", UPLOADED_PREFIX)):
        raise ValueError("La URL de la imagen debe empezar con https://")
    return url


def read_upload(upload: UploadFile | None) -> bytes | None:
    """Lee y comprime la foto subida; None si no se eligió ninguna."""
    if upload is None or not upload.filename:
        return None
    return process_image(upload.file.read())


def apply_image(
    product: Product, photo: bytes | None, url: str | None, remove: bool = False,
) -> None:
    """Prioridad: foto subida > quitar imagen > enlace escrito > foto subida anterior."""
    if photo is not None:
        if product.photo:
            product.photo.data = photo
        else:
            product.photo = ProductImage(data=photo, content_type="image/webp")
        # El parámetro v cambia en cada subida para que el navegador no muestre la foto vieja.
        product.image_url = f"{UPLOADED_PREFIX}{product.id}?v={int(time.time())}"
        return
    if remove:
        product.photo = None
        product.image_url = None
        return
    if url and not url.startswith(UPLOADED_PREFIX):
        product.photo = None
        product.image_url = url
        return
    if product.photo is None:
        product.image_url = url


def parse_offer(value: str | None, sale_price: Decimal) -> Decimal | None:
    if not clean(value):
        return None
    offer = money(to_decimal(value))
    if offer < 0:
        raise ValueError("El precio de oferta no puede ser negativo")
    if offer >= sale_price:
        raise ValueError("El precio de oferta debe ser menor al precio normal")
    return offer


NOT_YOURS = "Ese producto pertenece a otra tienda: solo su administrador puede modificarlo"


class NotOwner(Exception):
    """El producto existe pero es de otro administrador."""


def apply_details(product: Product, brand, model, warranty, highlights, in_box, spec_keys, spec_values) -> None:
    """Guarda la ficha ordenada (marca, modelo, puntos clave, especificaciones...)."""
    product.brand = (clean(brand) or "")[:80] or None
    product.model = (clean(model) or "")[:80] or None
    product.warranty = (clean(warranty) or "")[:120] or None
    product.highlights = lines_text(highlights)
    product.in_box = lines_text(in_box)
    product.specs = specs_json(spec_keys, spec_values)


def own_product(db: Session, product_id: int, user: User) -> Product:
    """Producto del admin actual. Cada admin es una tienda aparte (como un vendedor de
    marketplace): nadie puede editar, ocultar, borrar ni mover el stock de otro."""
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(404, "Producto no encontrado")
    if product.owner_id != user.id:
        raise NotOwner
    return product


@router.get("/productos", response_class=HTMLResponse)
def products_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    q = (request.query_params.get("q") or "").strip()
    category = request.query_params.get("categoria") or ""
    mine = Product.owner_id == current_user.id
    query = select(Product).where(mine).order_by(Product.active.desc(), Product.name)
    if q:
        like = f"%{q}%"
        query = query.where(or_(Product.name.ilike(like), Product.code.ilike(like)))
    if category:
        query = query.where(Product.category == category)
    products = db.scalars(query).all()
    categories = [c for c in db.scalars(
        select(Product.category).where(mine, Product.category.is_not(None)).distinct().order_by(Product.category)
    ).all() if c]
    inventory_value = db.scalar(select(func.coalesce(func.sum(Product.cost_price * Product.stock), 0))
                                .where(mine, Product.active.is_(True)))
    return render(request, "products.html", current_user=current_user, products=products,
                  categories=categories, category_choices=category_options(categories),
                  q=q, category=category, inventory_value=inventory_value)


@router.post("/productos")
def create_product(
    request: Request, name: str = Form(...), sale_price: str = Form(...), stock: str = Form("0"),
    code: str | None = Form(None), description: str | None = Form(None),
    category: str | None = Form(None), cost_price: str = Form("0"),
    min_stock: str = Form("5"), image_url: str | None = Form(None),
    offer_price: str | None = Form(None), featured: str | None = Form(None),
    image_file: UploadFile | None = File(None),
    brand: str | None = Form(None), model: str | None = Form(None),
    warranty: str | None = Form(None), highlights: str | None = Form(None),
    in_box: str | None = Form(None), spec_key: list[str] = Form([]),
    spec_value: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    current_user = require_admin(request, db)
    try:
        sale, cost, stock_value, min_value = product_form(name, sale_price, cost_price, stock, min_stock)
        offer = parse_offer(offer_price, sale)
        image = valid_image_url(image_url)
        photo = read_upload(image_file)
    except ValueError as error:
        return redirect("/productos", error=str(error))
    if clean(code) and db.scalar(select(Product).where(Product.code == clean(code))):
        return redirect("/productos", error="El código ya está registrado")
    product = Product(
        name=name.strip(), code=clean(code), description=clean(description),
        category=clean(category), cost_price=cost, sale_price=sale, stock=stock_value,
        min_stock=min_value, offer_price=offer, featured=bool(featured), owner_id=current_user.id,
    )
    apply_details(product, brand, model, warranty, highlights, in_box, spec_key, spec_value)
    db.add(product)
    db.flush()
    apply_image(product, photo, image)
    if stock_value:
        record_movement(db, product, "inicial", stock_value, current_user.display_name)
    db.commit()
    return redirect("/productos", ok="Producto guardado")


@router.post("/productos/{product_id}/editar")
def update_product(
    product_id: int, request: Request, name: str = Form(...), sale_price: str = Form(...),
    stock: str = Form(...), code: str | None = Form(None), description: str | None = Form(None),
    category: str | None = Form(None), cost_price: str = Form("0"),
    min_stock: str = Form("5"), image_url: str | None = Form(None),
    offer_price: str | None = Form(None), featured: str | None = Form(None),
    image_file: UploadFile | None = File(None), remove_image: str | None = Form(None),
    brand: str | None = Form(None), model: str | None = Form(None),
    warranty: str | None = Form(None), highlights: str | None = Form(None),
    in_box: str | None = Form(None), spec_key: list[str] = Form([]),
    spec_value: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    current_user = require_admin(request, db)
    try:
        product = own_product(db, product_id, current_user)
    except NotOwner:
        return redirect("/productos", error=NOT_YOURS)
    try:
        sale, cost, stock_value, min_value = product_form(name, sale_price, cost_price, stock, min_stock)
        offer = parse_offer(offer_price, sale)
        image = valid_image_url(image_url)
        photo = read_upload(image_file)
    except ValueError as error:
        return redirect("/productos", error=str(error))
    clean_code = clean(code)
    if clean_code and db.scalar(select(Product).where(Product.code == clean_code, Product.id != product_id)):
        return redirect("/productos", error="El código ya está registrado")
    product.name = name.strip()
    product.code = clean_code
    product.description = clean(description)
    product.category = clean(category)
    product.sale_price = sale
    product.cost_price = cost
    product.min_stock = min_value
    apply_image(product, photo, image, remove=bool(remove_image))
    product.offer_price = offer
    product.featured = bool(featured)
    apply_details(product, brand, model, warranty, highlights, in_box, spec_key, spec_value)
    if stock_value != product.stock:
        delta = stock_value - product.stock
        product.stock = stock_value
        record_movement(db, product, "ajuste", delta, current_user.display_name, note="Edición de producto")
    db.commit()
    return redirect("/productos", ok="Producto actualizado")


@router.get(UPLOADED_PREFIX + "{product_id}")
def product_photo(product_id: int, db: Session = Depends(get_db)):
    """Foto subida de un producto (pública: la usa la tienda)."""
    photo = db.scalar(select(ProductImage).where(ProductImage.product_id == product_id))
    if not photo:
        raise HTTPException(404, "Imagen no encontrada")
    return Response(photo.data, media_type=photo.content_type,
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.post("/productos/{product_id}/estado")
def toggle_product(product_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    try:
        product = own_product(db, product_id, current_user)
    except NotOwner:
        return redirect("/productos", error=NOT_YOURS)
    product.active = not product.active
    db.commit()
    return redirect("/productos", ok="Estado actualizado")


@router.post("/productos/{product_id}/eliminar")
def delete_product(product_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    try:
        product = own_product(db, product_id, current_user)
    except NotOwner:
        return redirect("/productos", error=NOT_YOURS)
    if product.sale_items:
        product.active = False
        db.commit()
        return redirect("/productos", ok="Producto desactivado para conservar el historial de ventas")
    db.execute(delete(Favorite).where(Favorite.product_id == product.id))
    db.execute(delete(CartItem).where(CartItem.product_id == product.id))
    db.delete(product)
    db.commit()
    return redirect("/productos", ok="Producto eliminado")


# ---------------------------------------------------------------- inventario

@router.get("/inventario", response_class=HTMLResponse)
def inventory_page(request: Request, db: Session = Depends(get_db)):
    current_user = require_admin(request, db)
    product_id = request.query_params.get("producto")
    query = select(InventoryMovement).options(selectinload(InventoryMovement.product)) \
        .join(Product).where(Product.owner_id == current_user.id) \
        .order_by(InventoryMovement.created_at.desc(), InventoryMovement.id.desc()).limit(100)
    selected = None
    if product_id and product_id.isdigit():
        selected = db.scalar(select(Product).where(Product.id == int(product_id),
                                                   Product.owner_id == current_user.id))
        query = query.where(InventoryMovement.product_id == int(product_id))
    movements = db.scalars(query).all()
    products = db.scalars(select(Product).where(Product.owner_id == current_user.id)
                          .order_by(Product.name)).all()
    return render(request, "inventory.html", current_user=current_user, movements=movements,
                  products=products, selected=selected)


@router.post("/inventario/movimiento")
def inventory_movement(
    request: Request, product_id: int = Form(...), movement_type: str = Form(...),
    quantity: int = Form(...), note: str | None = Form(None), unit_cost: str | None = Form(None),
    db: Session = Depends(get_db),
):
    current_user = require_admin(request, db)
    product = db.get(Product, product_id)
    if not product:
        return redirect("/inventario", error="Producto no encontrado")
    if product.owner_id != current_user.id:
        return redirect("/inventario", error=NOT_YOURS)
    try:
        new_cost = to_decimal(unit_cost) if clean(unit_cost) else None
        adjust_stock(db, product, movement_type, quantity, current_user.display_name,
                     note=clean(note), new_cost=new_cost)
    except ValueError as error:
        return redirect("/inventario", error=str(error))
    return redirect("/inventario", ok=f"Inventario actualizado: {product.name} ahora tiene {product.stock} uds.")
