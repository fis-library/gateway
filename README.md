# API Gateway de bUkS

Entrada única a los microservicios de bUkS. Recibe las llamadas del frontend a `/api/v1/<micro>/...` y las reenvía al micro que corresponde.

Usa **Envoy**, configurado en [`envoy.yaml`](envoy.yaml). La decisión y la tabla de rutas están en el [ADR 001](docs/adrs/adr-001-api-gateway-envoy.md).

**Responsables:** G1 (Nacho y Miguel), bloque común 4.

## Arrancar en local

Hace falta Docker.

```bash
docker compose up -d
```

El gateway queda en <http://localhost:8080> y tarda unos segundos en contestar la primera vez. Para usar otro puerto, define `GATEWAY_PORT`, en el entorno o en un `.env`.

Después de cambiar `envoy.yaml`:

```bash
docker compose restart gateway
```

Para pararlo:

```bash
docker compose down
```

## Conectar un micro

El gateway busca cada micro **por su nombre**, en la red de Docker `buks` y en el puerto **8000**. Un micro arrancado fuera de Docker no se ve.

En el compose del micro, conecta el servicio a la red. El gateway tiene que estar arrancado antes, porque es quien la crea:

```yaml
services:
  catalogue:        # el nombre del micro, sin el prefijo del grupo
    # ...
    networks: [default, buks]

networks:
  buks:
    external: true
```

Comprueba que llega:

```bash
curl -i http://localhost:8080/api/v1/catalogue/health
```

En los micros Django, `DJANGO_ALLOWED_HOSTS` tiene que incluir el host con el que se llama al gateway (`localhost` en local).

## Rutas

Solo pasa `/api/v1/<micro>/`, y la ruta llega completa al micro. Los micros son `authentication`, `catalogue`, `buddy-reads`, `stats-progress`, `notifications`, `reviews`, `recommendations` y `library`.

Para añadir otro: una ruta en `routes` y su cluster en `clusters`, dentro de `envoy.yaml`, y su nombre en los tests.

## Errores

Los errores de los micros llegan sin cambios. Los del propio gateway tienen el formato común:

```json
{ "code": "SERVICE_UNAVAILABLE", "message": "El servicio no está disponible. Inténtalo más tarde." }
```

| Estado | `code` | Cuándo |
|---|---|---|
| 404 | `NOT_FOUND` | La ruta no es de ningún micro |
| 502 | `BAD_GATEWAY` | El micro ha dado una respuesta que no es HTTP válido |
| 503 | `SERVICE_UNAVAILABLE` | El micro está apagado o no existe |
| 504 | `GATEWAY_TIMEOUT` | El micro tarda más de 15 segundos |
| Otro | `GATEWAY_ERROR` | Cualquier otro error del gateway |

No hay reintentos, para no repetir un `POST` por error.

## X-Request-ID

Identifica cada petición para seguirla en los logs. El gateway conserva el que llega, lo genera si falta, se lo pasa al micro y lo devuelve en la respuesta. No es un dato de seguridad: el cliente puede enviar el que quiera.

Para buscar una petición en los logs del gateway:

```bash
docker compose logs gateway | grep <id>
```

Los logs no guardan los parámetros de la URL, porque pueden llevar datos sensibles.

## Tests

Levantan el gateway con micros simulados en Docker, en el puerto 18080, sin tocar el entorno de desarrollo. Hace falta Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

## Pendiente

- CORS para el frontend (W3)
- Validación del JWT (W4)
- Límite de peticiones (W5)
- Despliegue (W6) y CI (W7)

## Ramas

`feature/*` → `develop` → `main`, siempre con PR.
