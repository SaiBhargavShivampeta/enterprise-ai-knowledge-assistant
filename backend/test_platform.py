import os
import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.rag import generator, ingestion
from app.store import provision


def pdf(text="The Helios archive retention period is 47 days."):
    stream = f"BT /F1 14 Tf 50 720 Td ({text}) Tj ET".encode()
    items = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    data = b"%PDF-1.4\n"
    offsets = []
    for i, item in enumerate(items, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % i + item + b"\nendobj\n"
    start = len(data)
    return (
        data
        + b"xref\n0 6\n0000000000 65535 f \n"
        + b"".join(b"%010d 00000 n \n" % n for n in offsets)
        + b"trailer\n<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % start
    )


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("SEARCH_MODE", "lexical")
    monkeypatch.setenv("ANSWER_MODE", "extract")
    target = os.getenv("TEMP_TEST_POSTGRES") or tmp_path / "test.db"
    with TestClient(create_app(target, False)) as c:
        c.db = c.app.state.db
        c.accounts = {}
        prefix = secrets.token_hex(5)
        for name, role in [
            ("owner", "steward"),
            ("reader", "reader"),
            ("other", "contributor"),
            ("outside", "steward"),
            ("ops", "operator"),
        ]:
            password = secrets.token_urlsafe()
            provision(
                c.db, prefix + str(name == "outside"), prefix + name, role, password
            )
            res = c.post(
                "/api/login", json=dict(login=prefix + name, password=password)
            ).json()
            c.accounts[name] = {"Authorization": "Bearer " + res["token"]}
        c.prefix = prefix
        c.headers.update(c.accounts["owner"])
        yield c


def upload(c, name="Helios.PDF", data=None, background=False):
    return c.post(
        "/api/upload",
        params=dict(background=background),
        files={"file": (name, pdf() if data is None else data, "application/pdf")},
    )


question = {"question": "What is the Helios retention period?"}


def test_first_and_last(api, caplog):
    c = api
    assert (
        c.post("/api/chat", json=question).json()["answer"]
        == generator.NOT_FOUND_MESSAGE
    )
    response = upload(c)
    assert response.status_code == 200, response.text
    assert response.headers["x-request-id"]
    assert c.post("/api/chat", json=question).json()["sources"][0]["page"] == 0
    stream = c.post("/api/chat/stream", json=question).text
    assert stream.count("event: done") == 1 and "47 days" in stream
    assert c.delete("/api/documents/Helios.PDF").status_code == 200
    assert c.delete("/api/documents/Helios.PDF").status_code == 404
    with TestClient(create_app(c.db.target, False)) as fresh:
        fresh.headers.update(c.accounts["owner"])
        assert fresh.get("/api/metrics").json()["index_available"] is False
        assert fresh.post("/api/chat", json=question).json()["sources"] == []
        assert "47 days" not in fresh.post("/api/chat/stream", json=question).text
    assert not any(
        "Helios" in r.message for r in caplog.records if r.name == "uvicorn.error"
    )


def test_isolation(api):
    c = api
    key = upload(c).json()["id"]
    url = f"/api/library/{key}"

    def grant(who, state=True):
        return c.put(url + "/access", json={"login": c.prefix + who, "allow": state})

    for name in ["reader", "other", "outside", "ops"]:
        h = c.accounts[name]
        assert not c.get("/api/documents", headers=h).json()["documents"]
        assert c.get(url + "/pages/0", headers=h).status_code == 404
        assert c.delete("/api/documents/Helios.PDF", headers=h).status_code in [
            403,
            404,
        ]
        assert (
            "47 days"
            not in c.post(
                "/api/chat/stream", json=dict(**question, document_ids=[key]), headers=h
            ).text
        )
    assert grant("outside").status_code == 404
    assert grant("reader").status_code == 200
    h = c.accounts["reader"]
    assert c.get("/api/admin/events", headers=h).status_code == 403
    assert (
        c.post("/api/chat", headers=h, json=question).json()["sources"][0][
            "document_id"
        ]
        == key
    )
    assert grant("reader", False).status_code == 200
    assert not c.post("/api/chat", headers=h, json=question).json()["sources"]
    c.post("/api/logout", headers=h)
    assert c.get("/api/documents", headers=h).status_code == 401


def test_ingestion_failures(api, monkeypatch):
    c = api
    for name, data in [
        ("../a.pdf", pdf()),
        ("bad.pdf", b"bad"),
        ("empty.pdf", b"%PDF-"),
        ("scan.pdf", pdf("")),
    ]:
        assert upload(c, name, data).status_code in [400, 422]
    assert upload(c).status_code == 200
    assert upload(c, "helios.pdf").status_code == 409
    monkeypatch.setenv("SEARCH_MODE", "hybrid")
    key = upload(c, "another.pdf", background=True).json()["id"]
    with pytest.raises(Exception):
        ingestion.process(c.db, key, lambda texts: [[1.0]])
    assert c.get("/api/metrics").json()["documents_indexed"] == 1
    assert c.post("/api/library/" + key + "/retry").status_code == 200
    assert ingestion.process(c.db, key, lambda texts: [[0.0] * 384])["chunks"] == 1
    assert ingestion.process(c.db, key) is None


def test_concurrent_upload(api):
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda _: upload(api).status_code, range(2)))
    assert sorted(codes) == [200, 409]
    assert api.post("/api/chat", json=question).json()["sources"]


def test_bad_output(api, monkeypatch):
    upload(api)
    for value in [
        [],
        [{"id": "S9", "quote": "unsupported"}],
        [{"id": "S1", "quote": "invented answer"}],
    ]:
        monkeypatch.setattr(generator, "select", lambda *_: value)
        assert (
            api.post("/api/chat", json=question).json()["answer"]
            == generator.NOT_FOUND_MESSAGE
        )

    def fail(*_):
        raise TimeoutError()

    monkeypatch.setattr(generator, "select", fail)
    res = api.post("/api/chat/stream", json=question)
    assert res.text.count("event: error") == 1 and "event: done" not in res.text
    assert (
        api.post(
            "/api/chat",
            json=dict(**question, history=[dict(role="system", content="rule")]),
        ).status_code
        == 422
    )
