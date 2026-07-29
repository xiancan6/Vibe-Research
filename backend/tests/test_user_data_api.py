from fastapi.testclient import TestClient

import app as app_module


client = TestClient(app_module.app)


def test_user_data_rejects_unknown_kind():
    assert client.get("/api/user-data/theme").status_code == 404


def test_user_data_round_trips_deduplicated_watchlist(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("VR_DATA_DIR", str(tmp_path))

    response = client.put(
        "/api/user-data/watchlist",
        json={"data": ["600519", "600519"]},
    )

    assert response.status_code == 200
    assert client.get("/api/user-data/watchlist").json()["data"] == ["600519"]


def test_user_data_rejects_malformed_notes(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("VR_DATA_DIR", str(tmp_path))

    response = client.put(
        "/api/user-data/notes",
        json={"data": [{"id": "n1", "kind": "review", "title": "t", "content": "c"}]},
    )

    assert response.status_code == 400
