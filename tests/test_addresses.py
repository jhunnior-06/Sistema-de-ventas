"""Direcciones detalladas tipo marketplace: varias por cliente y obligatorias para envíos."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import CustomerAddress, Product, Sale
from tests.conftest import ADDRESS, add_address, create_product


def new_customer(username):
    client = TestClient(app)
    client.post("/registro", data={"display_name": username.title(), "username": username,
                                   "password": "clave1234", "phone": "999111222"})
    return client


def buy(client, delivery="delivery", address_id=None):
    with SessionLocal() as db:
        product_id = db.scalar(select(Product.id))
    return client.post("/api/compras", json={
        "items": [{"product_id": product_id, "quantity": 1}], "delivery_method": delivery,
        "address_id": address_id, "contact_phone": "999111222", "contact_email": "ana@correo.pe"})


def test_address_needs_every_detail(admin):
    ana = new_customer("ana")
    for field in ("reference", "district", "recipient_phone", "street"):
        response = ana.post("/mis-direcciones", data={**ADDRESS, field: ""}, follow_redirects=False)
        assert "error=" in response.headers["location"], field
    response = ana.post("/mis-direcciones", data={**ADDRESS, "department": "Narnia"}, follow_redirects=False)
    assert "error=" in response.headers["location"]
    add_address(ana)
    page = ana.get("/mis-direcciones").text
    assert "Av. Larco 345" in page and "Frente al parque Kennedy" in page and "Principal" in page


def test_several_addresses_and_default(admin):
    ana = new_customer("ana")
    home = add_address(ana)
    work = add_address(ana, label="Trabajo", street="Jr. Lampa 500", district="Cercado de Lima")
    ana.post(f"/mis-direcciones/{work}/principal")
    with SessionLocal() as db:
        assert db.get(CustomerAddress, work).is_default and not db.get(CustomerAddress, home).is_default
    ana.post(f"/mis-direcciones/{work}/eliminar")
    with SessionLocal() as db:
        assert db.get(CustomerAddress, home).is_default
    assert new_customer("luis").post(f"/mis-direcciones/{home}/eliminar").status_code == 404


def test_delivery_requires_own_detailed_address_pickup_does_not(admin):
    create_product(admin)
    ana, luis = new_customer("ana"), new_customer("luis")
    assert buy(ana).status_code == 400
    luis_address = add_address(luis)
    assert buy(ana, address_id=luis_address).status_code == 400  # No puede usar la de otro.
    assert buy(ana, delivery="recojo").status_code == 200

    address_id = add_address(ana, lat="-12.1211", lng="-77.0297")
    response = buy(ana, address_id=address_id)
    assert response.status_code == 200
    with SessionLocal() as db:
        sale = db.get(Sale, response.json()["id"])
        assert sale.recipient_name == "Ana Torres"
        assert "Miraflores" in sale.shipping_address and "Frente al parque Kennedy" in sale.shipping_address
        assert (sale.shipping_lat, sale.shipping_lng) == (-12.1211, -77.0297)
    detail = admin.get(f"/historial/{sale.id}").text
    assert "Ana Torres" in detail and "-12.1211,-77.0297" in detail


def test_country_department_province_and_district_are_separate(admin):
    ana = new_customer("ana")
    response = ana.post("/mis-direcciones", data={**ADDRESS, "province": "Arequipa"}, follow_redirects=False)
    assert "error=" in response.headers["location"]  # Arequipa no es provincia de Lima.
    response = ana.post("/mis-direcciones", data={**ADDRESS, "country": "Chile"}, follow_redirects=False)
    assert "error=" in response.headers["location"]
    add_address(ana, department="Callao", province="Callao", district="__otro", district_other="Nuevo Distrito")
    with SessionLocal() as db:
        address = db.scalar(select(CustomerAddress))
        assert (address.country, address.district) == ("Perú", "Nuevo Distrito")
        assert address.full_text.endswith("Callao, Callao, Perú. Ref.: Frente al parque Kennedy")
    assert ana.get("/static/data/ubigeo-peru.json").json()["Lima"]["Lima"][0] == "Ancon"
