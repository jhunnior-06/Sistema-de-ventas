"""Procesamiento de fotos de productos.

Acepta cualquier imagen habitual (JPG, PNG, WEBP, GIF, BMP, TIFF, HEIC/HEIF de
iPhone, capturas de pantalla) y la deja lista para la web: orientación
corregida, máximo 1200 px por lado y formato WEBP liviano.
"""
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

try:  # Fotos HEIC/HEIF de iPhone.
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover - dependencia opcional
    pass

MAX_SIDE = 1200
QUALITY = 82
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
# Evita imágenes gigantes (o maliciosas) que agoten la memoria del servidor.
Image.MAX_IMAGE_PIXELS = 80_000_000


def process_image(raw: bytes) -> bytes:
    """Devuelve la imagen en WEBP lista para guardar o lanza ValueError."""
    if not raw:
        raise ValueError("La imagen está vacía")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("La imagen es demasiado pesada (máx. 25 MB)")
    try:
        with Image.open(BytesIO(raw)) as source:
            source.seek(0)  # Primer cuadro si es animada (GIF/WEBP).
            image = ImageOps.exif_transpose(source)
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as error:
        raise ValueError("No se pudo leer el archivo. Sube una foto o captura de pantalla") from error

    has_alpha = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
    image = image.convert("RGBA" if has_alpha else "RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    output = BytesIO()
    image.save(output, "WEBP", quality=QUALITY, method=4)
    return output.getvalue()
