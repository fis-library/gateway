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

Solo pasan `/api/v1/<micro>` y todo lo que cuelga de ella, y la ruta llega completa al micro. Los micros son `authentication`, `catalogue`, `buddy-reads`, `stats-progress`, `notifications`, `reviews`, `recommendations` y `library`.

Para añadir otro, en `envoy.yaml`: una ruta en `routes`, **encima de la última**, y su cluster en `clusters`. Añade también su nombre en los tests.

Una ruta con una barra codificada (`%2F` o `%5C`) se rechaza con 400, porque serviría para saltarse el límite estricto. En los parámetros, detrás de `?`, sí se pueden usar.

La última ruta recoge todo lo que no es de ningún micro y devuelve 404. Lo que se ponga debajo nunca se alcanza.

## Autenticación

El gateway **no valida el JWT**: pasa la cabecera `Authorization` tal cual y la valida cada micro.

## Errores

Los errores de los micros llegan sin cambios. Los del propio gateway tienen el formato común:

```json
{ "code": "SERVICE_UNAVAILABLE", "message": "El servicio no está disponible. Inténtalo más tarde." }
```

| Estado | `code` | Cuándo |
|---|---|---|
| 404 | `NOT_FOUND` | La ruta no es de ningún micro |
| 429 | `RATE_LIMITED` | La IP ha hecho demasiadas peticiones ([límites](#límite-de-peticiones)) |
| 502 | `BAD_GATEWAY` | El micro ha dado una respuesta que no es HTTP válido |
| 503 | `SERVICE_UNAVAILABLE` | El micro está apagado o no existe |
| 504 | `GATEWAY_TIMEOUT` | El micro tarda más de 15 segundos |
| Otro | `GATEWAY_ERROR` | Cualquier otro error del gateway |

No hay reintentos, para no repetir un `POST` por error.

## Límite de peticiones

El gateway limita las peticiones **por IP**. Al pasarse responde 429, y `Retry-After` dice cuántos segundos hay que esperar.

| Rutas | Por minuto e IP | Contador |
|---|---|---|
| De Auth: `login`, `register`, `verify-email`, `verify-email/resend`, `password/forgot` y `password/reset` | 15 | Uno por ruta |
| Todas las demás, incluidas `/health` y `/ready` | 600 | Uno para todas juntas |

- Se pueden gastar todas de golpe. Después se recuperan poco a poco: una cada 4 segundos en las estrictas y 10 por segundo en las demás.
- Las peticiones a las rutas estrictas no gastan del límite general, y los `OPTIONS` del navegador no gastan de ninguno.
- Los contadores están en la memoria de Envoy: se ponen a cero al reiniciar el gateway.
- Quienes comparten IP comparten límite, por ejemplo en la misma wifi. En local, con Docker Desktop, todo lo que sale de tu equipo cuenta como una sola IP.
- Las llamadas entre micros no pasan por el gateway y no gastan.

### Cambiar los límites

En `envoy.yaml`, busca `LÍMITE GENERAL` o `LÍMITE ESTRICTO` y cambia `max_tokens` (cuántas se pueden hacer de golpe) y `tokens_per_fill` (cuántas se recuperan por minuto). Cambia también los números de `tests/test_rate_limit.py` y de esta tabla.

Para que otra ruta sea estricta, copia una de las que usan `*strict_limit`, déjala **encima** de la ruta de su micro y añádela a `STRICT_PATHS` en `tests/conftest.py`. Si no es de Auth, hay que adaptar también los tests.

## CORS

El navegador solo deja que una página lea las respuestas del gateway si su origen está permitido. Hoy lo está `http://localhost:5173`, el frontend en desarrollo.

- **Los micros no deben configurar CORS.** Lo hace el gateway para todos; si lo hacen los dos, las cabeceras pueden duplicarse y el navegador bloquea la respuesta.
- Por el proxy de Vite no interviene CORS. Hace falta al llamar directamente al gateway.
- El frontend puede leer las cabeceras `X-Request-ID`, `Location` y `Retry-After`.
- No se permiten cookies: el token va en `Authorization`.
- CORS solo afecta a los navegadores. No sustituye a la validación del JWT, que hace cada micro.

### Dónde se configuran los orígenes

Las convenciones reservan la variable `CORS_ALLOWED_ORIGINS`, pero Envoy no lee variables de entorno en su archivo. Había dos opciones:

| | A. Fijos en `envoy.yaml` (elegida) | B. Con `CORS_ALLOWED_ORIGINS` |
|---|---|---|
| Cómo funciona | Los orígenes se escriben en el archivo | Un script genera el archivo a partir de una plantilla al arrancar |
| A favor | Lo que se lee es lo que se ejecuta, sin piezas de más | Cumple la convención, y cada entorno tiene su lista |
| En contra | Añadir un origen exige un PR, y todos los entornos comparten la lista | Hay que mantener el script y la plantilla, y un fallo suyo impide arrancar el gateway |

Empezamos con la **A** porque hoy solo hay un entorno y un origen, y pasar a la B más adelante cuesta lo mismo que hacerlo ahora. Hay que revisarlo al desplegar (W6), si producción necesita una lista distinta.

## X-Request-ID

Identifica cada petición para seguirla en los logs. El gateway conserva el que llega, lo genera si falta, se lo pasa al micro y lo devuelve en la respuesta. No es un dato de seguridad: el cliente puede enviar el que quiera.

Para buscar una petición en los logs del gateway:

```bash
docker compose logs gateway | grep <id>
```

Los logs no guardan los parámetros de la URL, porque pueden llevar datos sensibles.

## Tests

Levantan el gateway con micros simulados en Docker, en el puerto 18080, sin tocar el entorno de desarrollo. Hace falta Python 3.12.

`tests/test_config.py` solo revisa `envoy.yaml` y no necesita Docker. Pásalo al añadir un micro: Envoy no avisa si una ruta apunta a un cluster que no existe.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

## Pendiente

- Despliegue (W6):
  - Si hay un proxy HTTPS delante, añadir `xff_num_trusted_hops: 1` en `envoy.yaml`. Sin eso, todos los usuarios compartirían el límite de peticiones. El proxy tiene que añadir la IP del cliente a `X-Forwarded-For`, y el puerto del gateway no debe quedar abierto a internet, porque se podría falsear la IP
  - Añadir en `envoy.yaml` el dominio del frontend de producción a los orígenes de CORS, si no es el mismo que el del gateway
- CI (W7)

## Ramas

`feature/*` → `develop` → `main`, siempre con PR.
