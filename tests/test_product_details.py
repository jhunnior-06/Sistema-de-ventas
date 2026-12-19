"""Ficha del producto ordenada como en Amazon/AliExpress."""
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Product
from app.product_details import parse_description
from tests.conftest import create_product


def product_id(name):
    with SessionLocal() as db:
        return db.scalar(select(Product.id).where(Product.name == name))


def test_seller_fills_structured_sheet(admin):
    create_product(
        admin, name="Audífonos X", brand="Sony", model="WH-CH520", warranty="6 meses",
        highlights="• Sonido envolvente: bajos potentes\nBatería de 30 horas\n\n",
        in_box="Audífonos\nCable USB-C",
        spec_key=["Color", "Peso", ""], spec_value=["Negro", "180 g", "ignorado"],
    )
    pid = product_id("Audífonos X")
    page = admin.get(f"/producto/{pid}").text
    assert "Acerca de este artículo" in page
    assert "<b>Sonido envolvente:</b> bajos potentes" in page
    for text in ("<th>Marca</th><td>Sony</td>", "<th>Modelo</th><td>WH-CH520</td>",
                 "<th>Color</th><td>Negro</td>", "<th>Peso</th><td>180 g</td>",
                 "<th>Garantía</th><td>6 meses</td>", "Qué incluye", "Cable USB-C"):
        assert text in page, text
    details = admin.get(f"/api/tienda/productos?ids={pid}").json()[0]["details"]
    assert details["specs"] == [["Marca", "Sony"], ["Modelo", "WH-CH520"], ["Color", "Negro"], ["Peso", "180 g"]]
    assert details["in_box"] == ["Audífonos", "Cable USB-C"]
    # El formulario de edición conserva las especificaciones guardadas.
    assert 'value="180 g"' in admin.get("/productos").text


def test_old_free_text_description_is_organized():
    intro, bullets, in_box = parse_description(
        "Audífonos inalámbricos.\n\nDisfruta tu música.\n\n✨ Características principales:\n"
        "• Sonido envolvente: Bajos potentes\n• Micrófono integrado: Llamadas claras\n\n"
        "📦 Incluye: Audífonos, cable de carga y manual de usuario."
    )
    assert intro == "Audífonos inalámbricos.\n\nDisfruta tu música."
    assert bullets == ["Sonido envolvente: Bajos potentes", "Micrófono integrado: Llamadas claras"]
    assert in_box == ["Audífonos", "Cable de carga", "Manual de usuario"]


def test_phone_field_gets_its_own_row(client):
    css = client.get("/static/css/app.css").text
    assert ".grid-2:has(.phone-field)" in css
