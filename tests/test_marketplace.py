"""Marketplace: tiendas que se registran solas, aprobación del dueño, pedidos
separados por tienda, comisión de la plataforma y datos privados de cada tienda."""
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Customer, Product, Sale, User
from tests.conftest import create_product

PASSWORD = "clave1234"


def product_id(name):
    with SessionLocal() as db:
        return db.scalar(select(Product.id).where(Product.name == name))


def user(username):
    with SessionLocal() as db:
        return db.scalar(select(User).where(User.username == username))


def open_store(username, store_name):
    client = TestClient(app)
    response = client.post("/abrir-tienda", data={
        "store_name": store_name, "display_name": username.title(), "username": username,
        "password": PASSWORD, "store_whatsapp": "987654321"}, follow_redirects=False)
    assert response.headers["location"].startswith("/productos"), response.headers["location"]
    return client


def customer(username="ana"):
    client = TestClient(app)
    client.post("/registro", data={"display_name": username.title(), "username": username,
                                   "password": PASSWORD, "phone": "999111222"})
    return client


def buy(client, *items):
    return client.post("/api/compras", json={
        "items": [{"product_id": pid, "quantity": qty} for pid, qty in items],
        "delivery_method": "recojo", "contact_phone": "999111222", "contact_email": "cliente@correo.pe"})


def test_new_store_waits_for_approval_and_can_be_suspended(admin):
    shop = open_store("modaq", "Moda Quispe")
    assert user("modaq").store_status == "pendiente"
    assert "en revisión" in shop.get("/productos").text
    create_product(shop, name="Casaca", code="C-1")
    casaca = product_id("Casaca")

    visitor = TestClient(app)
    assert "Casaca" not in visitor.get("/tienda").text
    assert visitor.get(f"/producto/{casaca}").status_code == 404
    pos = shop.post("/api/ventas", json={"payment_method": "Efectivo",
                                         "items": [{"product_id": casaca, "quantity": 1}]})
    assert pos.status_code == 403

    assert "Moda Quispe" in admin.get("/tiendas").text
    admin.post(f"/tiendas/{user('modaq').id}/aprobar")
    page = visitor.get(f"/producto/{casaca}").text
    assert "Vendido por" in page and "Moda Quispe" in page
    assert "Casaca" in visitor.get(f"/tienda?tienda={user('modaq').id}").text

    admin.post(f"/tiendas/{user('modaq').id}/suspender")
    assert "Casaca" not in visitor.get("/tienda").text
    assert "suspendida" in shop.get("/productos").text


def test_only_platform_owner_manages_stores_and_settings(admin):
    shop = open_store("tiendab", "Tienda B")
    for path in ("/tiendas", "/configuracion"):
        response = shop.get(path, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/"
    response = shop.post(f"/tiendas/{user('admin').id}/suspender", follow_redirects=False)
    assert response.headers["location"] == "/"
    owner_id = user("admin").id
    assert "error=" in admin.post(f"/tiendas/{owner_id}/suspender", follow_redirects=False).headers["location"]


def test_cart_with_two_stores_creates_one_order_per_store_with_commission(admin):
    response = admin.post("/configuracion", data={"name": "Mi Plataforma", "commission": "10"},
                          follow_redirects=False)
    assert "error" not in response.headers["location"]
    create_product(admin, name="Polo principal", code="P-1", sale_price="100")
    shop = open_store("modaq", "Moda Quispe")
    create_product(shop, name="Casaca", code="C-1", sale_price="50")
    admin.post(f"/tiendas/{user('modaq').id}/aprobar")

    ana = customer()
    response = buy(ana, (product_id("Polo principal"), 1), (product_id("Casaca"), 2))
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["orders"]) == 2 and data["redirect_url"] == "/mis-pedidos?nuevo=1"
    with SessionLocal() as db:
        sales = {s.store_id: s for s in db.scalars(select(Sale))}
    owner, shop_id = user("admin").id, user("modaq").id
    assert (sales[owner].total, sales[owner].commission) == (Decimal("100.00"), Decimal("10.00"))
    assert (sales[shop_id].total, sales[shop_id].commission) == (Decimal("100.00"), Decimal("10.00"))
    assert "Moda Quispe" in ana.get("/mis-pedidos").text

    # Cada tienda ve solo su pedido.
    shop_orders, owner_orders = shop.get("/pedidos").text, admin.get("/pedidos").text
    assert sales[shop_id].invoice_number in shop_orders
    assert sales[owner].invoice_number not in shop_orders
    assert sales[owner].invoice_number in owner_orders
    assert sales[shop_id].invoice_number not in owner_orders
    assert shop.get(f"/historial/{sales[owner].id}").status_code == 404
    assert shop.get(f"/comprobante/{sales[owner].id}").status_code == 404
    assert shop.post(f"/historial/{sales[owner].id}/avanzar").status_code == 404
    assert sales[owner].invoice_number not in shop.get("/historial").text

    tiendas = admin.get("/tiendas").text
    assert "S/ 20.00" in tiendas or "20.00" in tiendas


def test_commission_must_be_a_valid_percentage(admin):
    for value in ("abc", "-1", "80"):
        response = admin.post("/configuracion", data={"name": "X", "commission": value}, follow_redirects=False)
        assert "error=" in response.headers["location"], value


def test_stores_keep_customers_and_sellers_private(admin):
    shop = open_store("tiendab", "Tienda B")
    shop.post("/clientes", data={"name": "Cliente de B"})
    admin.post("/clientes", data={"name": "Cliente del principal"})
    assert "Cliente del principal" not in shop.get("/clientes").text
    assert "Cliente de B" not in admin.get("/clientes").text
    with SessionLocal() as db:
        principal_customer = db.scalar(select(Customer.id).where(Customer.name == "Cliente del principal"))
    assert shop.get(f"/clientes/{principal_customer}").status_code == 404

    # Una tienda solo crea vendedores para sí misma y no ve otras cuentas.
    response = shop.post("/usuarios", data={"display_name": "Otro admin", "username": "otro",
                                            "password": PASSWORD, "role": "admin"}, follow_redirects=False)
    assert "error=" in response.headers["location"]
    shop.post("/usuarios", data={"display_name": "Caja B", "username": "cajab",
                                 "password": PASSWORD, "role": "user"})
    page = shop.get("/usuarios").text
    assert "<td>cajab</td>" in page and "<td>admin</td>" not in page
    assert shop.post(f"/usuarios/{user('admin').id}/estado").status_code == 404
    assert user("cajab").store_id == user("tiendab").id

    # El vendedor de la tienda B solo vende productos de B.
    create_product(admin, name="Polo principal", code="P-1")
    seller = TestClient(app)
    seller.post("/login", data={"username": "cajab", "password": PASSWORD})
    assert "Polo principal" not in seller.get("/ventas").text


def test_old_data_moves_to_platform_owner(admin):
    from app.main import setup_marketplace
    with SessionLocal() as db:
        db.add(Customer(name="Cliente antiguo"))
        db.commit()
    setup_marketplace()
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.username == "admin"))
        assert owner.is_owner and owner.store_status == "aprobada"
        old = db.scalar(select(Customer).where(Customer.name == "Cliente antiguo"))
        assert old.store_id == owner.id
