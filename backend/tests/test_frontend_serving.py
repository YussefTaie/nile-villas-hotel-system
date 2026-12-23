from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.frontend import serve_frontend


def test_built_frontend_serves_spa_and_preserves_api_errors(tmp_path):
    (tmp_path / "index.html").write_text("<html>Frontend</html>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log('app')", encoding="utf-8")
    app = FastAPI()
    serve_frontend(app, tmp_path, "/api/v1")
    with TestClient(app) as client:
        assert client.get("/invoices/12").text == "<html>Frontend</html>"
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/api/v1/missing").status_code == 404
