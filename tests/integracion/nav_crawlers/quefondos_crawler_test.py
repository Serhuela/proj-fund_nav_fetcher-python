"""Prueba de integración de code/nav_crawlers/quefondos_crawler.py con Quefondos.

Comprueba una consulta real y la obtención de una valoración interpretable.
No fija una cotización que cambia con el tiempo ni verifica la persistencia.
Requiere red y la web disponible; se excluye de la ejecución unitaria habitual.
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from nav_crawlers.quefondos_crawler import QuefondosCrawler


@pytest.mark.integration
def test_obtiene_una_valoracion_de_la_web_real() -> None:
    """Detecta fallos de acceso o cambios de formato en la respuesta del proveedor."""
    before = datetime.now(timezone.utc)
    quote = QuefondosCrawler().get_latest_nav("ES0152769032")
    after = datetime.now(timezone.utc)

    assert quote.isin == "ES0152769032"
    assert quote.currency == "EUR"
    assert isinstance(quote.nav_value, Decimal)
    assert quote.nav_value.is_finite()
    assert quote.nav_value > 0
    assert before <= quote.fetched_at <= after
    assert quote.fetched_at.utcoffset().total_seconds() == 0
