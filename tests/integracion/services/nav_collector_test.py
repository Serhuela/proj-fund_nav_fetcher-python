"""Integra code/services/nav_collector.py con el crawler y PostgreSQL reales.

Recorre catálogo, parseo del HTML, descarte de fechas futuras y persistencia; repetir
la ronda conserva una única fila. Solo sustituye HTTP. No consulta la web real
ni verifica temporización, señales o despliegue Docker. Usa tablas temporales.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

from nav_crawlers import quefondos_crawler
from services.data_service import DataService
from services.nav_collector import NavCollector


pytestmark = pytest.mark.integration


def test_dos_rondas_guardan_una_sola_vez_la_ultima_valoracion_del_html(
    postgres_with_tables_in_temporary_schema, monkeypatch,
):
    """El recorrido completo conserva fecha, decimal, origen y primera recogida.

    Args:
        postgres_with_tables_in_temporary_schema: Conexión real con tablas temporales.
        monkeypatch: Sustitución de HTTP por la captura ya guardada en el repositorio.
    """
    postgres = postgres_with_tables_in_temporary_schema
    data = DataService(postgres, schema="pg_temp")
    data.import_catalog("funds", ["isin", "name", "currency"], [
        ("ES0152769032", "Fondo de prueba", "EUR"),
    ])
    data.import_catalog("data_sources", ["code", "name", "base_url"], [
        ("quefondos", "Quefondos", "https://www.quefondos.com"),
    ])
    data.import_catalog("fund_sources", ["fund_isin", "source_code"], [
        ("ES0152769032", "quefondos"),
    ])
    fixture_path = Path(__file__).resolve().parents[2] / "unitarios/nav_crawlers/fixtures/quefondos.html"
    response = MagicMock()
    response.headers = Message()
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    # Un punto futuro no debe desplazar la última valoración real de la captura.
    html = fixture_path.read_bytes()
    assert b"var fondo = [" in html
    response.read.return_value = html.replace(
        b"var fondo = [", b'var fondo = [["01/01/2099",99.99],', 1
    )
    response.__enter__.return_value = response
    monkeypatch.setattr(quefondos_crawler, "urlopen", Mock(return_value=response))
    collector = NavCollector(data, {"quefondos": quefondos_crawler.QuefondosCrawler()})
    before = datetime.now(timezone.utc)

    collector.collect_once()
    first_row = postgres.execute("SELECT * FROM pg_temp.fund_navs")
    postgres.rollback()
    collector.collect_once()
    rows = postgres.fetch_all("SELECT * FROM pg_temp.fund_navs")

    assert rows == [first_row]
    assert first_row["nav_date"] == date(2026, 10, 16)
    assert first_row["nav_value"] == Decimal("44.934900")
    assert before <= first_row["fetched_at"] <= datetime.now(timezone.utc)
    target = data.get_collection_targets()[0]
    assert first_row["fund_id"] == target.fund.id
    assert first_row["fund_source_id"] == target.sources[0].association.id
