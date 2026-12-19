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


def test_foreign_address_uses_its_own_divisions_and_phone_code(admin):
    ana = new_customer("ana")
    chile = {"recipient_name": "Ana Soto", "recipient_phone": "912345678", "recipient_phone_country": "CL",
             "country": "CL", "region": "Región Metropolitana", "city": "Santiago", "locality": "Providencia",
             "postal_code": "7500000", "street": "Av. Providencia 1234", "reference": "Edificio azul"}
    response = ana.post("/mis-direcciones", data=chile, follow_redirects=False)
    assert "error" not in response.headers["location"], response.headers["location"]
    with SessionLocal() as db:
        address = db.scalar(select(CustomerAddress))
        assert (address.country, address.department, address.province, address.district) == (
            "Chile", "Región Metropolitana", "Santiago", "Providencia")
        assert address.recipient_phone == "+56 912345678"
        assert "7500000, Chile" in address.full_text
    # Un celular con la cantidad de dígitos de otro país se rechaza.
    response = ana.post("/mis-direcciones", data={**chile, "recipient_phone": "12345"}, follow_redirects=False)
    assert "error=" in response.headers["location"]


def test_phone_rules_by_country():
    import pytest

    from app.geo import parse_phone, split_phone, whatsapp_digits
    assert parse_phone("PE", "987 654 321") == "+51 987654321"
    assert parse_phone("AR", "11 2345 6789") == "+54 1123456789"
    assert parse_phone(None, "+56 9 1234 5678") == "+56 912345678"
    assert split_phone("+591 71234567") == ("BO", "71234567")
    assert whatsapp_digits("+51 987654321") == "51987654321"
    for country, number in (("PE", "87654321"), ("PE", "187654321"), ("CL", "1234"), ("XX", "+999 123")):
        with pytest.raises(ValueError):
            parse_phone(country, number)


def test_checkout_accepts_foreign_phone(admin):
    create_product(admin)
    ana = new_customer("ana")
    with SessionLocal() as db:
        product_id = db.scalar(select(Product.id))
    response = ana.post("/api/compras", json={
        "items": [{"product_id": product_id, "quantity": 1}], "delivery_method": "recojo",
        "contact_phone": "55 1234 5678", "contact_phone_country": "MX", "contact_email": "ana@correo.mx"})
    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        assert db.get(Sale, response.json()["id"]).contact_phone == "+52 5512345678"
