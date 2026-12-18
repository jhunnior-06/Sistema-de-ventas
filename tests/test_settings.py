from app.business import normalize_whatsapp


def test_normalize_whatsapp_adds_peru_code():
    assert normalize_whatsapp("987 654 321") == "51987654321"
    assert normalize_whatsapp("+51 987-654-321") == "51987654321"
    assert normalize_whatsapp("") == ""


def test_admin_updates_whatsapp_and_store_uses_it(admin):
    assert admin.get("/configuracion").status_code == 200
    response = admin.post("/configuracion", data={"name": "Mi Tienda", "whatsapp": "987654321"},
                          follow_redirects=False)
    assert response.status_code == 303 and "ok=" in response.headers["location"]
    page = admin.get("/tienda").text
    assert "https://wa.me/51987654321" in page and "Mi Tienda" in page


def test_settings_rejects_bad_whatsapp_and_empty_name(admin):
    bad = admin.post("/configuracion", data={"name": "X", "whatsapp": "123"}, follow_redirects=False)
    assert "error=" in bad.headers["location"]
    empty = admin.post("/configuracion", data={"name": "  "}, follow_redirects=False)
    assert "error=" in empty.headers["location"]


def test_only_admin_can_open_settings(client):
    response = client.get("/configuracion", follow_redirects=False)
    assert response.headers["location"].startswith("/login")
