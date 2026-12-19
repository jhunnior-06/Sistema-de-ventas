from datetime import datetime
from decimal import Decimal
from urllib.parse import quote

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.database import Base
from app.timeutils import utcnow

# Estados de una venta o pedido.
SALE_PENDING = "pendiente"
SALE_CONFIRMED = "confirmada"
SALE_SHIPPED = "enviada"
SALE_COMPLETED = "completada"
SALE_CANCELLED = "anulada"
SALE_STATUSES = {
    SALE_PENDING: "Pendiente",
    SALE_CONFIRMED: "Confirmado",
    SALE_SHIPPED: "En camino",
    SALE_COMPLETED: "Completada",
    SALE_CANCELLED: "Anulada",
}
# Flujo de un pedido web (seguimiento que ve el cliente).
ORDER_FLOW = [SALE_PENDING, SALE_CONFIRMED, SALE_SHIPPED, SALE_COMPLETED]
ORDER_STEP_LABELS = {
    SALE_PENDING: "Pedido recibido",
    SALE_CONFIRMED: "Confirmado",
    SALE_SHIPPED: "En camino",
    SALE_COMPLETED: "Entregado",
}
DELIVERY_METHODS = {
    "recojo": "Recojo en tienda",
    "delivery": "Envío a domicilio",
}

# Empresas de envío más usadas en Perú. El vendedor elige una al despachar.
# Si es cerca, cliente y vendedor coordinan por WhatsApp; si va en motorizado, el
# cliente lo sigue en vivo en Google Maps; si va por courier, con su número de guía.
OWN_DELIVERY = "Motorizado / reparto propio"
NEARBY_DELIVERY = "Entrega cercana (coordinada por WhatsApp)"
SHIPPING_CARRIERS = (
    OWN_DELIVERY, NEARBY_DELIVERY, "Olva Courier", "Shalom", "Serpost", "Marvisur",
    "Cruz del Sur Cargo", "Urbano", "DHL", "Otra",
)
NO_GUIDE_CARRIERS = (OWN_DELIVERY, NEARBY_DELIVERY)
# Rastreo universal para cuando el vendedor no pega el enlace de la empresa.
UNIVERSAL_TRACKING_URL = "https://t.17track.net/es#nums={number}"

# Canales de venta.
CHANNEL_STORE = "tienda"
CHANNEL_WEB = "web"

PAYMENT_PENDING = "pendiente"
PAYMENT_PAID = "pagado"
PAYMENT_REFUNDED = "reembolsado"
PAYMENT_STATUSES = {
    PAYMENT_PENDING: "Pago pendiente",
    PAYMENT_PAID: "Pagado",
    PAYMENT_REFUNDED: "Reembolsado",
}

PAYMENT_METHODS = ("Efectivo", "Yape / Plin", "Tarjeta", "Transferencia", "Pedido web")

# Tipos de movimiento de inventario.
MOVEMENT_TYPES = {
    "entrada": "Entrada / compra",
    "salida": "Salida / merma",
    "ajuste": "Ajuste de inventario",
    "venta": "Venta",
    "anulacion": "Anulación de venta",
    "inicial": "Stock inicial",
}


# Estado de la tienda de cada administrador (vendedor del marketplace).
STORE_PENDING = "pendiente"
STORE_APPROVED = "aprobada"
STORE_SUSPENDED = "suspendida"
STORE_REJECTED = "rechazada"
STORE_STATUSES = {
    STORE_PENDING: "En revisión",
    STORE_APPROVED: "Aprobada",
    STORE_SUSPENDED: "Suspendida",
    STORE_REJECTED: "Rechazada",
}
# Cuentas que pueden comprar en la tienda: los clientes y también las tiendas
# (como en Mercado Libre, una misma cuenta compra y vende).
SHOPPER_ROLES = ("customer", "admin")

# Motivos de desactivación de una cuenta.
DISABLED_INACTIVITY = "inactividad"
DISABLED_BY_ADMIN = "admin"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Por qué está desactivada: "inactividad" (se reactiva sola si es cliente) o "admin".
    disabled_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Marketplace: cada admin es una tienda. El dueño de la plataforma ve todas y las aprueba.
    is_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    store_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    store_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # WhatsApp propio de la tienda: a él escriben sus clientes (solo dígitos, con 51).
    store_whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Vendedores de caja (rol user): tienda (admin) para la que trabajan.
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    customer: Mapped["Customer | None"] = relationship(
        back_populates="user", uselist=False, foreign_keys="Customer.user_id"
    )


    @property
    def store_label(self) -> str:
        return self.store_name or self.display_name

    @property
    def store_status_label(self) -> str:
        return STORE_STATUSES.get(self.store_status or STORE_APPROVED, self.store_status)

    @property
    def can_shop(self) -> bool:
        return self.role in SHOPPER_ROLES

    @property
    def store_can_sell(self) -> bool:
        """Una tienda vende solo cuando el dueño de la plataforma la aprobó."""
        return (self.store_status or STORE_APPROVED) == STORE_APPROVED

    @property
    def reactivates_on_login(self) -> bool:
        """Un cliente desactivado solo por inactividad vuelve a entrar sin pasar por el admin."""
        return self.role == "customer" and self.disabled_reason == DISABLED_INACTIVITY

    @property
    def last_activity(self) -> datetime:
        """Último ingreso; si nunca entró, la fecha en que se creó la cuenta."""
        return self.last_login_at or self.created_at


