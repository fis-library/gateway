import pytest
import requests

from conftest import BASE_URL

pytestmark = pytest.mark.usefixtures("gateway")

FRONTEND = "http://localhost:5173"
OTHER_ORIGINS = [
    "http://malo.com",
    "http://localhost:5174",
    "https://localhost:5173",
    "http://localhost:5173.malo.com",
    "null",
]


def call(path, origin=FRONTEND, **kwargs):
    return requests.get(BASE_URL + path, headers={"Origin": origin}, timeout=25, **kwargs)


def preflight(path, origin=FRONTEND, method="GET"):
    """La pregunta previa que hace el navegador antes de la petición de verdad."""
    return requests.options(
        BASE_URL + path,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "authorization,content-type,x-request-id",
        },
        timeout=25,
    )


def header_list(response, name):
    return {value.strip().lower() for value in response.headers[name].split(",")}


# --- Pregunta previa (OPTIONS) ---


def test_preflight_from_frontend_is_allowed():
    response = preflight("/api/v1/catalogue/books", method="DELETE")
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND
    assert header_list(response, "Access-Control-Allow-Methods") == {"get", "post", "put", "patch", "delete"}
    assert header_list(response, "Access-Control-Allow-Headers") == {"authorization", "content-type", "x-request-id"}
    assert response.headers["Access-Control-Max-Age"] == "600"


def test_preflight_is_answered_even_if_service_is_stopped(stopped_service):
    response = preflight(f"/api/v1/{stopped_service}/things")
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND


def test_preflight_of_unknown_route_is_allowed():
    # Sin este permiso, el navegador no llegaría a hacer la petición ni a leer el 404.
    response = preflight("/api/v1/catalogo/books")
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND


@pytest.mark.parametrize("origin", OTHER_ORIGINS)
def test_preflight_from_other_origin_is_not_allowed_nor_forwarded(origin):
    response = preflight("/api/v1/catalogue/books", origin)
    assert "Access-Control-Allow-Origin" not in response.headers
    # El micro simulado contesta con su nombre a todo lo que le llega.
    assert "catalogue" not in response.text


# --- Petición de verdad ---


def test_response_is_readable_by_frontend():
    response = call("/api/v1/catalogue/books")
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND
    assert header_list(response, "Access-Control-Expose-Headers") == {"x-request-id", "location", "retry-after"}


@pytest.mark.parametrize("origin", OTHER_ORIGINS)
def test_response_is_not_readable_by_other_origins(origin):
    assert "Access-Control-Allow-Origin" not in call("/api/v1/catalogue/books", origin).headers


def test_cookies_are_not_allowed():
    for response in (preflight("/api/v1/catalogue/books"), call("/api/v1/catalogue/books")):
        assert "Access-Control-Allow-Credentials" not in response.headers


# --- Errores: el frontend tiene que poder leerlos ---


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/v1/catalogo/books", 404, "NOT_FOUND"),
        ("/api/v1/library/garbage", 502, "BAD_GATEWAY"),
        ("/api/v1/library/slow", 504, "GATEWAY_TIMEOUT"),
        ("/api/v1/library/status/404", 404, "SERVICE_OWN_ERROR"),
    ],
)
def test_errors_are_readable_by_frontend(path, status, code):
    response = call(path)
    assert response.status_code == status
    assert response.json()["code"] == code
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND


def test_stopped_service_error_is_readable_by_frontend(stopped_service):
    response = call(f"/api/v1/{stopped_service}/things")
    assert response.status_code == 503
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND


def test_unknown_route_is_not_readable_by_other_origins():
    response = call("/api/v1/catalogo/books", "http://malo.com")
    assert response.status_code == 404
    assert "Access-Control-Allow-Origin" not in response.headers
