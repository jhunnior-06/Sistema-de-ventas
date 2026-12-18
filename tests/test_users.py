"""Cuentas inactivas: último ingreso, desactivación y borrado seguro."""
from datetime import timedelta

from app.database import SessionLocal
from app.models import User
from app.timeutils import utcnow
from tests.conftest import create_product, login


def new_account(admin, username, role="customer"):
    response = admin.post("/usuarios", data={"display_name": username.title(), "username": username,
                                             "password": "clave1234", "role": role}, follow_redirects=False)
    assert "error" not in response.headers["location"]


def make_old(username, days=400):
    with SessionLocal() as db:
        user = db.query(User).filter_by(username=username).one()
        user.created_at = utcnow() - timedelta(days=days)
        user.last_login_at = None
        db.commit()


def get_user(username):
    with SessionLocal() as db:
        return db.query(User).filter_by(username=username).one()


def test_login_records_last_login(admin):
    assert get_user("admin").last_login_at is not None
    assert "Último ingreso" in admin.get("/usuarios").text


def test_filter_and_bulk_deactivate_keeps_admins(admin):
    new_account(admin, "viejo")
    new_account(admin, "nuevo")
    new_account(admin, "otroadmin", role="admin")
    make_old("viejo")
    make_old("otroadmin")
    page = admin.get("/usuarios?inactivos=6").text
    assert "Viejo" in page and "Nuevo" not in page
    response = admin.post("/usuarios/desactivar-inactivas", data={"months": "6"}, follow_redirects=False)
    assert "ok=" in response.headers["location"]
    assert get_user("viejo").active is False
    assert get_user("nuevo").active is True
    assert get_user("otroadmin").active is True  # Los admins no se desactivan en bloque.
    assert get_user("admin").active is True


def test_customer_disabled_for_inactivity_reactivates_on_login(admin):
    new_account(admin, "cliente")
    make_old("cliente")
    admin.post("/usuarios/desactivar-inactivas", data={"months": "6"})
    admin.post("/salir")
    response = login(admin, "cliente", "clave1234")
    assert response.headers["location"] == "/tienda"
    user = get_user("cliente")
    assert user.active is True and user.disabled_reason is None


def test_seller_and_manual_block_need_admin(admin):
    new_account(admin, "vende", role="user")
    new_account(admin, "abusivo")
    make_old("vende")
    admin.post("/usuarios/desactivar-inactivas", data={"months": "6"})
    abusivo = get_user("abusivo")
    admin.post(f"/usuarios/{abusivo.id}/estado")
    admin.post("/salir")
    for username in ("vende", "abusivo"):
        response = login(admin, username, "clave1234")
        assert response.headers["location"].startswith("/login")
        assert "desactivada" in response.headers["location"].replace("%20", " ")
        assert get_user(username).active is False


def test_cannot_deactivate_or_delete_self(admin):
    me = get_user("admin")
    admin.post(f"/usuarios/{me.id}/estado")
    admin.post(f"/usuarios/{me.id}/eliminar")
    assert get_user("admin").active is True


def test_delete_only_accounts_without_history(admin):
    create_product(admin)
    new_account(admin, "sincompras")
    new_account(admin, "vende", role="user")
    vende = get_user("vende")
    sincompras = get_user("sincompras")
    admin.post("/salir")
    login(admin, "vende", "clave1234")
    product_id = admin.get("/api/productos").json()[0]["id"]
    sale = admin.post("/api/ventas", json={"items": [{"product_id": product_id, "quantity": 1}],
                                           "payment_method": "Efectivo"})
    assert sale.status_code in (200, 201), sale.text
    admin.post("/salir")
    login(admin, "admin", "admin12345")
    response = admin.post(f"/usuarios/{vende.id}/eliminar", follow_redirects=False)
    assert "error=" in response.headers["location"]
    admin.post(f"/usuarios/{sincompras.id}/eliminar")
    with SessionLocal() as db:
        assert db.get(User, vende.id) is not None
        assert db.get(User, sincompras.id) is None


def test_upgrade_adds_user_columns_to_old_database(tmp_path, monkeypatch):
    """La BD de producción (sin estas columnas) las recibe al arrancar sin perder cuentas."""
    from sqlalchemy import create_engine, inspect, text

    import app.database as database

    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(60), display_name VARCHAR(160), "
                          "password_hash VARCHAR(255), role VARCHAR(20), active BOOLEAN, created_at DATETIME)"))
        conn.execute(text("INSERT INTO users VALUES (1, 'ana', 'Ana', 'x', 'customer', 1, '2026-01-01')"))
    monkeypatch.setattr(database, "engine", engine)
    database.init_db()
    columns = {c["name"] for c in inspect(engine).get_columns("users")}
    assert {"last_login_at", "disabled_reason"} <= columns
    with engine.connect() as conn:
        assert conn.execute(text("SELECT username FROM users")).scalar() == "ana"
