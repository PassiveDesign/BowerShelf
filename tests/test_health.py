import json
import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from bowershelf import __version__
from bowershelf.app import create_app
from bowershelf.config import Settings
from tests.conftest import cheap_hasher


def test_health_returns_version(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    assert tomllib.loads(pyproject.read_text("utf-8"))["project"]["version"] == __version__


def test_version_matches_the_web_app() -> None:
    package = Path(__file__).parents[1] / "web" / "package.json"
    assert json.loads(package.read_text("utf-8"))["version"] == __version__


def test_openapi_and_no_docs_page(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 404


def test_the_built_web_app_is_served(tmp_path: Path) -> None:
    built = tmp_path / "dist"
    (built / "assets").mkdir(parents=True)
    (built / "index.html").write_text("<title>BowerShelf</title>", "utf-8")
    (built / "assets" / "app-1.js").write_text("export {};", "utf-8")
    settings = Settings(config_dir=tmp_path / "config")
    app = create_app(settings, hasher=cheap_hasher(), web_dir=built)
    page = {"Accept": "text/html"}
    forever = "public, max-age=31536000, immutable"
    with TestClient(app) as client:
        replies = [
            (client.get("/", headers=page), 200, "no-cache"),
            (client.get("/title/x", headers=page), 200, "no-cache"),
            (client.get("/assets/app-1.js"), 200, forever),
            (client.get("/assets/missing.js"), 404, "no-cache"),
            (client.get("/docs"), 404, "no-cache"),
            (client.get("/api/v1/session", headers=page), 401, "no-store"),
        ]
    for response, status, caching in replies:
        assert response.status_code == status, response.url
        assert response.headers["cache-control"] == caching, response.url
        assert "default-src 'self'" in response.headers["content-security-policy"]
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "same-origin"
    assert all("<title>BowerShelf</title>" in response.text for response, _, _ in replies[:2])
    assert replies[-1][0].json()["detail"]["code"] == "not_signed_in"
