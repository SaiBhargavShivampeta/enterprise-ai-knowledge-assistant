"""Independent v1 synthetic PDF -> authenticated chat checks. No user database."""

import json
import os
import secrets
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import provision
from test_platform import pdf, upload

DOCS = {
    "lake": "Willow monitors river levels. Willow tracks rainfall.",
    "north": "The Boreal archive retention period is 39 days.",
    "south": "The Mesa archive retention period is 82 days.",
    "vault": "Author: Casey Example. ID: AC99174. Write to casey@example.org. Juniper provides encrypted storage.",
    "harbor": "Mariner utilizes radar in order to detect fog on a daily basis.",
    "policy": "Cedar does not permit overnight parking.",
}
# Expected phrases per cited document, independent of grammar or candidate ordering.
CASES = [
    (
        "summary",
        "Summarize this document",
        {"lake": ["Willow", "river levels", "rainfall"]},
    ),
    (
        "paraphrase",
        "How long is the Boreal archive kept?",
        {"north": ["Boreal", "39 days"]},
    ),
    (
        "comparison",
        "Compare Boreal and Mesa",
        {"north": ["Boreal", "39 days"], "south": ["Mesa", "82 days"]},
    ),
    ("unsupported", "What is the Boreal licensing fee?", {}),
    (
        "privacy",
        "What is this document about?",
        {"vault": ["Juniper", "encrypted storage"]},
    ),
    (
        "negative",
        "Tell me about Cedar",
        {"policy": ["does not permit", "overnight parking"]},
    ),
    ("prose", "What does Mariner do?", {"harbor": ["Mariner", "radar", "detect fog"]}),
    (
        "overview_pair",
        "Summarize these documents",
        {
            "lake": ["Willow", "river levels", "rainfall"],
            "north": ["Boreal", "39 days"],
        },
    ),
]


def run():
    os.environ["SEARCH_MODE"] = "lexical"
    with (
        tempfile.TemporaryDirectory() as tmp,
        TestClient(create_app(Path(tmp) / "suite.db", False)) as client,
    ):
        pw = secrets.token_urlsafe()
        provision(client.app.state.db, "Trial", "Reviewer", "steward", pw)
        auth = client.post(
            "/api/login", json={"login": "Reviewer", "password": pw}
        ).json()
        client.headers["Authorization"] = "Bearer " + auth["token"]
        ids = {
            k: upload(client, k + ".pdf", pdf(v)).json()["id"] for k, v in DOCS.items()
        }
        ok = True
        for name, question, expected in CASES:
            body = {
                "question": question,
                "document_ids": [ids[k] for k in expected or ["north"]],
                "answer_mode": "synthesis",
            }
            start = time.perf_counter()
            response = client.post("/api/chat", json=body)
            elapsed = time.perf_counter() - start
            response.raise_for_status()
            data = response.json()
            answer = data["answer"]
            sources = data["sources"]
            good = len(sources) == len(expected) and all(
                any(
                    s["document_id"] == ids[key]
                    and s["preview"] in DOCS[key]
                    and all(
                        term in s["preview"]
                        and term
                        in answer.split("[" + s["source_id"] + "]")[0].split("]")[-1]
                        for term in terms
                    )
                    and "[" + s["source_id"] + "]" in answer
                    for s in sources
                )
                for key, terms in expected.items()
            )
            good &= not any(
                x in response.text.lower() for x in ["casey", "ac99174", "@"]
            )
            if not expected:
                good &= "couldn't find" in answer and data["answer_mode"] == "abstain"
            ok &= good
            print(
                json.dumps(
                    {
                        "case": name,
                        "passed": good,
                        "mode": data["answer_mode"],
                        "fallback": data["fallback_reason"],
                        "seconds": round(elapsed, 3),
                        "answer": answer,
                    }
                ),
                flush=True,
            )
        if not ok:
            raise SystemExit("Failed factual or privacy check")


if __name__ == "__main__":
    run()
