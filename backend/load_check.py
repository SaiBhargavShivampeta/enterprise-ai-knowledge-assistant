"""Exercise the authenticated chat path in-process with a synthetic lexical library."""

import json
import os
import secrets
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import provision

os.environ["ANSWER_MODE"] = "extract"
with (
    tempfile.TemporaryDirectory() as folder,
    TestClient(create_app(Path(folder) / "bench.db", False)) as client,
):
    db = client.app.state.db
    password = secrets.token_urlsafe()
    provision(db, "lab", "tester", "contributor", password)
    client.headers["Authorization"] = (
        "Bearer "
        + client.post(
            "/api/login", json=dict(login="tester", password=password)
        ).json()["token"]
    )
    with db.transaction() as q:
        for d in range(100):
            key = str(d)
            q(
                """INSERT INTO docs(id,tenant,owner,name,canonical,content,state,model)
              VALUES(?,'lab','tester',?,?,?,'ready','lexical')""",
                (key, key, key, b"synthetic"),
            )
            for i in range(100):
                q(
                    "INSERT INTO chunks VALUES(?,?,?,?,NULL)",
                    (
                        key,
                        i,
                        i,
                        f"Record R-{d}-{i} requires review after {i + 1} days.",
                    ),
                )

    def request(i):
        start = time.perf_counter()
        response = client.post(
            "/api/chat", json={"question": f"Record R-{i}-{i} review"}
        )
        return response.status_code, (time.perf_counter() - start) * 1000

    request(0)
    report = {}
    for clients in (1, 4):
        with ThreadPoolExecutor(clients) as pool:
            results = list(pool.map(request, range(100)))
        times = sorted(t for status, t in results if status == 200)
        report[clients] = dict(
            ok=len(times),
            busy=sum(status == 429 for status, _ in results),
            errors=sum(status not in (200, 429) for status, _ in results),
            p50_ms=statistics.median(times),
            p95_ms=times[int(0.95 * len(times)) - 1],
        )
    print(json.dumps(report, indent=2))
