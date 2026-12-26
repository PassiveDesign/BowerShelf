import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from bowershelf import __version__


def test_health_returns_version(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    assert tomllib.loads(pyproject.read_text("utf-8"))["project"]["version"] == __version__


def test_index_and_openapi(client: TestClient) -> None:
    assert "<title>BowerShelf</title>" in client.get("/").text
    assert client.get("/api/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 404
