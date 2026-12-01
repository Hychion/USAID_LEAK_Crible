import json

import pytest
from fastapi.testclient import TestClient

from usaidviz import db, ingest


@pytest.fixture()
def client(tmp_path, monkeypatch):
    dbp = tmp_path / "t.sqlite"
    con = db.connect(dbp)
    db.init(con)
    res = {
        "filename": "a.pdf", "title": "Fwd: test", "doctype": "email", "date": "2023-01-10",
        "pages": ["election in Ukraine, Hill sensitivities, Meta trusted flagger"], "ocr_pages": [],
        "counts": {"politique": 1, "discretion": 1}, "score": 5.0,
        "hits": [{"category": "politique", "term": "election", "page": 1, "snippet": "election in Ukraine"}],
        "orgs": {"Meta/Facebook": 1}, "countries": {"Ukraine": 1}, "themes": {"revolution": 2},
        "messages": [{"from": ("a@usaid.gov", "A"), "to": [("b@usaid.gov", "B")], "cc": []}],
    }
    ingest.store(con, res)
    con.commit(); con.close()
    monkeypatch.setenv("DB_PATH", str(dbp))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    import importlib
    from usaidviz import app as appmod
    importlib.reload(appmod)
    return TestClient(appmod.app)


def test_stats_and_docs(client):
    assert client.get("/api/stats").json()["docs"] == 1
    r = client.get("/api/docs", params={"country": "Ukraine", "category": "politique"}).json()
    assert len(r) == 1 and r[0]["score"] == 5.0


def test_search_is_injection_safe(client):
    assert client.get("/api/search", params={"q": "election"}).json()[0]["page"] == 1
    assert client.get("/api/search", params={"q": '" OR 1=1 --'}).status_code == 200
    assert client.get("/api/docs", params={"category": "x') --"}).status_code == 400


def test_theme_filter_and_stats(client):
    assert "sante_covid" in client.get("/api/stats").json()["themes"]
    assert len(client.get("/api/docs", params={"theme": "revolution"}).json()) == 1
    assert client.get("/api/docs", params={"theme": "sante_covid"}).json() == []
    assert client.get("/api/docs", params={"theme": "bad"}).status_code == 400
    assert client.get("/api/doc/1").json()["themes"][0]["theme"] == "revolution"


def test_graph_layers(client):
    g = client.get("/api/graph", params={"layer": "people"}).json()
    assert len(g["nodes"]) == 2 and g["links"][0]["weight"] == 1
    assert len(client.get("/api/graph", params={"layer": "countries"}).json()["links"]) == 1
    assert client.get("/api/graph", params={"layer": "zzz"}).status_code == 400


def test_file_path_traversal_blocked(client):
    assert client.get("/api/file/1").status_code == 404   # fichier absent
    assert client.get("/api/file/99").status_code == 404


def test_video_doc_served_with_range(tmp_path, monkeypatch):
    dbp = tmp_path / "v.sqlite"
    con = db.connect(dbp); db.init(con)
    (tmp_path / "webinar-session-1-deadbeef0123.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 2000)
    ingest.store(con, ingest.video_doc(tmp_path / "webinar-session-1-deadbeef0123.mp4"))
    con.commit(); con.close()
    monkeypatch.setenv("DB_PATH", str(dbp)); monkeypatch.setenv("DATA_DIR", str(tmp_path))
    import importlib
    from usaidviz import app as appmod
    importlib.reload(appmod)
    c = TestClient(appmod.app)
    vid = next(d for d in c.get("/api/docs").json() if d["doctype"] == "webinaire")
    assert vid["score"] == 0.0 and vid["title"] == "webinar session 1"
    full = c.get(f"/api/file/{vid['id']}")
    assert full.status_code == 200 and full.headers["content-type"].startswith("video/")
    part = c.get(f"/api/file/{vid['id']}", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206
