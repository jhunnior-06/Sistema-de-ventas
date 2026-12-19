from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app, reset_admin_password
from app.models import InventoryMovement, Product, Sale
from tests.conftest import add_address, create_product, login


def product(name="Polo") -> Product:
    with SessionLocal() as db:
        return db.scalar(select(Product).where(Product.name == name))


def register_customer(client, username="maria"):
    response = client.post("/registro", data={
        "display_name": "María Quispe", "username": username, "password": "secreto123", "phone": "999111222",
    }, follow_redirects=False)
    assert response.status_code == 303
    return response


def test_public_store_pages_load_without_login(client):
    for path in ["/", "/tienda", "/carrito", "/favoritos", "/login", "/registro", "/admin"]:
        assert client.get(path).status_code == 200, path
    assert client.get("/producto/999").status_code == 404


def test_admin_pages_render(admin):
    create_product(admin)
    for path in ["/", "/productos", "/inventario", "/clientes", "/usuarios", "/ventas",
                 "/historial", "/pedidos", "/reportes", "/cuenta", "/reportes/ventas.csv"]:
        assert admin.get(path).status_code == 200, path


def test_customer_cannot_access_admin(client):
    register_customer(client)
    response = client.get("/productos", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/tienda"
    assert client.post("/api/ventas", json={"items": [{"product_id": 1, "quantity": 1}]}).status_code == 403


def test_pos_sale_discounts_stock_and_can_be_cancelled(admin):
    create_product(admin, offer_price="40")
    p = product()
    response = admin.post("/api/ventas", json={
        "customer_name": "Juan", "payment_method": "Efectivo", "discount": "5",
        "items": [{"product_id": p.id, "quantity": 2}, {"product_id": p.id, "quantity": 1}],
    })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["invoice_number"].startswith("V-")
    assert data["total"] == 115.0  # 3 × 40 (oferta) − 5
    assert product().stock == 7

    assert admin.get(f"/historial/{data['id']}").status_code == 200
    assert admin.get(f"/comprobante/{data['id']}").status_code == 200
    admin.post(f"/historial/{data['id']}/anular", data={"reason": "Prueba"})
    assert product().stock == 10
    with SessionLocal() as db:
        assert db.get(Sale, data["id"]).status == "anulada"
        types = [m.movement_type for m in db.scalars(select(InventoryMovement)).all()]
    assert types == ["inicial", "venta", "anulacion"]


def test_sale_rejects_more_than_stock_even_with_repeated_lines(admin):
    create_product(admin, stock="3")
    p = product()
    response = admin.post("/api/ventas", json={"items": [
        {"product_id": p.id, "quantity": 2}, {"product_id": p.id, "quantity": 2}]})
    assert response.status_code == 400
    assert product().stock == 3


def test_web_order_flow_with_tracking(client):
    admin_client = TestClient(app)
    login(admin_client, "admin", "admin12345")
    create_product(admin_client)
    p = product()

    register_customer(client)
    assert client.post("/api/compras", json={
        "items": [{"product_id": p.id, "quantity": 1}], "delivery_method": "delivery",
    }).status_code == 400  # Falta dirección y teléfono.
    response = client.post("/api/compras", json={
        "items": [{"product_id": p.id, "quantity": 2}], "delivery_method": "delivery",
        "address_id": add_address(client), "contact_phone": "999111222", "contact_email": "cliente@correo.pe",
    })
    assert response.status_code == 200, response.text
    order = response.json()
    assert order["invoice_number"].startswith("P-")
    assert order["redirect_url"] == f"/mis-pedidos/{order['id']}?nuevo=1"
    assert client.get(order["redirect_url"]).status_code == 200
    assert client.get("/mis-pedidos").status_code == 200

    with SessionLocal() as db:
        sale = db.get(Sale, order["id"])
        assert (sale.status, sale.payment_status, sale.payment_provider) == ("pendiente", "pendiente", "manual")
        assert sale.customer_id is not None

    admin_client.post(f"/historial/{order['id']}/avanzar")
    # Un envío a domicilio no sale "En camino" sin empresa y número de rastreo.
    response = admin_client.post(f"/historial/{order['id']}/avanzar", data={"carrier": "Olva Courier"},
                                 follow_redirects=False)
    assert "error=" in response.headers["location"]
    shipping = {"carrier": "Olva Courier", "tracking_number": "OLV-123", "payment_method": "Yape / Plin"}
    for expected in ["enviada", "completada"]:
        admin_client.post(f"/historial/{order['id']}/avanzar", data=shipping)
        with SessionLocal() as db:
            assert db.get(Sale, order["id"]).status == expected
    tracking = client.get(f"/mis-pedidos/{order['id']}").text
    assert "Olva Courier" in tracking and "OLV-123" in tracking and "17track" in tracking
    assert "Recibimos tu pedido" in tracking and "Entregado" in tracking
    with SessionLocal() as db:
        sale = db.get(Sale, order["id"])
        assert sale.payment_status == "pagado" and sale.payment_method == "Yape / Plin"

    # Otro cliente no puede ver el pedido.
    other = TestClient(app)
    register_customer(other, "pedro")
    assert other.get(f"/mis-pedidos/{order['id']}").status_code == 404
    assert other.get(f"/comprobante/{order['id']}").status_code == 404


def test_customer_can_cancel_pending_order(client):
    admin_client = TestClient(app)
    login(admin_client, "admin", "admin12345")
    create_product(admin_client)
    p = product()
    register_customer(client)
    order = client.post("/api/compras", json={
        "items": [{"product_id": p.id, "quantity": 4}], "delivery_method": "recojo",
        "contact_phone": "999111222", "contact_email": "cliente@correo.pe",
    }).json()
    assert product().stock == 6
    client.post(f"/mis-pedidos/{order['id']}/cancelar")
    assert product().stock == 10


def test_reviews_one_per_customer_and_verified_purchase(client):
    admin_client = TestClient(app)
    login(admin_client, "admin", "admin12345")
    create_product(admin_client)
    p = product()
    register_customer(client)
    client.post("/api/compras", json={"items": [{"product_id": p.id, "quantity": 1}],
                                      "delivery_method": "recojo", "contact_phone": "999111222",
                                      "contact_email": "cliente@correo.pe"})
    client.post(f"/producto/{p.id}/resena", data={"rating": "5", "comment": "¡Excelente!"})
    response = client.post(f"/producto/{p.id}/resena", data={"rating": "1"}, follow_redirects=False)
    assert "error" in response.headers["location"]
    page = client.get(f"/producto/{p.id}").text
    assert "¡Excelente!" in page and "Compra verificada" in page


def test_offer_must_be_lower_than_price(admin):
    response = admin.post("/productos", data={"name": "X", "sale_price": "10", "offer_price": "12", "stock": "1"},
                          follow_redirects=False)
    assert "error" in response.headers["location"]


def test_inventory_movements(admin):
    create_product(admin)
    p = product()
    admin.post("/inventario/movimiento", data={"product_id": p.id, "movement_type": "entrada",
                                               "quantity": 5, "unit_cost": "18"})
    assert product().stock == 15 and product().cost_price == Decimal("18.00")
    admin.post("/inventario/movimiento", data={"product_id": p.id, "movement_type": "salida", "quantity": 3})
    assert product().stock == 12
    admin.post("/inventario/movimiento", data={"product_id": p.id, "movement_type": "ajuste", "quantity": 20})
    assert product().stock == 20
    response = admin.post("/inventario/movimiento", data={"product_id": p.id, "movement_type": "salida",
                                                          "quantity": 99}, follow_redirects=False)
    assert "error" in response.headers["location"] and product().stock == 20


def test_login_next_only_allows_internal_paths(client):
    register_customer(client)
    client.post("/salir")
    response = client.post("/login", data={"username": "maria", "password": "secreto123",
                                           "next": "//evil.example"}, follow_redirects=False)
    assert response.headers["location"] == "/tienda"
    client.post("/salir")
    response = client.post("/login", data={"username": "maria", "password": "secreto123",
                                           "next": "/carrito"}, follow_redirects=False)
    assert response.headers["location"] == "/carrito"


def test_seller_role_permissions(admin):
    admin.post("/usuarios", data={"display_name": "Vendedor", "username": "vende", "password": "vende1234",
                                  "role": "user"})
    seller = TestClient(app)
    response = login(seller, "vende", "vende1234")
    assert response.headers["location"] == "/ventas"
    assert seller.get("/ventas").status_code == 200
    assert seller.get("/historial").status_code == 200
    assert seller.get("/productos", follow_redirects=False).status_code == 303
    assert seller.get("/reportes", follow_redirects=False).status_code == 303


def test_history_total_excludes_cancelled(admin):
    create_product(admin)
    p = product()
    first = admin.post("/api/ventas", json={"items": [{"product_id": p.id, "quantity": 1}]}).json()
    admin.post("/api/ventas", json={"items": [{"product_id": p.id, "quantity": 2}]})
    admin.post(f"/historial/{first['id']}/anular")
    page = admin.get("/historial").text
    assert "S/ 100.00" in page  # Solo la segunda venta (2 × 50).


def test_single_login_sends_each_role_to_its_area(admin):
    """Un solo formulario de acceso: el rol de la cuenta decide a dónde entra."""
    admin.post("/usuarios", data={"display_name": "Vendedor", "username": "vende", "password": "vende1234",
                                  "role": "user"})
    admin.post("/salir")
    for username, password, home in [("admin", "admin12345", "/"), ("vende", "vende1234", "/ventas")]:
        response = admin.post("/login", data={"username": username, "password": password}, follow_redirects=False)
        assert response.headers["location"] == home, username
        admin.post("/salir")
    register_customer(admin)
    admin.post("/salir")
    response = admin.post("/login", data={"username": "maria", "password": "secreto123"}, follow_redirects=False)
    assert response.headers["location"] == "/tienda"


def test_login_page_has_no_role_tabs_and_keeps_destination(client):
    page = client.get("/login").text
    assert "auth-tabs" not in page and "Crear cuenta</a>" in page
    assert client.get("/admin", follow_redirects=False).headers["location"] == "/login"
    response = client.get("/productos", follow_redirects=False)
    assert response.headers["location"] == "/login?next=/productos"


def test_admin_reset_password_recovers_access(client, monkeypatch):
    monkeypatch.setenv("ADMIN_RESET_PASSWORD", "nueva-clave-123")
    reset_admin_password()

    assert login(client, "admin", "admin12345").headers["location"] != "/"
    response = login(client, "admin", "nueva-clave-123")
    assert response.status_code == 303 and response.headers["location"] == "/"


def test_admin_reset_password_ignores_short_or_missing_value(client, monkeypatch):
    monkeypatch.delenv("ADMIN_RESET_PASSWORD", raising=False)
    reset_admin_password()
    monkeypatch.setenv("ADMIN_RESET_PASSWORD", "corta")
    reset_admin_password()

    response = login(client, "admin", "admin12345")
    assert response.status_code == 303 and response.headers["location"] == "/"


def test_catalog_shows_products_in_3d(admin):
    create_product(admin)
    p = product()
    assert "/static/js/tilt3d.js" in admin.get("/tienda").text
    page = admin.get(f"/producto/{p.id}").text
    assert "data-viewer-3d" in page and "Vista 3D" in page
    assert admin.get("/static/js/tilt3d.js").status_code == 200
