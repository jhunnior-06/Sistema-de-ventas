"""Carga datos de demostración para probar el sistema en local.

Uso:  python -m app.seed
No borra nada: solo agrega productos de ejemplo si la tabla está vacía.
"""
from decimal import Decimal

from sqlalchemy import func, select

from app.database import SessionLocal, init_db
from app.models import Customer, Product, User
from app.security import hash_password
from app.services import record_movement

PRODUCTS = [
    ("Audífonos inalámbricos Pro", "Tecnología", "129.90", "89.90", "55.00", 25, True, "Bluetooth 5.3, cancelación de ruido y 30 horas de batería."),
    ("Smartwatch deportivo", "Tecnología", "199.00", "149.00", "90.00", 12, True, "Monitor de ritmo cardiaco, GPS y resistencia al agua."),
    ("Parlante portátil", "Tecnología", "89.90", None, "40.00", 18, False, "Sonido 360°, resistente a salpicaduras."),
    ("Cargador rápido 33W", "Tecnología", "39.90", "29.90", "12.00", 40, False, "Carga tu celular al 50% en 25 minutos."),
    ("Zapatillas urbanas", "Moda", "159.90", None, "70.00", 20, True, "Livianas y cómodas para todo el día."),
    ("Polera oversize", "Moda", "69.90", "49.90", "22.00", 30, False, "Algodón premium, varios colores."),
    ("Mochila antirrobo", "Moda", "119.00", "99.00", "45.00", 4, False, "Puerto USB, compartimento para laptop de 15\"."),
    ("Lentes de sol polarizados", "Moda", "59.90", None, "18.00", 15, False, "Protección UV400."),
    ("Set de sartenes antiadherentes", "Hogar", "149.90", "119.90", "70.00", 10, True, "3 piezas, aptas para inducción."),
    ("Lámpara LED de escritorio", "Hogar", "49.90", None, "20.00", 22, False, "3 tonos de luz y brillo regulable."),
    ("Organizador de cocina", "Hogar", "34.90", "24.90", "10.00", 3, False, "Bambú natural, fácil de limpiar."),
    ("Botella térmica 1L", "Deportes", "45.90", None, "15.00", 35, False, "Mantiene frío 24 h y caliente 12 h."),
    ("Mat de yoga", "Deportes", "79.90", "59.90", "28.00", 14, False, "Antideslizante, 6 mm de grosor."),
    ("Mancuernas ajustables", "Deportes", "189.90", None, "95.00", 6, True, "De 2 a 10 kg cada una."),
    ("Crema hidratante facial", "Belleza", "54.90", "44.90", "18.00", 28, False, "Con ácido hialurónico."),
    ("Kit de brochas de maquillaje", "Belleza", "64.90", None, "20.00", 0, False, "12 piezas con estuche."),
]


def run() -> None:
    init_db()
    with SessionLocal() as db:
        if db.scalar(select(func.count(Product.id))):
            print("Ya existen productos; no se agregaron datos de ejemplo.")
            return
        for name, category, price, offer, cost, stock, featured, description in PRODUCTS:
            product = Product(
                name=name, category=category, sale_price=Decimal(price),
                offer_price=Decimal(offer) if offer else None, cost_price=Decimal(cost),
                stock=stock, min_stock=5, featured=featured, description=description,
            )
            db.add(product)
            db.flush()
            if stock:
                record_movement(db, product, "inicial", stock, "Datos de ejemplo")
        if not db.scalar(select(User).where(User.username == "cliente")):
            user = User(username="cliente", display_name="Cliente Demo",
                        password_hash=hash_password("cliente123"), role="customer")
            db.add(user)
            db.flush()
            db.add(Customer(name=user.display_name, phone="999 888 777", user_id=user.id,
                            address="Av. Ejemplo 123, Lima"))
        db.commit()
        print(f"Se agregaron {len(PRODUCTS)} productos y el cliente demo (cliente / cliente123).")


if __name__ == "__main__":
    run()
