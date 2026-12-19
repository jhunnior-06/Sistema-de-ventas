import os
import tempfile

import pytest

# La base de datos de pruebas debe configurarse antes de importar la app.
_db_dir = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_db_dir}/test.db"
os.environ["ADMIN_PASSWORD"] = "admin12345"

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as test_client:  # Ejecuta el arranque (tablas y admin inicial).
        yield test_client


def login(client: TestClient, username: str, password: str):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=False)


@pytest.fixture()
def admin(client):
    response = login(client, "admin", "admin12345")
    assert response.status_code == 303 and response.headers["location"] == "/"
    return client


def create_product(client, **overrides):
    data = {"name": "Polo", "sale_price": "50", "stock": "10", "cost_price": "20",
            "min_stock": "2", "category": "Ropa"}
    data.update(overrides)
    response = client.post("/productos", data=data, follow_redirects=False)
    assert response.status_code == 303, response.text
    assert "error" not in response.headers["location"], response.headers["location"]


ADDRESS = {"recipient_name": "Ana Torres", "recipient_phone": "999111222", "department": "Lima",
           "province": "Lima", "district": "Miraflores", "street": "Av. Larco 345",
           "apartment": "Dpto. 502", "reference": "Frente al parque Kennedy", "label": "Casa"}


def add_address(client, **overrides) -> int:
    """Guarda una dirección detallada para la cuenta del cliente y devuelve su id."""
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import CustomerAddress

    data = {**ADDRESS, **overrides}
    response = client.post("/mis-direcciones", data=data, follow_redirects=False)
    assert "error" not in response.headers["location"], response.headers["location"]
    with SessionLocal() as db:
        return db.scalar(select(CustomerAddress.id).order_by(CustomerAddress.id.desc()))
