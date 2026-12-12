# Datos de prueba de los crawlers

- [quefondos.html](quefondos.html): cuerpo HTML íntegro descargado de
  [la ficha del fondo ES0152769032](https://www.quefondos.com/es/fondos/ficha/index.html?isin=ES0152769032)
  el **20/10/2026 a las 04:22:35 UTC**, con respuesta HTTP 200 y codificación
  UTF-8. Se conserva como bytes, sin modificar su contenido ni sus saltos de línea.
- [quefondos_valoraciones.csv](quefondos_valoraciones.csv): referencia fija de
  las 121 fechas y valores de la serie del fondo incluida en esa captura. Las
  fechas están en ISO y los valores conservan los decimales publicados.

La referencia se obtiene de la serie capturada sin usar `QuefondosCrawler`.
Los tests leen ese resultado esperado; no lo calculan desde el HTML ni desde
el código que prueban. Algunos puntos para revisar la correspondencia son:

| Fecha | Valor liquidativo en EUR |
| --- | --- |
| 31/10/2016 | 12.496251 |
| 29/02/2024 | 31.246351 |
| 30/09/2026 | 44.542567 |
| 16/10/2026 | 44.934900 |

Las variantes de error se preparan sobre copias en memoria de la captura.
Para actualizarla, guardar una nueva respuesta completa y revisar los cambios
del CSV de referencia. La suite unitaria no descarga ni actualiza estos ficheros.
