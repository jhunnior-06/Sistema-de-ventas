"""Un cliente abre su tienda con la misma cuenta (como en Mercado Libre)."""
from sqlalchemy import select

from app.database import SessionLocal
from app.models import CartItem, Favorite, Sale
from tests.conftest import create_product
from tests.test_marketplace import buy, customer, product_id, user


def test_customer_opens_store_with_same_account_and_keeps_shopping(admin):
    create_product(admin, name="Polo del principal", code="P-1")
    polo = product_id("Polo del principal")
    ana = customer("ana")
    assert "Vende en" in ana.get("/tienda").text
    assert "Abrir mi tienda" in ana.get("/cuenta").text
    assert buy(ana, (polo, 1)).status_code == 200
    ana.put("/api/mi-cuenta/favoritos", json={"ids": [polo]})

    form = ana.get("/abrir-tienda").text
    assert 'name="username"' not in form and "misma cuenta" in form
    response = ana.post("/abrir-tienda", data={"store_name": "Ana Store", "store_whatsapp": "987654321"},
                        follow_redirects=False)
    assert response.headers["location"].startswith("/productos")
    account = user("ana")
    assert (account.role, account.store_status, account.store_name) == ("admin", "pendiente", "Ana Store")
    assert "en revisión" in ana.get("/productos").text

    # Conserva sus pedidos y favoritos y puede seguir comprando.
    assert ana.get("/mis-pedidos").status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(Sale).where(Sale.customer.has(user_id=account.id))) is not None
        assert db.scalar(select(Favorite).where(Favorite.user_id == account.id)) is not None
    assert buy(ana, (polo, 1)).status_code == 200

    # Su propio producto no lo puede comprar; el dueño aprueba la tienda.
    create_product(ana, name="Bolso de Ana", code="B-1")
    admin.post(f"/tiendas/{account.id}/aprobar")
    assert user("ana").store_status == "aprobada"
    own = buy(ana, (product_id("Bolso de Ana"), 1))
    assert own.status_code == 400 and "propia tienda" in own.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(CartItem).where(CartItem.user_id == account.id)) is None


def test_owner_can_reject_a_store_request(admin):
    ana = customer("ana")
    ana.post("/abrir-tienda", data={"store_name": "Ana Store", "store_whatsapp": "987654321"})
    account = user("ana")
    admin.post(f"/tiendas/{account.id}/rechazar")
    assert user("ana").store_status == "rechazada"
    assert "fue rechazada" in ana.get("/productos").text
    assert ana.get("/mis-pedidos").status_code == 200
