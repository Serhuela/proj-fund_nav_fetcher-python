# Objetos de datos

Objetos de datos inmutables que circulan entre los componentes de la aplicación.
No son clases abstractas: representan información sin consultar proveedores ni
acceder a la base de datos. Ese comportamiento corresponde a los recolectores,
servicios y repositorios.

- **Catálogo:** `Fund` (fondo), `DataSource` (proveedor) y `FundSource`
  (ruta del fondo en el proveedor).
- **Recogida:** `CollectionSource` (ruta con su proveedor) y `CollectionTarget`
  (fondo, rutas disponibles y última fecha guardada).
- **Valoraciones:** `NavQuote` (dato recibido del proveedor, sin IDs de base de
  datos) y `FundNav` (valoración identificada para persistencia).

Los campos y las reglas de cada objeto se documentan en su código.
