# Investigación sobre fuentes de valores liquidativos

Comparativa de fuentes estudiadas en octubre de 2026. Las condiciones comerciales
y la cobertura no están revalidadas; no se realizaron pruebas autenticadas de
las APIs. Este documento conserva los antecedentes de la investigación.

## Fuentes para contrastar datos

| Fuente | Utilidad observada |
| --- | --- |
| [CNMV](https://www.cnmv.es/portal/consultas/iic/fondo?isin=ES0165243025&lang=es) | Identificar el fondo, su gestora y documentación oficial por ISIN. |
| Web de la gestora | Contrastar la valoración publicada y su fecha; ejemplos en Amundi y Andbank debajo. |
| [Inversis](https://www.inversis.com/ayuda/co_pr_busfon.html) | Consultar valores e históricos de los fondos comercializados; no se encontró una API pública por ISIN. |
| [Quefondos](https://www.quefondos.com/es/fondos/ficha/index.html?isin=ES0152769032) y [Finect](https://www.finect.com/fondos-inversion/ES0152769032-Ing_direct_fn_sp_500_fi) | Contrastar datos con fuentes secundarias. |

Las fechas pueden diferir entre fuentes: [MyInvestor](https://myinvestor.es/inversion/fondos-inversion)
advertía de retrasos de hasta dos días y de fondos con menor frecuencia de publicación.

## Muestras recogidas

| Fondo | Fuente oficial | Fecha de valoración | Valor |
| --- | --- | --- | --- |
| ES0152769032 — ING Direct Fondo Naranja S&P 500 | [Amundi](https://www.amundi.es/retail/product/view/ES0152769032) | 08/10/2026 | 45,6705203 € |
| ES0165243025 — MyInvestor Value clase C | [Andbank](https://www.andbank.es/andbank-wealth-management/fondos-y-sicav/valores-liquidativos) | 05/10/2026 | 1,3068903 |

## APIs estudiadas

| Proveedor | Encaje observado | Comprobación necesaria |
| --- | --- | --- |
| [Allfunds](https://api.allfunds.dev) | Históricos de NAV por ISIN, incluido un endpoint de serie diaria del último mes. | Token, permisos, precio y cobertura de los ISIN concretos. |
| [Twelve Data](https://twelvedata.com/mutual-funds) | Series históricas y filtro por ISIN mediante un complemento. | Cobertura de fondos españoles y coste del acceso. |
| [FactSet](https://developer.factset.com/api-catalog/factset-funds-api) y [FE fundinfo](https://www.fefundinfo.com/products/institutions/data-feeds) | Catálogos amplios de fondos e históricos. | Muestra de datos, licencia y precio directamente con el proveedor. |

La investigación proponía probar Allfunds y Twelve Data con los dos ISIN de
la tabla y contrastar fecha, valor y divisa con las gestoras antes de elegir
una fuente automatizada.

## Conclusiones de la investigación

- Entre las fuentes estudiadas no se identificó ninguna pública, gratuita y
  oficial que cubriera de forma uniforme los fondos comercializables en España.
- Las fuentes secundarias pueden mostrar valoraciones anteriores a las de la
  gestora. Para el ISIN `ES0152769032`, Finect mostraba la valoración del
  07/10/2026 y Amundi la del 08/10/2026.
