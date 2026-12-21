# API Gateway de bUkS

Entrada única a los microservicios de bUkS. Recibe las llamadas del frontend a `/api/v1/<micro>/...` y las reenvía al micro que corresponde.

**Responsables:** G1 (Nacho y Miguel), bloque común 4.

## Estado

La herramienta es **Envoy**. La decisión, la comparación con otras opciones y la tabla de rutas están en el [ADR 001](docs/adrs/adr-001-api-gateway-envoy.md).

Todavía no hay configuración que arrancar: llega con el enrutado (W2).

## Decisiones de arquitectura

| ADR | Decisión | Estado |
|---|---|---|
| [001](docs/adrs/adr-001-api-gateway-envoy.md) | Envoy como API Gateway, en su propio repo y con prefijo estricto por micro | Aceptado |

## Ramas

`feature/*` → `develop` → `main`, siempre con PR.
