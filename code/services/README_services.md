# Servicios

Servicios que ofrecen operaciones de alto nivel al resto de la aplicación.
Aquí se coordina el trabajo necesario para cumplir cada operación, sin exponer
a sus consumidores los detalles de proveedores, almacenamiento u otros
componentes. Los contratos de cada servicio se documentan en su código.

Actualmente incluye servicios para recoger valoraciones (`NavCollector`),
gestionar operaciones de datos (`DataService`) y administrar el esquema
(`SchemaAdminService`).
