from fastapi.testclient import TestClient

import app as app_module
from app import build_app


def test_spa_fallback_serves_index_when_dist_exists(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<div id='root'></div>", encoding="utf-8")
    monkeypatch.setenv("VR_FRONTEND_DIST", str(tmp_path))

    client = TestClient(build_app())

    response = client.get("/decision")
    assert response.status_code == 200
    assert response.text == "<div id='root'></div>"


def test_cloud_mode_does_not_run_windows_portfolio_sync(monkeypatch):
    monkeypatch.setenv("VR_DISABLE_LOCAL_SYNC", "1")
    monkeypatch.setattr(app_module, "sync_now", lambda: (_ for _ in ()).throw(AssertionError("must not run")))

    response = TestClient(build_app()).post("/api/portfolio/sync")

    assert response.status_code == 503
