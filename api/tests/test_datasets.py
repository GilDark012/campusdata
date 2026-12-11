def test_create_minimal(client):
    r = client.post("/api/datasets", json={"name": "Room A"})
    assert r.status_code == 201
    body = r.json()
    assert body["owner"] == "Team"
    assert body["description"] is None
    assert body["measurement_count"] == 0
    assert body["created_at"].endswith("Z")


def test_create_trims_name(client):
    r = client.post("/api/datasets", json={"name": "  Building B  "})
    assert r.status_code == 201
    assert r.json()["name"] == "Building B"


def test_reject_short_name(client):
    assert client.post("/api/datasets", json={"name": "ab"}).status_code == 422
    assert client.post("/api/datasets", json={"name": "   "}).status_code == 422


def test_reject_unknown_field(client):
    r = client.post("/api/datasets", json={"name": "Room A", "id": "x"})
    assert r.status_code == 422


def test_duplicate_name(client):
    client.post("/api/datasets", json={"name": "Room A"})
    r = client.post("/api/datasets", json={"name": "Room A"})
    assert r.status_code == 409
    assert r.json()["detail"] == "Dataset name already exists"


def test_list_newest_first(client):
    assert client.get("/api/datasets").json() == []
    client.post("/api/datasets", json={"name": "First"})
    client.post("/api/datasets", json={"name": "Second"})
    names = [d["name"] for d in client.get("/api/datasets").json()]
    assert names == ["Second", "First"]


def test_get_unknown_and_bad_uuid(client):
    assert client.get("/api/datasets/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/api/datasets/not-a-uuid").status_code == 422


def test_delete(client):
    ds = client.post("/api/datasets", json={"name": "Room A"}).json()
    assert client.delete(f"/api/datasets/{ds['id']}").status_code == 204
    assert client.get(f"/api/datasets/{ds['id']}").status_code == 404
