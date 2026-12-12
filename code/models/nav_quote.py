"""Valoración publicada por una fuente, independiente de los IDs de persistencia."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class NavQuote:
    """Almacena una valoración externa sin ejecutar validaciones ni conversiones.

    El proveedor entrega ISIN, valor Decimal positivo y finito, fecha de
    valoración, divisa e instante de recogida con zona horaria UTC. Este objeto
    conserva esos valores; no resuelve los IDs necesarios para persistirlos.
    """

    isin: str
    nav_value: Decimal
    nav_date: date
    currency: str
    fetched_at: datetime
