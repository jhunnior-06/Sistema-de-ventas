from io import BytesIO

from PIL import Image

from app.database import SessionLocal
from app.models import Product, ProductImage


def make_image(fmt="PNG", size=(3000, 2000), mode="RGB") -> bytes:
    buffer = BytesIO()
    Image.new(mode, size, (200, 30, 90) if mode == "RGB" else (200, 30, 90, 120)).save(buffer, fmt)
    return buffer.getvalue()


def heic_image() -> bytes:
    from pillow_heif import from_pillow

    buffer = BytesIO()
    from_pillow(Image.new("RGB", (800, 600), (10, 120, 200))).save(buffer, format="HEIF")
    return buffer.getvalue()


BASE = {"name": "Polo", "sale_price": "50", "stock": "3", "cost_price": "20", "min_stock": "1"}


def get_product(name="Polo") -> Product:
    with SessionLocal() as db:
        product = db.query(Product).filter_by(name=name).one()
        db.expunge(product)
        return product


def test_upload_screenshot_is_resized_to_webp(admin):
    response = admin.post("/productos", data=BASE, files={"image_file": ("captura.png", make_image(), "image/png")},
                          follow_redirects=False)
    assert "ok=" in response.headers["location"]
    product = get_product()
    assert product.image_url.startswith(f"/imagenes/productos/{product.id}?v=")

    photo = admin.get(product.image_url)
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/webp"
    with Image.open(BytesIO(photo.content)) as img:
        assert max(img.size) == 1200


def test_accepts_heic_jpeg_and_transparent_png(admin):
    for name, data in [("foto.heic", heic_image()), ("foto.jpg", make_image("JPEG", (640, 480))),
                       ("logo.png", make_image("PNG", (300, 300), "RGBA"))]:
        response = admin.post("/productos", data={**BASE, "name": name},
                              files={"image_file": (name, data, "application/octet-stream")},
                              follow_redirects=False)
        assert "ok=" in response.headers["location"], name
        assert admin.get(get_product(name).image_url).status_code == 200


def test_rejects_files_that_are_not_images(admin):
    response = admin.post("/productos", data=BASE, files={"image_file": ("doc.pdf", b"%PDF-1.4 hola", "image/png")},
                          follow_redirects=False)
    assert "error=" in response.headers["location"]


def test_edit_keeps_replaces_and_removes_photo(admin):
    admin.post("/productos", data=BASE, files={"image_file": ("a.png", make_image(), "image/png")})
    product = get_product()
    url = f"/productos/{product.id}/editar"

    admin.post(url, data={**BASE, "name": "Polo"})  # Sin foto nueva: se conserva.
    assert get_product().image_url == product.image_url

    admin.post(url, data={**BASE, "image_url": "https://ejemplo.com/x.jpg"})
    assert get_product().image_url == "https://ejemplo.com/x.jpg"
    with SessionLocal() as db:
        assert db.query(ProductImage).count() == 0

    admin.post(url, data=BASE, files={"image_file": ("b.png", make_image(), "image/png")})
    assert get_product().image_url.startswith("/imagenes/productos/")

    admin.post(url, data={**BASE, "remove_image": "1"})
    assert get_product().image_url is None
    assert admin.get(f"/imagenes/productos/{product.id}").status_code == 404


def test_deleting_product_deletes_photo(admin):
    admin.post("/productos", data=BASE, files={"image_file": ("a.png", make_image(), "image/png")})
    product = get_product()
    admin.post(f"/productos/{product.id}/eliminar")
    with SessionLocal() as db:
        assert db.query(ProductImage).count() == 0
