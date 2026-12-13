"""Lectura de los CSV de catálogo para los comandos de administración."""

import csv
from pathlib import Path

from services.initial_catalog import InitialCatalog


type CsvRow = tuple[str | None, ...]


def read_csv(path: Path) -> tuple[list[str], list[CsvRow]]:
    """Lee un CSV UTF-8 y conserva el orden de las columnas.

    Args:
        path: Fichero con cabecera y separador coma.

    Returns:
        Cabecera y filas. Los campos vacíos se representan con None.

    Raises:
        ValueError: Si la cabecera o el número de campos no son válidos.
        OSError: Si no se puede leer el archivo.
        csv.Error: Si el lector no puede interpretar el CSV.
    """
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        columns = reader.fieldnames or []
        if not columns or not all(columns) or len(set(columns)) != len(columns):
            raise ValueError("El CSV necesita una cabecera con nombres únicos y no vacíos.")
        if "id" in columns:
            raise ValueError("No incluya id en el CSV: PostgreSQL lo genera.")
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("Todas las filas CSV deben tener las columnas de la cabecera.")
            rows.append(tuple(row[column] or None for column in columns))
    return columns, rows


def read_initial_catalog(directory: Path) -> InitialCatalog:
    """Prepara los tres CSV antes de abrir conexiones.

    Args:
        directory: Carpeta del catálogo inicial.

    Returns:
        Fondos, proveedores y asociaciones validados.

    Raises:
        OSError: Si no se puede leer un archivo.
        csv.Error: Si falla la interpretación de un CSV.
        ValueError: Si la estructura o las referencias no son válidas.
    """
    tables = {}
    for table in ("funds", "data_sources", "fund_sources"):
        columns, rows = read_csv(directory / f"{table}.csv")
        tables[table] = [dict(zip(columns, row)) for row in rows]
    return InitialCatalog(tables["funds"], tables["data_sources"], tables["fund_sources"])
