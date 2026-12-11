from pathlib import Path

from app import worker

DATA = Path(__file__).resolve().parents[2] / "data"


def _dataset_with_reference(client):
    ds = client.post("/api/datasets", json={"name": "Stats"}).json()["id"]
    client.post(
        f"/api/datasets/{ds}/ingestions?filename=room-measurements-2026-10-05.csv",
        content=(DATA / "room-measurements-2026-10-05.csv").read_bytes(),
        headers={"content-type": "text/csv"},
    )
    worker.run_once()
    return ds


def test_stats_reference(client):
    ds = _dataset_with_reference(client)
    rooms = client.get(f"/api/datasets/{ds}/stats?room=A101").json()["rooms"]
    assert len(rooms) == 1
    a101 = rooms[0]
    assert a101["measurements"] == 21
    assert a101["co2_avg"] == 636.1
    assert a101["co2_min"] == 430
    assert a101["co2_max"] == 1092


def test_reversed_period(client):
    ds = _dataset_with_reference(client)
    r = client.get(
        f"/api/datasets/{ds}/stats",
        params={"from": "2026-10-06T00:00:00+00:00", "to": "2026-10-05T00:00:00+00:00"},
    )
    assert r.status_code == 422


def test_retry_succeeded_is_conflict(client):
    ds = _dataset_with_reference(client)
    succeeded = client.get(f"/api/datasets/{ds}/ingestions").json()[0]["id"]
    r = client.post(f"/api/ingestions/{succeeded}/retry")
    assert r.status_code == 409


def test_retry_failed_resets(client):
    ds = client.post("/api/datasets", json={"name": "Retry"}).json()["id"]
    up = client.post(
        f"/api/datasets/{ds}/ingestions?filename=invalid-header.csv",
        content=(DATA / "invalid-header.csv").read_bytes(),
        headers={"content-type": "text/csv"},
    ).json()
    worker.run_once()
    assert client.get(f"/api/ingestions/{up['id']}").json()["status"] == "failed"
    r = client.post(f"/api/ingestions/{up['id']}/retry")
    assert r.status_code == 200
    assert r.json()["status"] == "pending"
    assert r.json()["error_message"] is None
