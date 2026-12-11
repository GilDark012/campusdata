from pathlib import Path

from app import worker

DATA = Path(__file__).resolve().parents[2] / "data"


def _upload(client, dataset_id, name):
    content = (DATA / name).read_bytes()
    return client.post(
        f"/api/datasets/{dataset_id}/ingestions?filename={name}",
        content=content,
        headers={"content-type": "text/csv"},
    )


def _dataset(client):
    return client.post("/api/datasets", json={"name": "Test"}).json()["id"]


def test_reference_file(client):
    ds = _dataset(client)
    up = _upload(client, ds, "room-measurements-2026-10-05.csv")
    assert up.status_code == 202
    assert up.json()["status"] == "pending"
    worker.run_once()
    res = client.get(f"/api/ingestions/{up.json()['id']}").json()
    assert (res["status"], res["rows_accepted"], res["rows_rejected"], res["rows_duplicate"]) == (
        "succeeded", 63, 0, 0,
    )
    assert client.get(f"/api/datasets/{ds}").json()["measurement_count"] == 63


def test_error_file(client):
    ds = _dataset(client)
    up = _upload(client, ds, "measurements-with-errors.csv")
    worker.run_once()
    res = client.get(f"/api/ingestions/{up.json()['id']}").json()
    assert (res["rows_accepted"], res["rows_rejected"], res["rows_duplicate"]) == (4, 7, 1)
    lines = [(e["line"], e["reason"]) for e in res["errors"]]
    assert lines == [
        (5, "Invalid co2_ppm"),
        (6, "Invalid humidity_pct"),
        (7, "Invalid measured_at"),
        (8, "Invalid room"),
        (9, "measured_at in the future"),
        (10, "Invalid temperature_c"),
        (12, "Expected 5 columns"),
    ]


def test_invalid_header(client):
    ds = _dataset(client)
    up = _upload(client, ds, "invalid-header.csv")
    worker.run_once()
    res = client.get(f"/api/ingestions/{up.json()['id']}").json()
    assert res["status"] == "failed"
    assert res["error_message"] == "Invalid header"
    assert client.get(f"/api/datasets/{ds}").json()["measurement_count"] == 0


def test_reupload_is_idempotent(client):
    ds = _dataset(client)
    _upload(client, ds, "room-measurements-2026-10-05.csv")
    worker.run_once()
    up = _upload(client, ds, "room-measurements-2026-10-05.csv")
    worker.run_once()
    res = client.get(f"/api/ingestions/{up.json()['id']}").json()
    assert (res["rows_accepted"], res["rows_duplicate"]) == (0, 63)
    assert client.get(f"/api/datasets/{ds}").json()["measurement_count"] == 63


def test_upload_rejections(client):
    ds = _dataset(client)
    # empty body
    assert client.post(
        f"/api/datasets/{ds}/ingestions?filename=x.csv",
        content=b"", headers={"content-type": "text/csv"},
    ).status_code == 422
    # wrong content type
    assert client.post(
        f"/api/datasets/{ds}/ingestions?filename=x.csv",
        content=b"a,b", headers={"content-type": "application/json"},
    ).status_code == 415
    # bad filename
    assert client.post(
        f"/api/datasets/{ds}/ingestions?filename=a/b.csv",
        content=b"a,b", headers={"content-type": "text/csv"},
    ).status_code == 422


def test_upload_missing_dataset(client):
    missing = "00000000-0000-0000-0000-000000000000"
    r = client.post(
        f"/api/datasets/{missing}/ingestions?filename=x.csv",
        content=b"room,measured_at,co2_ppm,temperature_c,humidity_pct\n",
        headers={"content-type": "text/csv"},
    )
    assert r.status_code == 404
