"""Fechas: se guardan en UTC y se muestran en la zona horaria del negocio."""
import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo(os.getenv("APP_TIMEZONE", "America/Lima"))


def utcnow() -> datetime:
    """Hora actual en UTC sin zona (igual que las columnas DateTime)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ)


def local_today() -> date:
    return datetime.now(LOCAL_TZ).date()


def local_day_start_utc(day: date) -> datetime:
    """Inicio del día local expresado en UTC sin zona, para filtrar en la BD."""
    local_start = datetime.combine(day, time.min, tzinfo=LOCAL_TZ)
    return local_start.astimezone(timezone.utc).replace(tzinfo=None)


def local_range_utc(start: date, end: date) -> tuple[datetime, datetime]:
    """Rango [inicio de start, inicio del día siguiente a end) en UTC."""
    return local_day_start_utc(start), local_day_start_utc(end + timedelta(days=1))


def parse_date(value: str | None, default: date) -> date:
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        return default
