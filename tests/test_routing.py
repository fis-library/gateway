import uuid

import pytest
import requests

from conftest import BASE_URL, SERVICES, compose, wait_for

pytestmark = pytest.mark.usefixtures("gateway")


def call(path, method="GET", **kwargs):
    return requests.request(method, BASE_URL + path, timeout=25, **kwargs)


def assert_gateway_error(response, status, code):
    assert response.status_code == status
    assert response.headers["Content-Type"] == "application/json"
    body = response.json()
    assert set(body) == {"code", "message"}
    assert body["code"] == code
    assert body["message"]


# --- Enrutado ---


@pytest.mark.parametrize("service", SERVICES)
def test_each_prefix_reaches_its_service(service):
    response = call(f"/api/v1/{service}/things/1?q=garc%C3%ADa&limit=2")
    assert response.status_code == 200
    assert response.json()["service"] == service
    assert response.json()["path"] == f"/api/v1/{service}/things/1?q=garc%C3%ADa&limit=2"


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("ending", ["", "/", "?page=2"])
def test_base_path_reaches_its_service(service, ending):
    response = call(f"/api/v1/{service}{ending}")
    assert response.status_code == 200
    assert response.json()["service"] == service
    assert response.json()["path"] == f"/api/v1/{service}{ending}"


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_method_body_and_token_are_kept(method):
    response = call(
        "/api/v1/catalogue/books",
        method,
        data='{"title": "Rayuela"}',
        headers={"Authorization": "Bearer dummy-u-1", "Content-Type": "application/json"},
    )
    received = response.json()
    assert received["method"] == method
    assert received["body"] == '{"title": "Rayuela"}'
    assert received["headers"]["authorization"] == "Bearer dummy-u-1"
    assert received["headers"]["content-type"] == "application/json"


@pytest.mark.parametrize(
    "path",
    ["/", "/api/v1/", "/api/v1/health", "/api/v1/catalogueX", "/api/v1/catalogueX/books", "/api/v2/catalogue/books"],
)
def test_unknown_route_returns_404(path):
    assert_gateway_error(call(path), 404, "NOT_FOUND")


def test_dot_segments_are_resolved_before_routing():
    request = requests.Request("GET", BASE_URL).prepare()
    request.url = BASE_URL + "/api/v1/catalogue/../authentication/users"
    received = requests.Session().send(request, timeout=25).json()
    assert received["service"] == "authentication"
    assert received["path"] == "/api/v1/authentication/users"


# --- Errores ---


def test_stopped_service_returns_503_and_recovers(stopped_service):
    assert_gateway_error(call(f"/api/v1/{stopped_service}/things"), 503, "SERVICE_UNAVAILABLE")
    for service in SERVICES:
        if service != stopped_service:
            assert call(f"/api/v1/{service}/health").status_code == 200

    compose("start", stopped_service)
    wait_for(stopped_service)


def test_invalid_response_returns_502():
    assert_gateway_error(call("/api/v1/library/garbage"), 502, "BAD_GATEWAY")


def test_slow_service_returns_504():
    assert_gateway_error(call("/api/v1/library/slow"), 504, "GATEWAY_TIMEOUT")


@pytest.mark.parametrize("status", [404, 422, 429, 500, 502, 503, 504])
def test_service_errors_are_not_modified(status):
    response = call(f"/api/v1/library/status/{status}")
    assert response.status_code == status
    assert response.json() == {"code": "SERVICE_OWN_ERROR", "message": "library", "details": {"a": 1}}


# --- X-Request-ID ---


def test_request_id_from_client_is_kept():
    request_id = str(uuid.uuid4())
    response = call("/api/v1/catalogue/books", headers={"X-Request-ID": request_id})
    assert response.json()["headers"]["x-request-id"] == request_id
    assert response.headers["X-Request-ID"] == request_id


def test_request_id_is_generated_when_missing():
    first, second = call("/api/v1/catalogue/books"), call("/api/v1/catalogue/books")
    assert uuid.UUID(first.headers["X-Request-ID"])
    assert first.json()["headers"]["x-request-id"] == first.headers["X-Request-ID"]
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


@pytest.mark.parametrize("path", ["/api/v1/nope", "/api/v1/library/garbage"])
def test_gateway_errors_include_request_id(path):
    response = call(path, headers={"X-Request-ID": "abc-123"})
    assert response.headers["X-Request-ID"] == "abc-123"
