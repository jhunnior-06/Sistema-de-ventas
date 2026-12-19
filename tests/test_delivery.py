"""Contacto y entregas: WhatsApp de cada tienda, datos obligatorios del cliente,
rastreo por courier, entrega cercana por WhatsApp y motorizado en Google Maps."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Product, Sale
from tests.conftest import add_address, create_product

PASSWORD = "clave1234"


def new_customer(username="ana"):
    client = TestClient(app)
    client.post("/registro", data={"display_name": username.title(), "username": username,
                                   "password": PASSWORD, "phone": "999111222"})
    return client


def order(client, product_id, **contact):
    data = {"items": [{"product_id": product_id, "quantity": 1}], "delivery_method": "delivery",
            "address_id": add_address(client, lat="-12.1211", lng="-77.0297"), "contact_phone": "999111222",
            "contact_email": "ana@correo.pe"}
    data.update(contact)
    return client.post("/api/compras", json=data)


def first_product():
    with SessionLocal() as db:
        return db.scalar(select(Product.id))


def test_checkout_requires_phone_and_email(admin):
    create_product(admin)
    ana = new_customer()
    assert order(ana, first_product(), contact_email="").status_code == 400
    assert order(ana, first_product(), contact_email="no-es-correo").status_code == 400
    assert order(ana, first_product(), contact_phone="12").status_code == 400
    response = order(ana, first_product())
    assert response.status_code == 200
    detail = admin.get(f"/historial/{response.json()['id']}").text
    assert "ana@correo.pe" in detail and "999111222" in detail


def test_each_store_uses_its_own_whatsapp(admin):
    admin.post("/cuenta/datos", data={"display_name": "Admin", "store_name": "Tienda Central",
                                      "store_whatsapp": "987 654 321"})
    create_product(admin)
    page = TestClient(app).get(f"/producto/{first_product()}").text
    assert "wa.me/51987654321" in page and "Tienda Central" in page


def test_nearby_delivery_is_coordinated_by_whatsapp(admin):
    admin.post("/cuenta/datos", data={"display_name": "Admin", "store_whatsapp": "987654321"})
    create_product(admin)
    ana = new_customer()
    sale_id = order(ana, first_product()).json()["id"]
    admin.post(f"/historial/{sale_id}/avanzar")
    response = admin.post(f"/historial/{sale_id}/avanzar", data={
        "carrier": "Entrega cercana (coordinada por WhatsApp)"}, follow_redirects=False)
    assert "error" not in response.headers["location"]
    page = ana.get(f"/mis-pedidos/{sale_id}").text
    assert "Coordinar por WhatsApp" in page and "wa.me/51987654321" in page


def test_courier_shares_live_location_on_google_maps(admin):
    create_product(admin)
    ana = new_customer()
    sale_id = order(ana, first_product()).json()["id"]
    admin.post(f"/historial/{sale_id}/avanzar")
    admin.post(f"/historial/{sale_id}/avanzar", data={"carrier": "Motorizado / reparto propio"})
    with SessionLocal() as db:
        token = db.get(Sale, sale_id).courier_token
    assert token and f"/reparto/{token}" in admin.get(f"/historial/{sale_id}").text

    rider = TestClient(app)
    assert "Compartir mi ubicación" in rider.get(f"/reparto/{token}").text
    assert rider.get("/reparto/token-falso").status_code == 404
    assert ana.get(f"/api/pedidos/{sale_id}/ubicacion").json()["lat"] is None
    assert rider.post(f"/api/reparto/{token}/ubicacion", json={"lat": 200, "lng": 0}).status_code == 422
    assert rider.post(f"/api/reparto/{token}/ubicacion", json={"lat": -12.0464, "lng": -77.0428}).status_code == 200

    position = ana.get(f"/api/pedidos/{sale_id}/ubicacion").json()
    assert (position["live"], position["lat"], position["lng"]) == (True, -12.0464, -77.0428)
    page = ana.get(f"/mis-pedidos/{sale_id}").text
    assert "maps.google.com/maps?q=-12.0464,-77.0428" in page
    assert new_customer("otro").get(f"/api/pedidos/{sale_id}/ubicacion").status_code == 404

    admin.post(f"/historial/{sale_id}/avanzar", data={"payment_method": "Efectivo"})
    assert rider.post(f"/api/reparto/{token}/ubicacion", json={"lat": -12, "lng": -77}).status_code == 409
    assert ana.get(f"/api/pedidos/{sale_id}/ubicacion").json()["live"] is False
