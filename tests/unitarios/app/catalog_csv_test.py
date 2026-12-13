"""Verifica code/app/catalog_csv.py con archivos temporales.

Cubre BOM, comillas, campos vacíos y estructuras inválidas. No accede a PostgreSQL.
"""

import pytest

from app.catalog_csv import read_csv


def test_read_csv_preserves_values_and_empty_fields(tmp_path):
    """Lee BOM y comillas, conserva el texto y convierte campos vacíos en None.

    Args:
        tmp_path: Carpeta temporal para el fichero CSV.
    """
    source = tmp_path / "funds.csv"
    source.write_text(
        '\ufeffisin,name,currency,active\n'
        'ES0152769032,"Fondo, ejemplo",EUR,\n'
        "ES0123456789,O'Brien,USD,true\n",
        encoding="utf-8",
    )

    columns, rows = read_csv(source)

    assert columns == ["isin", "name", "currency", "active"]
    assert rows == [
        ("ES0152769032", "Fondo, ejemplo", "EUR", None),
        ("ES0123456789", "O'Brien", "USD", "true"),
    ]


@pytest.mark.parametrize("contents", [
    # Un fichero vacío no tiene cabecera.
    pytest.param("", id="sin-cabecera"),
    # Las columnas repetidas harían que se perdieran valores al leer el CSV.
    pytest.param("name,name\na,b\n", id="columnas-repetidas"),
    # Los identificadores los genera PostgreSQL, no el fichero.
    pytest.param("id,isin\n1,ES0152769032\n", id="id-manual"),
    # La fila contiene menos valores que los declarados en la cabecera.
    pytest.param("isin,name\nES0152769032\n", id="faltan-valores"),
    # La fila contiene más valores que los declarados en la cabecera.
    pytest.param("isin\nES0152769032,Example\n", id="sobran-valores"),
])
def test_read_csv_rejects_invalid_structure(tmp_path, contents):
    """Rechaza ficheros cuya estructura no permite interpretar bien sus datos.

    Args:
        tmp_path: Carpeta temporal para el fichero CSV.
        contents: Contenido que incumple la estructura admitida.
    """
    source = tmp_path / "invalid.csv"
    source.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError):
        read_csv(source)
