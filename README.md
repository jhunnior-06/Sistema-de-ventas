# VentaFácil · Sistema de ventas y tienda en línea

Aplicación web en Python (FastAPI) con **tienda en línea tipo marketplace** para clientes y **panel de administración** para el negocio: productos, precios, ofertas, inventario, caja, pedidos, clientes, reportes y usuarios. Funciona en celular y computadora.

## Accesos

| Perfil | Enlace | Qué puede hacer |
|---|---|---|
| Visitante | `/` o `/tienda` | Ver el catálogo, buscar, filtrar, ver ofertas, opiniones, favoritos y carrito. |
| Cliente | `/login` · `/registro` (crea su propia cuenta) | Comprar (checkout con envío o recojo), seguir sus pedidos, cancelar pedidos pendientes, opinar sobre productos y editar sus datos. |
| Vendedor | `/login` (la cuenta la crea el administrador en **Usuarios**) | Caja (nueva venta), pedidos web, historial de ventas y clientes. |
| Administrador | `/login` (`/admin` también lleva ahí) | Todo lo anterior + productos, precios y ofertas, inventario, reportes y usuarios. |

Hay **un solo inicio de sesión** para todos: el rol de la cuenta decide si entra a la tienda, a la caja o al panel.

## Funciones

**Tienda (clientes)**
- Portada con banner, categorías, ofertas relámpago, más vendidos y destacados.
- Búsqueda, filtro por categoría, solo ofertas y orden (relevancia, más vendidos, precio, nuevos, mejor valorados).
- Página de producto con precio de oferta, % de descuento, stock, opiniones con estrellas y productos relacionados.
- Favoritos y carrito guardados en el navegador; checkout con envío a domicilio o recojo en tienda.
- Seguimiento del pedido paso a paso: Pedido recibido → Confirmado → En camino → Entregado.
- Opiniones de 1 a 5 estrellas (una por cliente, con sello de "compra verificada").

**Panel (negocio)**
- Panel con ventas de hoy/mes, ganancia estimada, pedidos por atender, stock bajo y gráfico de 7 días.
- Caja rápida: búsqueda o lector de código, filtros por categoría, descuento, cálculo de vuelto y comprobante imprimible.
- Pedidos web en tablero por estado; avanzar estado y registrar el pago al entregar.
- Historial de ventas con filtros, paginación, detalle, anulación (devuelve el stock) y exportación a CSV (Excel).
- Productos: crear, editar, ocultar, eliminar, precio de oferta, destacado, imagen por URL.
- Inventario: entradas (con costo), salidas, ajustes por conteo y kardex de movimientos.
- Clientes: directorio, ficha con historial de compras y total comprado.
- Reportes por rango de fechas: ventas, ganancia, margen, ticket promedio, por día, por método de pago, canal y categoría, y top de productos.
- Usuarios con roles (administrador, vendedor, cliente), activar/desactivar y cambio de contraseña.

## Ejecutar en VS Code

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements-dev.txt
python -m app.seed          # opcional: productos de ejemplo y cliente demo
uvicorn app.main:app --reload
```

Abre [http://127.0.0.1:8000](http://127.0.0.1:8000).

Usuarios de desarrollo local:

- Administrador: `admin` / `admin123`
- Cliente demo (si ejecutaste `app.seed`): `cliente` / `cliente123`

## Pruebas y calidad

```bash
pytest -q          # pruebas automáticas de los flujos principales
ruff check app tests
```

GitHub Actions ejecuta ambas en cada pull request (`.github/workflows/tests.yml`).

## Estructura del código

```
app/
  main.py          # crea la app y registra los módulos
  config.py        # variables de entorno y constantes
  database.py      # conexión y actualización automática del esquema
  models.py        # tablas: usuarios, clientes, productos, ventas, inventario, reseñas
  services.py      # reglas de negocio (ventas, anulaciones, stock, reportes)
  deps.py          # sesión y permisos por rol
  web.py           # plantillas y utilidades de las rutas
  payments/        # pasarela de pago desacoplada (ver abajo)
  routers/         # rutas por módulo: auth, dashboard, products, customers, users, sales, reports, store
  templates/       # vistas Jinja2 (tienda, panel, acceso, comprobante)
  static/          # CSS y JavaScript
tests/             # pruebas con pytest
```

### Actualización de la base de datos

Al iniciar, la app crea las tablas nuevas y agrega las columnas que falten (`app/database.py`, `NEW_COLUMNS`), así una base de datos existente en Neon se actualiza **sin perder datos**. Si el sistema crece, se recomienda migrar a Alembic.

## Pasarela de pago (preparada)

La tienda usa la interfaz `PaymentProvider` de `app/payments/`. Hoy está activo el proveedor `manual` (pago contra entrega, Yape/Plin o transferencia, que el administrador confirma al entregar). Para conectar Culqi, Mercado Pago, Niubiz o Stripe:

1. Crea `app/payments/<proveedor>.py` con una clase que herede de `PaymentProvider` e implemente `start_payment` (y `handle_webhook` para confirmar pagos).
2. Regístrala en `PROVIDERS` (`app/payments/__init__.py`).
3. Define `PAYMENT_PROVIDER=<proveedor>` y sus llaves como variables de entorno.

El checkout ya redirige a `redirect_url` si la pasarela la devuelve, y existe el endpoint `POST /api/pagos/webhook/{proveedor}`. Cada venta guarda `payment_status`, `payment_provider` y `payment_reference`.

## Despliegue en Vercel

En **Settings → Environment Variables** configura:

- `DATABASE_URL` o las variables creadas automáticamente por Neon.
- `SECRET_KEY`
- `ADMIN_USERNAME`, `ADMIN_NAME`, `ADMIN_PASSWORD`
- Opcionales: `BUSINESS_NAME`, `BUSINESS_RUC`, `BUSINESS_ADDRESS`, `BUSINESS_PHONE`, `BUSINESS_WHATSAPP`, `APP_TIMEZONE`, `PAYMENT_PROVIDER`

No uses SQLite en Vercel porque el almacenamiento de las funciones no es permanente.

### Acceso de administrador en producción

El usuario administrador se crea **solo en el primer arranque** con `ADMIN_USERNAME` (por defecto `admin`) y `ADMIN_PASSWORD`. Si después cambias esas variables en Vercel, la cuenta ya creada no cambia: para cambiar la contraseña entra al panel, haz clic en tu nombre (abajo a la izquierda) y usa **Cambiar contraseña**.

#### Si olvidaste la contraseña del admin

1. En Vercel, ve a **Settings → Environment Variables** y agrega `ADMIN_RESET_PASSWORD` con la nueva contraseña (mínimo 8 caracteres).
2. Ve a **Deployments**, abre el menú (⋯) del último despliegue y elige **Redeploy**.
3. Entra con tu usuario (`ADMIN_USERNAME`, por defecto `admin`) y la nueva contraseña.
4. **Borra `ADMIN_RESET_PASSWORD`** de Vercel y vuelve a hacer **Redeploy**. Mientras exista, la contraseña se vuelve a poner en cada arranque y no podrías cambiarla desde el panel.
