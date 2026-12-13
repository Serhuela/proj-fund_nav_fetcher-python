"""Validación de los datos iniciales antes de crear tablas y confirmar la carga."""

from dataclasses import dataclass

from models.collection_target import CollectionTarget


type Record = dict[str, str | None]


@dataclass(frozen=True)
class InitialCatalog:
    """Registros de las tres tablas que se cargan en una única transacción."""

    funds: list[Record]
    sources: list[Record]
    routes: list[Record]

    def __post_init__(self) -> None:
        """Comprueba las filas y sus relaciones antes de crear las tablas.

        Raises:
            ValueError: Si el catálogo está incompleto, inactivo o duplicado.
        """
        tables = (
            ("funds", self.funds, {"isin", "name", "currency", "active"}),
            ("data_sources", self.sources, {"code", "name", "base_url", "active"}),
            ("fund_sources", self.routes, {"fund_isin", "source_code", "nav_url", "priority", "active"}),
        )
        for table, records, columns in tables:
            if not records:
                raise ValueError(f"Catálogo vacío en {table}.")
            for record in records:
                if record.keys() != columns or not all(value and value.strip() for value in record.values()):
                    raise ValueError(f"Columnas incorrectas o campos vacíos en {table}.")
                if (record["active"] or "").lower() != "true":
                    raise ValueError(f"El catálogo inicial requiere registros activos en {table}.")

        isins = {fund["isin"] for fund in self.funds}
        codes = {source["code"] for source in self.sources}
        pairs = {(route["fund_isin"], route["source_code"]) for route in self.routes}
        if len(isins) != len(self.funds) or len(codes) != len(self.sources) or len(pairs) != len(self.routes):
            raise ValueError("El catálogo inicial contiene registros duplicados.")
        if {isin for isin, _ in pairs} != isins or {code for _, code in pairs} != codes:
            raise ValueError("Las asociaciones no coinciden con los fondos y proveedores.")

    def verify(self, targets: tuple[CollectionTarget, ...]) -> None:
        """Contrasta las rutas del bot con los registros solicitados.

        Args:
            targets: Catálogo activo leído antes de confirmar la carga.

        Raises:
            ValueError: Si falta una ruta o los datos no coinciden.
        """
        funds = {fund["isin"]: fund for fund in self.funds}
        sources = {source["code"]: source for source in self.sources}
        active = {}
        for target in targets:
            for route in target.sources:
                active[target.fund.isin, route.source.code] = (target.fund, route)

        for expected in self.routes:
            isin, code = expected["fund_isin"], expected["source_code"]
            if (isin, code) not in active:
                raise ValueError(f"Ruta ausente o inactiva: {isin} / {code}.")
            fund, route = active[isin, code]
            if (
                fund.currency != funds[isin]["currency"]
                or fund.name != funds[isin]["name"]
                or route.source.name != sources[code]["name"]
                or route.source.base_url != sources[code]["base_url"]
                or route.association.priority != int(expected["priority"] or "")
                or route.association.nav_url != expected["nav_url"]
            ):
                raise ValueError(f"La configuración existente difiere del catálogo: {isin} / {code}.")
