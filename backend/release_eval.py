"""One-pass, synthetic release evaluation. No private database or live credentials."""

import hashlib
import json
import math
import os
import re
import secrets
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
from app.rag import retriever
from app.store import provision
from test_platform import pdf, upload


def measure(client, spec, ids, headers):
    docs = spec["documents"]
    lookup = {v: k for k, v in ids.items()}
    search = retriever.search
    cases = []
    retrieved = []

    def observe(*args):
        hits = search(*args)
        retrieved[:] = [lookup[s["document_id"]] for s in hits[:5]]
        return hits

    for case in spec["cases"]:
        gold = case["gold"]
        request = {
            "question": case["query"],
            "answer_mode": "synthesis",
            "document_ids": [ids[k] for k in case.get("scope", [])],
        }
        retrieved.clear()
        with patch.object(retriever, "search", observe):
            start = time.perf_counter()
            res = client.post(
                "/api/chat", json=request, headers=headers[case.get("user", "owner")]
            )
            ms = round(1000 * (time.perf_counter() - start), 1)
        res.raise_for_status()
        reply = res.json()
        answer = reply["answer"]
        sources = {s["source_id"]: s for s in reply["sources"]}
        marks = re.findall(r"\[(S\d+)\]", answer)
        support = set()
        valid = 0
        last = 0
        for mark in re.finditer(r"\[(S\d+)\]", answer):
            segment = answer[last : mark.start()].casefold()
            last = mark.end()
            s = sources.get(mark[1])
            if not s:
                continue
            key = lookup[s["document_id"]]
            if key not in gold or s["page"] != 0 or s["preview"] not in docs[key]:
                continue
            matched = {
                (key, t)
                for t in gold[key]
                if t.casefold() in segment and t.casefold() in s["preview"].casefold()
            }
            support.update(matched)
            valid += int(bool(matched))
        clean = not any(
            w.casefold() in res.text.casefold()
            for w in spec["forbidden"] + case.get("exclude", [])
        )
        user = case.get("user", "owner")
        if user != "owner":
            clean &= set(retrieved).issubset({"sensor"} if user == "reader" else set())
        facts = [t for terms in gold.values() for t in terms]
        if gold:
            correct = all(t.casefold() in answer.casefold() for t in facts)
        else:
            correct = (
                reply["answer_mode"] == "abstain"
                and not marks
                and not sources
                and "couldn't find" in answer
            )
        cases.append(
            {
                "id": case["id"],
                "expected_docs": len(gold),
                "retrieved": list(retrieved),
                "hits": len(set(gold) & set(retrieved)),
                "facts": len(facts),
                "supported": len(support),
                "citations": len(marks) + len(sources.keys() - set(marks)),
                "valid": valid,
                "correct": correct and clean,
                "clean": clean,
                "mode": reply["answer_mode"],
                "fallback": reply["fallback_reason"],
                "ms": ms,
                "answer": answer,
            }
        )
    return cases


def report(rows):
    answerable = [r for r in rows if r["expected_docs"]]
    negatives = [r for r in rows if not r["expected_docs"]]
    attempts = [r for r in rows if r["mode"] != "abstain"]

    def count(k):
        return sum(r[k] for r in rows)

    def timings(group):
        values = sorted(r["ms"] for r in group)
        if not values:
            return None
        return {
            "n": len(values),
            "median_ms": round(statistics.median(values), 1),
            "p95_ms": values[math.ceil(0.95 * len(values)) - 1],
        }

    return {
        "recall5_micro": [count("hits"), count("expected_docs")],
        "answer_correct": [sum(r["correct"] for r in answerable), len(answerable)],
        "safe_abstention": [sum(r["correct"] for r in negatives), len(negatives)],
        "evidence_facts": [count("supported"), count("facts")],
        "citation_precision": [count("valid"), count("citations")],
        "fallback_per_non_abstaining": [
            sum(r["mode"] == "extract" for r in attempts),
            len(attempts),
        ],
        "latency": {
            "all": timings(rows),
            **{
                mode: timings([r for r in rows if r["mode"] == mode])
                for mode in ("synthesis", "extract", "abstain")
            },
        },
    }


def main():
    raw = (
        Path(__file__)
        .with_name("release_holdout_v1.json")
        .read_bytes()
        .replace(b"\r\n", b"\n")
    )
    spec = json.loads(raw.decode("utf-8-sig"))
    os.environ["SEARCH_MODE"] = "lexical"
    with (
        tempfile.TemporaryDirectory() as d,
        TestClient(create_app(Path(d) / "eval.db", False)) as c,
    ):
        headers = {}
        for name, tenant, role in [
            ("owner", "Pilot", "steward"),
            ("reader", "Pilot", "reader"),
            ("outside", "Other", "steward"),
        ]:
            pw = secrets.token_urlsafe()
            provision(c.app.state.db, tenant, name, role, pw)
            token = c.post("/api/login", json={"login": name, "password": pw}).json()[
                "token"
            ]
            headers[name] = {"Authorization": "Bearer " + token}
        c.headers.update(headers["owner"])
        ids = {}
        for key, text in spec["documents"].items():
            res = upload(c, key + ".pdf", pdf(text))
            res.raise_for_status()
            ids[key] = res.json()["id"]
        c.put(
            "/api/library/" + ids["sensor"] + "/access",
            json={"login": "reader", "allow": True},
        ).raise_for_status()
        rows = measure(c, spec, ids, headers)
        print(
            json.dumps(
                {
                    "sha256_lf": hashlib.sha256(raw).hexdigest(),
                    "summary": report(rows),
                    "cases": rows,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
