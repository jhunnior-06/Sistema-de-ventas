"""Cada admin es una tienda aparte: solo ve y modifica sus propios productos."""
from sqlalchemy import select

from app.database import SessionLocal
from app.main import assign_orphan_products
from app.models import Product, User
from tests.conftest import create_product, login


def product_id(name):
    with SessionLocal() as db:
        return db.scalar(select(Product.id).where(Product.name == name))


def second_admin(admin):
    """El admin principal crea otra tienda y la sesión pasa a esa cuenta."""
    admin.post("/usuarios", data={"display_name": "Tienda Dos", "username": "tienda2",
                                  "password": "clave1234", "role": "admin"})
    create_product(admin, name="Polo del principal", code="P-1")
    admin.post("/salir")
    assert login(admin, "tienda2", "clave1234").headers["location"] == "/"
    return admin


def test_new_product_belongs_to_its_admin(admin):
    create_product(admin, name="Gorra")
    with SessionLocal() as db:
        product = db.scalar(select(Product).where(Product.name == "Gorra"))
        assert product.owner.username == "admin"


def test_admin_does_not_see_other_admins_products(admin):
    client = second_admin(admin)
    create_product(client, name="Zapatilla propia", code="Z-1")
    page = client.get("/productos").text
    assert "Zapatilla propia" in page
    assert "Polo del principal" not in page
    assert "Polo del principal" not in client.get("/inventario").text
    assert "Polo del principal" not in client.get("/ventas").text
    names = [p["name"] for p in client.get("/api/productos").json()]
    assert names == ["Zapatilla propia"]


def test_admin_cannot_modify_other_admins_products(admin):
    client = second_admin(admin)
    other = product_id("Polo del principal")
    attempts = [
        (f"/productos/{other}/editar", {"name": "Hackeado", "sale_price": "1", "stock": "0"}),
        (f"/productos/{other}/estado", {}),
        (f"/productos/{other}/eliminar", {}),
    ]
    for url, data in attempts:
        response = client.post(url, data=data, follow_redirects=False)
        assert "error=" in response.headers["location"], url
    response = client.post("/inventario/movimiento", data={
        "product_id": other, "movement_type": "salida", "quantity": 5}, follow_redirects=False)
    assert "error=" in response.headers["location"]
    response = client.post("/api/ventas", json={
        "payment_method": "Efectivo", "items": [{"product_id": other, "quantity": 1}]})
    assert response.status_code == 403
    with SessionLocal() as db:
        product = db.get(Product, other)
        assert (product.name, product.active, product.stock) == ("Polo del principal", True, 10)


def test_store_still_shows_products_of_every_admin(admin):
    client = second_admin(admin)
    create_product(client, name="Zapatilla propia", code="Z-1")
    client.post("/salir")
    page = client.get("/tienda").text
    assert "Zapatilla propia" in page and "Polo del principal" in page


def test_products_without_owner_go_to_main_admin(admin):
    create_product(admin, name="Producto viejo")
    with SessionLocal() as db:
        db.get(Product, product_id("Producto viejo")).owner_id = None
        db.commit()
    assign_orphan_products()
    with SessionLocal() as db:
        owner = db.scalar(select(User).join(Product, Product.owner_id == User.id)
                          .where(Product.name == "Producto viejo"))
        assert owner.username == "admin"
