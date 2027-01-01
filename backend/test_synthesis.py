import httpx
import pytest

from app.rag import synthesis
from test_platform import api as api_fixture
from test_platform import pdf, question, upload

api = api_fixture


def test_verified_fusion_without_identifiers(api, monkeypatch):
    upload(
        api,
        data=pdf(
            "Author: Blake Doe. Contact: b@example.org. Iris provides storage. Iris supports backups."
        ),
    )
    body = {"question": "What is this document about?", "answer_mode": "synthesis"}

    def reply(grammar, overview):
        assert overview
        assert "Blake" not in str(grammar) and "@" not in str(grammar)
        return {"S1": "Iris offers storage and supports backups."}

    monkeypatch.setattr(synthesis, "generate", reply)
    result = api.post("/api/chat", json=body)
    assert "Blake" not in result.text and "@" not in result.text
    assert (
        result.json()["answer"]
        == "Overview\nIris offers storage and supports backups. [S1]"
    )
    assert result.json()["answer_mode"] == "synthesis"
    assert (
        result.json()["sources"][0]["preview"]
        == "Iris provides storage. Iris supports backups."
    )
    body["answer_mode"] = "extract"
    response = api.post("/api/chat", json=body)
    assert response.json()["answer_mode"] == "extract"
    assert "Blake" not in response.text and "@" not in response.text


@pytest.mark.parametrize(
    "draft",
    [
        {"S1": "The Helios archive is kept for 74 days."},
        {"S1": "The Helios archive is not kept for 47 days."},
        {"S2": "The Helios archive is kept for 47 days."},
        {"S1": "The Helios archive is kept for 47 days. Contact: Eve"},
        None,
        ["S1"],
        {},
        {"S1": ["malformed"]},
    ],
)
def test_verification_before_stream(api, monkeypatch, draft):
    upload(api)
    monkeypatch.setattr(synthesis, "generate", lambda *_: draft)
    result = api.post(
        "/api/chat/stream", json=dict(**question, answer_mode="synthesis")
    )
    assert (
        '"fallback_reason": "verification"' in result.text and "47 days" in result.text
    )
    assert all(
        word not in result.text for word in ["74 days", "not kept", "Eve", "malformed"]
    )


def test_offline_busy_and_no_access(api, monkeypatch):
    upload(api)

    def fail(*_):
        raise httpx.ReadTimeout("failure")

    monkeypatch.setattr(synthesis, "generate", fail)
    body = dict(**question, answer_mode="synthesis")
    reply = api.post("/api/chat", json=body).json()
    assert reply["fallback_reason"] == "offline" and "47 days" in reply["answer"]
    assert reply["answer_mode"] == "extract" and reply["model"] is None
    with synthesis._slot:
        assert api.post("/api/chat", json=body).json()["fallback_reason"] == "busy"
    monkeypatch.setattr(synthesis, "generate", lambda *_: pytest.fail("Model called"))
    assert (
        api.post("/api/chat", json=body, headers=api.accounts["outside"]).json()[
            "answer_mode"
        ]
        == "abstain"
    )
    assert (
        api.post(
            "/api/chat",
            json={"question": "What is the Moon made of?", "answer_mode": "synthesis"},
        ).json()["answer_mode"]
        == "abstain"
    )


def test_wrong_attribution(api, monkeypatch):
    upload(api)
    upload(api, "Other.pdf", pdf("The Echo archive retention period is 26 days."))

    def reverse(grammar, _):
        keys = list(grammar)
        return dict(
            zip(keys, [next(iter(grammar[k])) for k in reversed(keys)], strict=True)
        )

    monkeypatch.setattr(synthesis, "generate", reverse)
    reply = api.post(
        "/api/chat",
        json={"question": "Compare Echo and Helios", "answer_mode": "synthesis"},
    ).json()
    assert reply["fallback_reason"] == "verification"
    assert len(reply["sources"]) == 2


def test_open_draft_keeps_conditions(api, monkeypatch):
    upload(
        api,
        data=pdf("Nova utilizes sensors in order to detect leaks only during trials."),
    )
    body = {"question": "Tell me about Nova", "answer_mode": "synthesis"}

    def ask(draft):
        monkeypatch.setattr(synthesis, "generate", lambda *_: {"S1": draft})
        return api.post("/api/chat", json=body).json()

    valid = ask("Nova uses sensors to detect leaks only during trials.")
    assert valid["answer_mode"] == "synthesis" and "uses sensors" in valid["answer"]
    for invalid in (
        "Nova uses sensors to detect leaks.",
        "Nova uses sensors to detect leaks only after trials.",
    ):
        result = ask(invalid)
        assert (
            result["fallback_reason"] == "verification"
            and invalid not in result["answer"]
        )


def test_duration_cannot_be_removed():
    sentence = "Falcon performs checks on a daily basis."
    assert synthesis.canonical(sentence) == synthesis.canonical(
        "Falcon performs checks daily."
    )
    assert synthesis.canonical(sentence) != synthesis.canonical(
        "Falcon performs checks."
    )


def test_malformed_plan_offline_fallback(api, monkeypatch):
    upload(api)

    def malformed(self, url, json):
        assert url in (
            "http://127.0.0.1:11434/api/chat",
            "http://host.docker.internal:11434/api/chat",
        )
        assert "Helios.PDF" not in str(json)
        return httpx.Response(
            200,
            json={"done": True, "message": {"content": '{"S1":"9999"}'}},
            request=httpx.Request("POST", url),
        )

    # Patch only the local model request so the application client remains real.
    original = httpx.Client.post

    def post(self, url, **kwargs):
        if ":11434/" in url:
            return malformed(self, url, **kwargs)
        return original(self, url, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", post)
    reply = api.post("/api/chat", json={**question, "answer_mode": "synthesis"}).json()
    assert reply["fallback_reason"] == "verification" and "47 days" in reply["answer"]
