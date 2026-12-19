from sqlalchemy import create_engine, inspect, text

import app.database as database


def test_upgrade_adds_new_columns_to_old_database(tmp_path, monkeypatch):
    """Una BD creada con la versión anterior recibe las columnas nuevas sin perder datos."""
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE products (id INTEGER PRIMARY KEY, code VARCHAR(60), name VARCHAR(160), "
                          "description TEXT, category VARCHAR(100), cost_price NUMERIC(12,2), sale_price NUMERIC(12,2), "
                          "stock INTEGER, min_stock INTEGER, active BOOLEAN, created_at DATETIME)"))
        conn.execute(text("CREATE TABLE sales (id INTEGER PRIMARY KEY, invoice_number VARCHAR(40), customer_name VARCHAR(160), "
                          "seller_name VARCHAR(160), payment_method VARCHAR(30), subtotal NUMERIC(12,2), "
                          "discount NUMERIC(12,2), total NUMERIC(12,2), created_at DATETIME)"))
        conn.execute(text("INSERT INTO sales VALUES (1, 'V-1', 'Ana', 'Compra web', 'Pedido web', 10, 0, 10, '2026-01-01')"))
    monkeypatch.setattr(database, "engine", engine)
    database.init_db()
    columns = {c["name"] for c in inspect(engine).get_columns("sales")}
    assert {"status", "channel", "customer_id", "payment_status"} <= columns
    assert "owner_id" in {c["name"] for c in inspect(engine).get_columns("products")}
    with engine.connect() as conn:
        row = conn.execute(text("SELECT status, channel, payment_status FROM sales WHERE id = 1")).one()
    assert tuple(row) == ("completada", "web", "pagado")