# Departamentos del Perú para la dirección de entrega.
PERU_DEPARTMENTS = (
    "Amazonas", "Áncash", "Apurímac", "Arequipa", "Ayacucho", "Cajamarca", "Callao", "Cusco",
    "Huancavelica", "Huánuco", "Ica", "Junín", "La Libertad", "Lambayeque", "Lima", "Loreto",
    "Madre de Dios", "Moquegua", "Pasco", "Piura", "Puno", "San Martín", "Tacna", "Tumbes", "Ucayali",
)


class CustomerAddress(Base):
    """Dirección de entrega detallada (como en los marketplaces). Un cliente puede
    tener varias y elige una al comprar; el punto del mapa guía al motorizado."""

    __tablename__ = "customer_addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(40), default="Casa")
    country: Mapped[str] = mapped_column(String(40), default="Perú")
    recipient_name: Mapped[str] = mapped_column(String(160))
    recipient_phone: Mapped[str] = mapped_column(String(30))
    department: Mapped[str] = mapped_column(String(40))
    province: Mapped[str] = mapped_column(String(80))
    district: Mapped[str] = mapped_column(String(80))
    street: Mapped[str] = mapped_column(String(200))
    apartment: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reference: Mapped[str] = mapped_column(String(255))
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    @property
    def full_text(self) -> str:
        """Dirección completa en una línea (se copia al pedido)."""
        parts = [self.street, self.apartment, self.district, self.province, self.department,
                 self.postal_code, self.country]
        text_value = ", ".join(p for p in parts if p)
        return f"{text_value}. Ref.: {self.reference}" if self.reference else text_value


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    document: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    # Tienda que registró al cliente en caja (las cuentas web no tienen tienda).
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped["User | None"] = relationship(back_populates="customer", foreign_keys=[user_id])
    sales: Mapped[list["Sale"]] = relationship(back_populates="customer")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str | None] = mapped_column(String(60), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    sale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    stock: Mapped[int] = mapped_column(Integer, default=0)
    min_stock: Mapped[int] = mapped_column(Integer, default=5)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    offer_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    # Admin (tienda/vendedor) dueño del producto: solo él puede editarlo, ocultarlo o borrarlo.
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Ficha tipo Amazon/AliExpress (ver app/product_details.py).
    brand: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    warranty: Mapped[str | None] = mapped_column(String(120), nullable=True)
    highlights: Mapped[str | None] = mapped_column(Text, nullable=True)  # Un punto clave por línea.
    specs: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON [[clave, valor], ...].
    in_box: Mapped[str | None] = mapped_column(Text, nullable=True)  # Un elemento por línea.

    owner: Mapped["User | None"] = relationship(lazy="joined")
    sale_items: Mapped[list["SaleItem"]] = relationship(back_populates="product")
    movements: Mapped[list["InventoryMovement"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    reviews: Mapped[list["Review"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    photo: Mapped["ProductImage | None"] = relationship(
        back_populates="product", cascade="all, delete-orphan", uselist=False, lazy="select"
    )

    @property
    def has_offer(self) -> bool:
        return self.offer_price is not None and Decimal(self.offer_price) < Decimal(self.sale_price)

    @property
    def price(self) -> Decimal:
        """Precio que paga el cliente (oferta si está vigente)."""
        return Decimal(self.offer_price) if self.has_offer else Decimal(self.sale_price)

    @property
    def details(self):
        from app.product_details import product_details

        return product_details(self)

    @property
    def discount_percent(self) -> int:
        if not self.has_offer or not Decimal(self.sale_price):
            return 0
        return round((1 - Decimal(self.offer_price) / Decimal(self.sale_price)) * 100)


class ProductImage(Base):
    """Foto subida desde el panel. Se guarda en la base de datos porque el disco
    de Vercel no es permanente; ya viene comprimida (WEBP, máx. 1200 px)."""

    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), unique=True, index=True
    )
    content_type: Mapped[str] = mapped_column(String(40), default="image/webp")
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    product: Mapped[Product] = relationship(back_populates="photo")


class Sale(Base):
    __tablename__ = "sales"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    customer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    seller_name: Mapped[str] = mapped_column(String(160))
    payment_method: Mapped[str] = mapped_column(String(30), default="Efectivo")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Columnas añadidas en la versión 2.0 (se crean automáticamente en BD existentes).
    status: Mapped[str] = mapped_column(String(20), default=SALE_COMPLETED)
    channel: Mapped[str] = mapped_column(String(20), default=CHANNEL_STORE)
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    delivery_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    shipping_address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    # Quién recibe y punto en el mapa de la dirección elegida (para el motorizado).
    recipient_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    shipping_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    shipping_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Preparado para pasarelas de pago (Culqi, Mercado Pago, Stripe, etc.).
    payment_status: Mapped[str] = mapped_column(String(20), default=PAYMENT_PAID)
    payment_provider: Mapped[str | None] = mapped_column(String(30), nullable=True)
    payment_reference: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    # Tienda (admin) a la que pertenece la venta o el pedido.
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    store: Mapped["User | None"] = relationship(lazy="joined")
    # Comisión de la plataforma por esta venta (fijada al momento de vender).
    commission: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    # Rastreo del envío (lo completa la tienda al marcar el pedido "En camino").
    shipping_carrier: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tracking_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tracking_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Motorizado propio: comparte su ubicación con un enlace secreto y el cliente lo ve en el mapa.
    courier_token: Mapped[str | None] = mapped_column(String(48), nullable=True, unique=True, index=True)
    courier_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    courier_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    courier_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    events: Mapped[list["OrderEvent"]] = relationship(
        back_populates="sale", cascade="all, delete-orphan", order_by="OrderEvent.id"
    )

    @property
    def live_tracking(self) -> bool:
        """El cliente ve al motorizado en el mapa mientras el pedido está en camino."""
        return bool(self.courier_token) and self.status == SALE_SHIPPED

    @property
    def tracking_link(self) -> str | None:
        """Enlace para rastrear: el que pegó la tienda o uno universal con el número."""
        if self.tracking_url:
            return self.tracking_url
        if self.tracking_number and self.shipping_carrier not in NO_GUIDE_CARRIERS:
            return UNIVERSAL_TRACKING_URL.format(number=quote(self.tracking_number))
        return None

    items: Mapped[list["SaleItem"]] = relationship(
        back_populates="sale", cascade="all, delete-orphan"
    )
    customer: Mapped["Customer | None"] = relationship(back_populates="sales")

    @property
    def status_label(self) -> str:
        return SALE_STATUSES.get(self.status or SALE_COMPLETED, self.status)

    @property
    def counts_as_revenue(self) -> bool:
        return (self.status or SALE_COMPLETED) != SALE_CANCELLED

    @property
    def step_index(self) -> int:
        status = self.status or SALE_COMPLETED
        return ORDER_FLOW.index(status) if status in ORDER_FLOW else -1

    @property
    def next_status(self) -> str | None:
        index = self.step_index
        if index < 0 or index >= len(ORDER_FLOW) - 1:
            return None
        return ORDER_FLOW[index + 1]

    @property
    def payment_status_label(self) -> str:
        return PAYMENT_STATUSES.get(self.payment_status or PAYMENT_PAID, self.payment_status)

    @property
    def delivery_label(self) -> str:
        return DELIVERY_METHODS.get(self.delivery_method or "", "")

    @property
    def item_count(self) -> int:
        return sum(item.quantity for item in self.items)


class OrderEvent(Base):
    """Línea de tiempo del pedido que ve el cliente (estilo marketplace)."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    sale: Mapped["Sale"] = relationship(back_populates="events")

    @property
    def label(self) -> str:
        if self.status == SALE_CANCELLED:
            return "Pedido anulado"
        return ORDER_STEP_LABELS.get(self.status, self.status)


class SaleItem(Base):
    __tablename__ = "sale_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    product_name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    sale: Mapped["Sale"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship(back_populates="sale_items")


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    movement_type: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer)  # Positivo entra, negativo sale.
    stock_after: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    user_name: Mapped[str] = mapped_column(String(160))
    sale_id: Mapped[int | None] = mapped_column(ForeignKey("sales.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    product: Mapped["Product"] = relationship(back_populates="movements")

    @property
    def type_label(self) -> str:
        return MOVEMENT_TYPES.get(self.movement_type, self.movement_type)


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_name: Mapped[str] = mapped_column(String(160))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    product: Mapped["Product"] = relationship(back_populates="reviews")
    photos: Mapped[list["ReviewPhoto"]] = relationship(
        back_populates="review", cascade="all, delete-orphan", order_by="ReviewPhoto.id"
    )


class ReviewPhoto(Base):
    """Foto que el cliente adjunta a su opinión (WEBP comprimido, en la BD)."""

    __tablename__ = "review_photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"), index=True)
    content_type: Mapped[str] = mapped_column(String(40), default="image/webp")
    # Diferida: al listar reseñas no se cargan los bytes de las fotos.
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    review: Mapped[Review] = relationship(back_populates="photos")


class Favorite(Base):
    """Producto guardado en favoritos por una cuenta: cada cuenta ve solo los suyos."""

    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_favorite_user_product"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CartItem(Base):
    """Producto en el carrito de una cuenta (el carrito de cada cliente es privado)."""

    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_cart_item_user_product"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)


class Setting(Base):
    """Ajustes del negocio editables desde el panel (clave -> valor)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
