"""Revisa envoy.yaml sin arrancar nada.

Envoy no comprueba al arrancar que cada ruta apunte a un cluster que existe
(`validate_clusters: false`, por la última ruta). Lo comprueban estos tests.
"""
from pathlib import Path

import yaml

from conftest import SERVICES, STRICT_PATHS

CONFIG = yaml.safe_load((Path(__file__).parents[1] / "envoy.yaml").read_text(encoding="utf-8"))["static_resources"]
HTTP = CONFIG["listeners"][0]["filter_chains"][0]["filters"][0]["typed_config"]
ROUTES = HTTP["route_config"]["virtual_hosts"][0]["routes"]
RATE_LIMIT = "envoy.filters.http.local_ratelimit"
STRICT_ROUTES = [route for route in ROUTES if RATE_LIMIT in route.get("typed_per_filter_config", {})]
SERVICE_ROUTES, LAST_ROUTE = ROUTES[len(STRICT_ROUTES) : -1], ROUTES[-1]
CLUSTERS = [cluster["name"] for cluster in CONFIG["clusters"]]


def test_last_route_catches_everything_else():
    assert LAST_ROUTE["match"] == {"prefix": "/"}, "La ruta con prefix '/' tiene que ser la última"
    assert LAST_ROUTE["route"]["cluster"] not in CLUSTERS
    assert LAST_ROUTE["route"]["cluster_not_found_response_code"] == "NOT_FOUND"


def test_each_service_route_points_to_its_cluster():
    for route in SERVICE_ROUTES:
        name = route["route"]["cluster"]
        assert route["match"] == {"path_separated_prefix": f"/api/v1/{name}"}
        assert name in CLUSTERS, f"La ruta de {name} apunta a un cluster que no existe"


def test_strict_routes_go_first_and_reach_auth():
    # Debajo de la ruta de Auth no se alcanzarían y se quedarían con el límite general.
    assert ROUTES[: len(STRICT_ROUTES)] == STRICT_ROUTES
    assert [route["match"] for route in STRICT_ROUTES] == [
        {"path": f"/api/v1/authentication/{path}"} for path in STRICT_PATHS
    ]
    auth = next(route for route in SERVICE_ROUTES if route["route"]["cluster"] == "authentication")
    assert all(route["route"] == auth["route"] for route in STRICT_ROUTES)


def test_every_limit_counts_by_ip():
    general = next(f["typed_config"] for f in HTTP["http_filters"] if f["name"] == RATE_LIMIT)
    for limit in [general] + [route["typed_per_filter_config"][RATE_LIMIT] for route in STRICT_ROUTES]:
        assert limit["rate_limits"] == [{"actions": [{"remote_address": {}}]}]
        assert [descriptor["entries"] for descriptor in limit["descriptors"]] == [[{"key": "remote_address"}]]
        # Por defecto Envoy solo recuerda 20 IP.
        assert limit["max_dynamic_descriptors"] == 1000


def test_routes_clusters_and_tested_services_match():
    routes = [route["route"]["cluster"] for route in SERVICE_ROUTES]
    assert sorted(routes) == sorted(CLUSTERS) == sorted(SERVICES)


def test_each_cluster_points_to_its_service():
    for cluster in CONFIG["clusters"]:
        assignment = cluster["load_assignment"]
        address = assignment["endpoints"][0]["lb_endpoints"][0]["endpoint"]["address"]["socket_address"]
        assert assignment["cluster_name"] == cluster["name"]
        assert address == {"address": cluster["name"], "port_value": 8000}
