"""Favoritos y carrito guardados por cuenta: cada cliente ve solo los suyos."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Product
from tests.conftest import create_product, login


def product_id(name: str) -> int:
    with SessionLocal() as db:
        return db.scalar(select(Product.id).where(Product.name == name))


def customer(username: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/registro", data={
        "display_name": username.title(), "username": username, "password": "secreto123", "phone": "999111222",
    }, follow_redirects=False)
    assert response.status_code == 303
    return client


def test_each_account_sees_only_its_favorites_and_cart(admin):
    create_product(admin, name="Audífonos")
    create_product(admin, name="Polo")
    audifonos, polo = product_id("Audífonos"), product_id("Polo")

    maria = customer("maria")
    assert maria.put("/api/mi-cuenta/favoritos", json={"ids": [audifonos]}).status_code == 200
    assert maria.put("/api/mi-cuenta/carrito", json={"items": {str(polo): 2}}).status_code == 200

    jose = customer("jose")
    data = jose.get("/api/mi-cuenta/tienda").json()
    assert data == {"favorites": [], "cart": {}}

    # María vuelve a entrar (en otro dispositivo) y encuentra lo suyo.
    maria_again = TestClient(app)
    login(maria_again, "maria", "secreto123")
    assert maria_again.get("/api/mi-cuenta/tienda").json() == {"favorites": [audifonos], "cart": {str(polo): 2}}

    # Quitar un favorito y vaciar el carrito.
    maria_again.put("/api/mi-cuenta/favoritos", json={"ids": []})
    maria_again.put("/api/mi-cuenta/carrito", json={"items": {}})
    assert maria_again.get("/api/mi-cuenta/tienda").json() == {"favorites": [], "cart": {}}


def test_account_store_requires_login_and_ignores_unknown_products(admin):
    anonymous = TestClient(app)
    assert anonymous.get("/api/mi-cuenta/tienda").status_code == 401
    assert anonymous.put("/api/mi-cuenta/favoritos", json={"ids": [1]}).status_code == 401

    create_product(admin, name="Polo")
    polo = product_id("Polo")
    maria = customer("maria")
    data = maria.put("/api/mi-cuenta/favoritos", json={"ids": [polo, polo, 9999]}).json()
    assert data["favorites"] == [polo]
    data = maria.put("/api/mi-cuenta/carrito", json={"items": {str(polo): 3, "9999": 1}}).json()
    assert data["cart"] == {str(polo): 3}


def test_purchase_removes_bought_items_from_account_cart(admin):
    create_product(admin, name="Polo")
    create_product(admin, name="Gorra")
    polo, gorra = product_id("Polo"), product_id("Gorra")
    maria = customer("maria")
    maria.put("/api/mi-cuenta/carrito", json={"items": {str(polo): 1, str(gorra): 1}})
    response = maria.post("/api/compras", json={
        "delivery_method": "recojo", "contact_phone": "999111222", "contact_email": "cliente@correo.pe",
        "items": [{"product_id": polo, "quantity": 1}],
    })
    assert response.status_code == 200, response.text
    assert maria.get("/api/mi-cuenta/tienda").json()["cart"] == {str(gorra): 1}


def test_store_pages_tell_the_script_whether_there_is_a_session(client):
    assert 'data-account="no"' in client.get("/favoritos").text
    maria = customer("maria")
    page = maria.get("/favoritos").text
    assert 'data-account="si"' in page and "Se guardan en tu cuenta" in page


def test_deleting_product_and_account_cleans_saved_items(admin):
    create_product(admin, name="Polo")
    polo = product_id("Polo")
    maria = customer("maria")
    maria.put("/api/mi-cuenta/favoritos", json={"ids": [polo]})
    maria.put("/api/mi-cuenta/carrito", json={"items": {str(polo): 1}})
    response = admin.post(f"/productos/{polo}/eliminar", follow_redirects=False)
    assert response.status_code == 303
    assert maria.get("/api/mi-cuenta/tienda").json() == {"favorites": [], "cart": {}}


def test_rating_is_separate_from_favorites(admin):
    create_product(admin, name="Polo")
    polo = product_id("Polo")
    maria = customer("maria")
    maria.put("/api/mi-cuenta/favoritos", json={"ids": [polo]})
    page = maria.get(f"/producto/{polo}").text
    # Marcar favorito no crea una calificación, y el formulario no trae estrellas marcadas.
    assert "Sin calificaciones" in page
    assert 'name="rating" value="5" required>' in page and "checked" not in page.split('class="star-input"')[1][:600]


def png_bytes(color=(200, 30, 90)) -> bytes:
    from io import BytesIO

    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (40, 30), color).save(buffer, "PNG")
    return buffer.getvalue()


def test_review_with_photos_and_comment(admin):
    from app.models import Review, ReviewPhoto

    create_product(admin, name="Polo")
    polo = product_id("Polo")
    maria = customer("maria")
    form_page = maria.get(f"/producto/{polo}").text
    assert "data-review-paste" in form_page and "Ctrl+V" in form_page  # Pegar capturas, no solo subir.
    files = [("photos", (f"f{i}.png", png_bytes(), "image/png")) for i in range(2)]
    response = maria.post(f"/producto/{polo}/resena", data={"rating": "4", "comment": "Buena tela"},
                          files=files, follow_redirects=False)
    assert response.status_code == 303 and "error" not in response.headers["location"]
    with SessionLocal() as db:
        photo_ids = db.scalars(select(ReviewPhoto.id)).all()
    assert len(photo_ids) == 2
    photo = maria.get(f"/imagenes/resenas/{photo_ids[0]}")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/webp"
    page = TestClient(app).get(f"/producto/{polo}").text
    assert "Fotos de clientes" in page and "Buena tela" in page and "Con fotos (1)" in page

    # Al borrar la reseña se borran sus fotos.
    with SessionLocal() as db:
        review_id = db.scalar(select(Review.id))
    admin.post(f"/resenas/{review_id}/eliminar", follow_redirects=False)
    with SessionLocal() as db:
        assert not db.scalars(select(ReviewPhoto)).all()


def test_review_photos_are_limited_and_validated(admin):
    from app.models import Review

    create_product(admin, name="Polo")
    polo = product_id("Polo")
    maria = customer("maria")
    too_many = [("photos", (f"f{i}.png", png_bytes(), "image/png")) for i in range(6)]
    response = maria.post(f"/producto/{polo}/resena", data={"rating": "5"}, files=too_many, follow_redirects=False)
    assert "error" in response.headers["location"]
    bad = [("photos", ("x.png", b"no es imagen", "image/png"))]
    response = maria.post(f"/producto/{polo}/resena", data={"rating": "5"}, files=bad, follow_redirects=False)
    assert "error" in response.headers["location"]
    with SessionLocal() as db:
        assert not db.scalars(select(Review)).all()
    # Sin fotos también se puede opinar.
    response = maria.post(f"/producto/{polo}/resena", data={"rating": "5"}, follow_redirects=False)
    assert "error" not in response.headers["location"]
