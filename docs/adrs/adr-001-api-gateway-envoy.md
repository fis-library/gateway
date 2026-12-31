# ADR 001 · Envoy como API Gateway

- **Estado:** aceptado
- **Fecha:** 21/12/2026. Actualizado el 31/12/2026
- **Responsables:** G1 (bloque común 4)
- **Issue:** W1 (#60 de Memoria)

## Decisión

1. El API Gateway de bUkS es **Envoy** (`envoyproxy/envoy`, versión 1.40.2), configurado con un archivo.
2. Vive en su propio repo, `fis-library/gateway`.
3. Solo enruta `/api/v1/<micro>/`, **sin excepciones** por micro.

## Actualización (26/12/2026)

Después de elegir Envoy se decidió que **el JWT lo valida cada micro, no el gateway** (W4, #63 de Memoria, descartada). Así, cada pareja mantiene esa característica avanzada en su micro.

- El gateway reenvía la cabecera `Authorization` sin comprobarla.
- El límite de peticiones (W5) será **solo por IP**. Sin validar el token, el gateway no puede fiarse del usuario que trae.
- **Envoy sigue siendo la opción elegida.** Leer el JWKS de Auth ya no es una ventaja que usemos, y sin ese requisito Kong, APISIX y nginx quedan más cerca. Se mantiene porque da `Retry-After` y el formato de los errores sin scripts, y porque el enrutado y CORS ya funcionan con él.

## Límite de peticiones (31/12/2026)

Decidido en W5 (#64 de Memoria):

- **15 peticiones por minuto e IP en cada ruta sensible** de Auth y **600 para todas las demás juntas**. Son sensibles login, registro, verificación del email y recuperación de la contraseña.
- **Los contadores se guardan en Envoy, sin Redis.** Habrá un solo gateway en la VM. Redis obligaría a mantener dos piezas más y a consultarlas en cada petición. A cambio, los contadores se pierden al reiniciar.
- **La IP es la de la conexión.** `X-Forwarded-For` se ignora, porque el cliente puede falsearla. Con un proxy HTTPS delante habrá que confiar en la que añada él (W6).
- **Solo limita el gateway**, así que los micros no declaran el 429 en su OpenAPI. Lo declara el contrato de `docs`.

El resto del documento recoge la comparación tal como se hizo el 21/12.

## Contexto

El frontend necesita una entrada única a ocho micros hechos por cinco parejas, unos en Django y otro en Node. El reparto inicial proponía nginx, pero después se decidió desplegar en Kubernetes. Todavía no se ha elegido el clúster.

Cuando se tomó esta decisión también estaba abierto si el JWT se validaría en el gateway, en cada micro o en los dos. La herramienta no debía obligarnos a elegir.

### Qué necesitamos

| Requisito | Tarea |
|---|---|
| Enrutar por prefijo a cada micro | W2 |
| Responder los errores propios con `{code, message}` | W2 |
| Generar y propagar `X-Request-ID` | W2 |
| CORS | W3 |
| Validar JWT RS256 con el JWKS de Auth, que permite rotar claves | W4 (descartada después) |
| Limitar por IP y por usuario, con 429 y `Retry-After` | W5 (al final, solo por IP) |
| Funcionar igual en local y en Kubernetes, sin licencia de pago | W6 |

## Opciones comparadas

Comparación hecha con la documentación y el código de cada herramienta a 21/12/2026. Solo se ha ejecutado Envoy (ver [Prueba](#prueba)).

| Opción | Rutas por prefijo | JWT con JWKS | Límite por usuario | Errores `{code, message}` | Local y Kubernetes |
|---|---|---|---|---|---|
| **Envoy 1.40** | Sí | Sí | Sí, con `Retry-After` | Sí, uno por código de estado | Misma imagen y mismo formato |
| Envoy Gateway 1.10 | Sí | Sí | Sí | Sí | Solo Kubernetes; fuera es experimental |
| Kong 3.9 (libre) | Sí | No: clave pública fija | Sí | Con un script propio | Sí |
| APISIX 3.21 | Sí | Sí, con documento de descubrimiento | Sí; `Retry-After` no viene de serie | Sí, en 404, 500, 502 y 503 | Sí |
| nginx | Sí | Solo en la versión de pago | Con módulos o scripts | Sí | Sí |
| KrakenD 3.0 | Solo en la versión de pago | Sí | Sí | Sin comprobar | Sí |

### Por qué no las demás

- **Envoy Gateway:** es la opción más cómoda dentro de Kubernetes, pero su documentación desaconseja el modo sin clúster para producción. Aún no tenemos clúster y necesitamos el gateway en local. Usa Envoy por debajo, así que sigue siendo una evolución posible.
- **Kong:** es la alternativa más cercana y su configuración es más corta. El plugin `jwt` libre no lee un JWKS: habría que copiar la clave pública a mano cada vez que Auth la rote. Además, la última versión libre publicada es la 3.9.
- **APISIX:** es viable y su configuración es más corta. La descartamos por la suma de tres ajustes que Envoy no necesita: Auth tendría que publicar un documento de descubrimiento OpenID, `Retry-After` no viene de serie y su plugin de errores no cubre todos los códigos (faltan, por ejemplo, 401 y 504). Tampoco la hemos probado.
- **nginx:** la validación de JWT oficial es de pago. Las alternativas son módulos de terceros, que obligan a mantener una imagen propia.
- **KrakenD:** las rutas comodín son de pago. Sin ellas habría que declarar cada endpoint de cada micro.

### Por qué Envoy

- Es la opción que cubre los requisitos con menos ajustes: sin licencia, sin scripts y sin cambios en Auth.
- Permite validar el JWT en el gateway, dejarlo a los micros o hacer las dos cosas, cambiando solo la configuración.
- Es software libre (Apache 2.0) y tiene versiones recientes.

## Prueba

El 21/12/2026 se arrancó Envoy 1.40.2 en Docker con un JWKS y un servicio de prueba. El límite era de 3 peticiones por minuto y usuario.

| Petición | Esperado | Obtenido |
|---|---|---|
| Token RS256 válido | 200 | 200 |
| Sin token | 401 | 401 |
| Token firmado con otra clave | 401 | 401 |
| Token caducado | 401 | 401 |
| Un usuario supera su límite | 429 con `Retry-After` | 429, `Retry-After: 20` |
| Otro usuario, a la vez | 200 | 200 |

El 429 llega por defecto como texto plano. Habrá que darle el formato `{code, message}` en W5. La prueba no cubre CORS, `X-Request-ID`, los errores de un micro caído ni Kubernetes.

## Rutas

| Ruta | Destino | Grupo |
|---|---|---|
| `/api/v1/authentication/` | `authentication:8000` | G1 |
| `/api/v1/catalogue/` | `catalogue:8000` | G1 |
| `/api/v1/buddy-reads/` | `buddy-reads:8000` | G2 |
| `/api/v1/stats-progress/` | `stats-progress:8000` | G3 |
| `/api/v1/notifications/` | `notifications:8000` | G3 |
| `/api/v1/reviews/` | `reviews:8000` | G4 |
| `/api/v1/recommendations/` | `recommendations:8000` | G4 |
| `/api/v1/library/` | `library:8000` | G5 |
| Cualquier otra | 404 `{code, message}` | — |

- La ruta llega al micro **completa**, sin quitar el prefijo.
- También pasa la ruta sin nada detrás, como `/api/v1/reviews`: es la colección principal de algunos micros.
- En local, el gateway escucha en `http://localhost:8080`, el puerto que ya usa el proxy del frontend.
- Las llamadas entre micros van por la red interna y no pasan por el gateway.

### Por qué un prefijo estricto

Hoy varios micros cuelgan parte de sus rutas directamente de `/api/v1/`. Reviews, Recommendations y Library comparten `/api/v1/health`, así que el gateway no podría saber a cuál va la petición. Las excepciones evitarían cambios ahora, pero la tabla dejaría de ser predecible y habría que quitarlas después.

### Por qué un repo propio

El gateway tiene su propia imagen, su CI y sus versiones, como cualquier micro. Se descartó guardarlo dentro de `app`, que integra los demás repos.

## Consecuencias

**A favor**
- Los micros se añaden o cambian en un solo sitio, siempre con la misma regla.
- Auth puede cambiar sus claves sin tocar el gateway.

**En contra**
- La configuración de Envoy es larga y cuesta más de leer que la de Kong o nginx.
- Los límites se cuentan en cada réplica. Con varias réplicas, uno global necesita un servicio aparte con Redis.
- Como el gateway no valida el JWT, las peticiones sin un token válido llegan hasta el micro, y no se puede limitar por usuario.
- Los grupos con rutas fuera de su prefijo tienen que moverlas.
- `app` tendrá un submódulo más.

**Pendiente**
- Cómo se despliega en el clúster: Envoy con este mismo archivo o Envoy Gateway (W6).

## Cuándo revisar esta decisión

Si se elige un clúster en el que Envoy Gateway simplifique el despliegue, o si mantener el archivo de Envoy nos cuesta más de lo que aporta. Si llega a haber varias réplicas del gateway, hay que revisar también los contadores: cada una llevaría su cuenta.

## Fuentes

- Envoy: [JWT](https://www.envoyproxy.io/docs/envoy/v1.40.2/configuration/http/http_filters/jwt_authn_filter), [límites](https://www.envoyproxy.io/docs/envoy/v1.40.2/configuration/http/http_filters/local_rate_limit_filter) y [errores propios](https://www.envoyproxy.io/docs/envoy/v1.40.2/configuration/http/http_conn_man/local_reply)
- Envoy Gateway: [modo sin Kubernetes](https://gateway.envoyproxy.io/docs/tasks/operations/standalone-deployment-mode/) y [límite global con Redis](https://gateway.envoyproxy.io/docs/tasks/traffic/global-rate-limit/)
- Kong: [plugin JWT](https://developer.konghq.com/plugins/jwt/) y [versiones publicadas](https://github.com/Kong/kong/releases)
- APISIX: [openid-connect](https://apisix.apache.org/docs/apisix/plugins/openid-connect/), [error-page](https://github.com/apache/apisix/blob/3.21.0/docs/en/latest/plugins/error-page.md) y [limit-count](https://github.com/apache/apisix/blob/3.21.0/docs/en/latest/plugins/limit-count.md)
- nginx: [módulo JWT](https://nginx.org/en/docs/http/ngx_http_auth_jwt_module.html)
- KrakenD: [rutas comodín](https://www.krakend.io/docs/enterprise/endpoints/wildcard/), [JWT](https://www.krakend.io/docs/authorization/jwt-validation/) y [límites](https://www.krakend.io/docs/endpoints/rate-limit/)
- bUkS: [convenciones](https://github.com/fis-library/docs/blob/main/infrastructure/conventions.md) y [reparto de bloques](https://github.com/fis-library/docs/blob/main/infrastructure/shared-blocks.md)
