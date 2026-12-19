import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


def get_database_url() -> str | None:
    """Obtiene la conexión creada por Neon o una variable configurada manualmente."""
    variable_names = (
        "DATABASE_URL",
        "POSTGRES_URL",
        "DATABASE_POSTGRES_URL",
        "DATABASE_URL_UNPOOLED",
        "DATABASE_URL_NON_POOLING",
    )
    return next((os.getenv(name) for name in variable_names if os.getenv(name)), None)


DATABASE_URL = get_database_url()

if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL and DATABASE_URL.startswith("postgresql://"):
    # Neon entrega esta variante; SQLAlchemy usará psycopg v3.
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

if not DATABASE_URL:
    if os.getenv("VERCEL"):
        raise RuntimeError(
            "Conecta Neon en Vercel o configura DATABASE_URL para PostgreSQL."
        )
    DATABASE_URL = "sqlite:///./ventas.db"

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columnas agregadas después de la primera versión. create_all no modifica tablas
# existentes, así que se añaden aquí para no perder los datos ya registrados.
NEW_COLUMNS: dict[str, dict[str, str]] = {
    "users": {
        "last_login_at": "TIMESTAMP",
        "disabled_reason": "VARCHAR(20)",
        "is_owner": "BOOLEAN NOT NULL DEFAULT FALSE",
        "store_name": "VARCHAR(120)",
        "store_status": "VARCHAR(20)",
        "store_whatsapp": "VARCHAR(20)",
        "store_id": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
    },
    "customer_addresses": {
        "country": "VARCHAR(40) NOT NULL DEFAULT 'Perú'",
        "postal_code": "VARCHAR(20)",
    },
    "customers": {
        "store_id": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
    },
    "sales": {
        "status": "VARCHAR(20) NOT NULL DEFAULT 'completada'",
        "channel": "VARCHAR(20) NOT NULL DEFAULT 'tienda'",
        "customer_id": "INTEGER REFERENCES customers(id) ON DELETE SET NULL",
        "notes": "TEXT",
        "cancelled_at": "TIMESTAMP",
        "cancel_reason": "VARCHAR(255)",
        "delivery_method": "VARCHAR(20)",
        "shipping_address": "VARCHAR(255)",
        "contact_phone": "VARCHAR(30)",
        "contact_email": "VARCHAR(160)",
        "recipient_name": "VARCHAR(160)",
        "shipping_lat": "DOUBLE PRECISION",
        "shipping_lng": "DOUBLE PRECISION",
        "updated_at": "TIMESTAMP",
        "payment_status": "VARCHAR(20) NOT NULL DEFAULT 'pagado'",
        "payment_provider": "VARCHAR(30)",
        "payment_reference": "VARCHAR(120)",
        "commission": "NUMERIC(12, 2) NOT NULL DEFAULT 0",
        "shipping_carrier": "VARCHAR(40)",
        "tracking_number": "VARCHAR(80)",
        "tracking_url": "VARCHAR(500)",
        "shipped_at": "TIMESTAMP",
        "courier_token": "VARCHAR(48)",
        "courier_lat": "DOUBLE PRECISION",
        "courier_lng": "DOUBLE PRECISION",
        "courier_seen_at": "TIMESTAMP",
        "store_id": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
    },
    "products": {
        "image_url": "VARCHAR(500)",
        "offer_price": "NUMERIC(12, 2)",
        "featured": "BOOLEAN NOT NULL DEFAULT FALSE",
        "owner_id": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
        "brand": "VARCHAR(80)",
        "model": "VARCHAR(80)",
        "warranty": "VARCHAR(120)",
        "highlights": "TEXT",
        "specs": "TEXT",
        "in_box": "TEXT",
    },
    "sale_items": {
        "unit_cost": "NUMERIC(12, 2)",
    },
}


def upgrade_schema() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        for table, columns in NEW_COLUMNS.items():
            if table not in tables:
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in columns.items():
                if name not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
        if "sales" in tables:
            # Las ventas web anteriores se identifican por su método de pago.
            connection.execute(text(
                "UPDATE sales SET channel = 'web' WHERE payment_method = 'Pedido web' AND channel = 'tienda'"
            ))


def init_db():

    Base.metadata.create_all(bind=engine)
    upgrade_schema()
