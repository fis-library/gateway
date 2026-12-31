import subprocess
import time
from pathlib import Path

import pytest
import requests

COMPOSE_FILE = Path(__file__).parent / "docker-compose.yml"
BASE_URL = "http://127.0.0.1:18080"
SERVICES = [
    "authentication",
    "catalogue",
    "buddy-reads",
    "stats-progress",
    "notifications",
    "reviews",
    "recommendations",
    "library",
]
# Rutas de Auth con el límite de peticiones estricto.
STRICT_PATHS = [
    "login",
    "register",
    "verify-email",
    "verify-email/resend",
    "password/forgot",
    "password/reset",
]


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", "-f", str(COMPOSE_FILE), *args], check=True, **kwargs)


def wait_for(service, status=200, timeout=40):
    """Espera a que el gateway conteste con ese código para el micro."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = requests.get(f"{BASE_URL}/api/v1/{service}/health", timeout=5).status_code
        except requests.RequestException as error:
            last = error
        if last == status:
            return
        time.sleep(0.5)
    raise AssertionError(f"{service}: se esperaba {status} y lo último fue {last}")


@pytest.fixture(scope="session")
def gateway():
    try:
        compose("up", "-d")
        for service in SERVICES:
            wait_for(service)
        yield
    finally:
        compose("down", "--timeout", "2")


@pytest.fixture
def stopped_service(gateway):
    """Apaga Reseñas durante el test y la vuelve a arrancar al terminar."""
    compose("stop", "--timeout", "2", "reviews")
    yield "reviews"
    compose("start", "reviews")
    wait_for("reviews")
