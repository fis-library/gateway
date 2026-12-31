"""Límite de peticiones por IP.

Las peticiones salen de los contenedores de los micros simulados: cada uno tiene su IP.
Cada test usa un contenedor distinto para no gastar el límite de los demás.
"""
import json
import time

import pytest

from conftest import SERVICES, STRICT_PATHS, compose

pytestmark = pytest.mark.usefixtures("gateway")

GENERAL_LIMIT = 600
STRICT_LIMIT = 15
AUTH = "/api/v1/authentication"
FRONTEND = "http://localhost:5173"

# Hace las peticiones seguidas por la misma conexión, sin retocar la ruta.
CLIENT = """
import http.client, json, sys
connection = http.client.HTTPConnection("gateway", 8080, timeout=25)
responses = []
for method, path, headers in json.load(sys.stdin):
    connection.request(method, path, headers=headers)
    response = connection.getresponse()
    body = response.read().decode()
    responses.append({
        "status": response.status,
        "headers": {name.lower(): value for name, value in response.getheaders()},
        "body": body,
    })
print(json.dumps(responses))
"""


def send_calls(client, calls):
    """Envía peticiones `(método, ruta, cabeceras)` desde el contenedor `client`.

    Para comprobar que un límite está agotado, hay que gastarlo en la misma llamada:
    entre dos llamadas pueden pasar los segundos que tarda en recuperarse una petición.
    """
    result = compose(
        "exec", "-T", client, "python", "-c", CLIENT, input=json.dumps(calls), capture_output=True, text=True
    )
    return json.loads(result.stdout)


def send(client, paths, method="GET", headers=None):
    """Envía a cada ruta una petición con el mismo método y las mismas cabeceras."""
    return send_calls(client, [(method, path, headers or {}) for path in paths])


def statuses(responses):
    return [response["status"] for response in responses]


@pytest.mark.parametrize("path", STRICT_PATHS)
def test_strict_route_has_its_own_limit(path):
    # El mismo cliente en las seis: agotar una no gasta las demás.
    responses = send("catalogue", [f"{AUTH}/{path}"] * (STRICT_LIMIT + 1), method="POST")
    assert statuses(responses) == [200] * STRICT_LIMIT + [429]


def test_general_limit_adds_up_all_services_but_not_strict_routes():
    # Un margen de 100, porque el contador se rellena mientras se envían.
    paths = [f"/api/v1/{SERVICES[i % len(SERVICES)]}/health" for i in range(GENERAL_LIMIT + 100)]
    received = statuses(send("authentication", paths))
    assert received[:GENERAL_LIMIT] == [200] * GENERAL_LIMIT
    assert 429 in received[GENERAL_LIMIT:]

    assert statuses(send("authentication", [f"{AUTH}/login"])) == [200]


def test_blocked_ip_does_not_affect_others():
    path = f"{AUTH}/login"
    assert statuses(send("notifications", [path] * (STRICT_LIMIT + 1)))[-1] == 429
    assert statuses(send("library", [path])) == [200]


def test_forged_ip_does_not_avoid_the_limit():
    path = f"{AUTH}/login"
    calls = [("GET", path, {})] * STRICT_LIMIT + [("GET", path, {"X-Forwarded-For": "203.0.113.7"})]
    assert statuses(send_calls("stats-progress", calls)) == [200] * STRICT_LIMIT + [429]


def test_other_spellings_do_not_avoid_the_strict_limit():
    spellings = [f"{AUTH}/login?x=1", f"{AUTH}/logi%6E", f"{AUTH}/x/../login"]
    received = statuses(send("buddy-reads", [f"{AUTH}/login"] * STRICT_LIMIT + spellings))
    assert received == [200] * STRICT_LIMIT + [429] * len(spellings)


@pytest.mark.parametrize("path", ["password%2Fforgot", "password%2Freset", "verify-email%2Fresend"])
def test_escaped_slashes_are_rejected(path):
    # Auth lee %2F como `/`: si pasara, tendría el límite general en vez del estricto.
    [response] = send("library", [f"{AUTH}/{path}"], method="POST")
    assert response["status"] == 400
    assert json.loads(response["body"])["code"] == "GATEWAY_ERROR"


def test_preflights_are_free_and_429_is_readable_by_frontend():
    path = f"{AUTH}/login"
    preflight = {"Origin": FRONTEND, "Access-Control-Request-Method": "POST"}
    assert set(statuses(send("recommendations", [path] * (STRICT_LIMIT + 5), "OPTIONS", preflight))) == {200}

    headers = {"Origin": FRONTEND, "X-Request-ID": "abc-123"}
    responses = send("recommendations", [path] * (STRICT_LIMIT + 1), "POST", headers)
    assert statuses(responses) == [200] * STRICT_LIMIT + [429]

    limited = responses[-1]
    assert limited["headers"]["content-type"] == "application/json"
    assert json.loads(limited["body"]) == {
        "code": "RATE_LIMITED",
        "message": "Demasiadas peticiones. Espera unos segundos.",
    }
    assert limited["headers"]["x-request-id"] == "abc-123"
    assert limited["headers"]["access-control-allow-origin"] == FRONTEND
    assert "retry-after" in limited["headers"]["access-control-expose-headers"]

    # Quien espera lo que dice Retry-After vuelve a entrar.
    wait = int(limited["headers"]["retry-after"])
    assert 1 <= wait <= 60 / STRICT_LIMIT
    time.sleep(wait)
    assert statuses(send("recommendations", [path])) == [200]
