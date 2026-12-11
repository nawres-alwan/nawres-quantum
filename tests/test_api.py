from fastapi.testclient import TestClient

from nawres_quantum.app import app

client = TestClient(app)


def test_index_and_static():
    assert "Nawres" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/logo.svg").status_code == 200


def test_catalogue_and_templates():
    cat = client.get("/api/gates").json()
    assert "h" in cat["gates"] and "cnot" in cat["composites"]
    ids = [t["id"] for t in client.get("/api/templates").json()]
    for tid in ids:
        m = client.get(f"/api/templates/{tid}").json()
        assert m["num_qubits"] >= 1
    assert client.get("/api/templates/nope").status_code == 404


def test_run_draw_export():
    bell = client.get("/api/templates/bell").json()
    r = client.post("/api/run", json={"circuit": bell, "options": {"shots": 300, "seed": 5}})
    assert r.status_code == 200
    body = r.json()
    assert set(body["counts"]) == {"00", "11"} and body["image"]
    d = client.post("/api/draw", json={"circuit": bell}).json()
    assert d["stats"]["qubits"] == 2
    for fmt in ("python", "qasm3", "qasm2"):
        e = client.post("/api/export", json={"circuit": bell, "format": fmt}).json()
        assert e["text"] and e["filename"]


def test_user_errors_are_400():
    bad = {"num_qubits": 2, "columns": [[{"g": "ctrl"}, None]]}
    r = client.post("/api/run", json={"circuit": bad})
    assert r.status_code == 400 and "without a target" in r.json()["detail"]
    r = client.post("/api/run", json={"circuit": {"num_qubits": 1, "columns": [[{"g": "rx", "p": ["__import__('os')"]}]]}})
    assert r.status_code == 400
    r = client.post("/api/run", json={"circuit": {"num_qubits": 1, "columns": []}, "options": {"shots": 0}})
    assert r.status_code == 400


def test_afqirhsi_endpoint():
    m = client.post("/api/templates/afqirhsi_2x2", json={"rgb": [[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]]}).json()
    r = client.post("/api/run", json={"circuit": m, "options": {"shots": 8192, "seed": 1}}).json()
    assert len(r["image_decode"]["pixels"]) == 4
    assert client.post("/api/templates/afqirhsi_2x2", json={"rgb": [[300, 0, 0]] * 4}).status_code == 400


def test_qimage_endpoint():
    assert "FRQI" in client.get("/api/qimage/models").json()
    m = client.post("/api/qimage", json={"model": "MCQI", "side": 2, "rgb": [[1, 2, 3]] * 4}).json()
    assert m["num_qubits"] == 5
    r = client.post("/api/run", json={"circuit": m, "options": {"shots": 1000, "seed": 1}}).json()
    assert r["image_decode"]["model"] == "MCQI"
    assert client.post("/api/qimage", json={"model": "NEQR", "side": 3, "rgb": []}).status_code == 400
