import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from threading import Lock

from fastapi import HTTPException

from app.store import audit

MAX_BYTES = 25 * 1024**2
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
model_lock = Lock()
encoder = None


def encode(texts):
    global encoder
    with model_lock:
        if encoder is None:
            from sentence_transformers import SentenceTransformer

            encoder = SentenceTransformer(MODEL, local_files_only=True, device="cpu")
        return encoder.encode(
            texts, normalize_embeddings=True, show_progress_bar=False
        ).tolist()


def enqueue(db, user, name, content, model, background=True):
    if user["role"] not in ("contributor", "steward"):
        raise HTTPException(403, "Upload permission required")
    if (
        not name
        or len(name) > 150
        or not name.casefold().endswith(".pdf")
        or any(c in name for c in "/\\:")
        or not name.isprintable()
        or not name[:-4].strip()
    ):
        raise HTTPException(400, "Invalid PDF name")
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "PDF exceeds 25 MiB")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(422, "Invalid PDF")
    key = uuid.uuid4().hex
    with db.transaction() as q:
        result = q(
            """INSERT INTO docs(id,tenant,owner,name,canonical,content,state,model)
          VALUES(?,?,?,?,?,?,'queued',?) ON CONFLICT DO NOTHING""",
            (key, user["tenant"], user["login"], name, name.casefold(), content, model),
        )
        if not result.rowcount:
            raise HTTPException(409, "Name already exists. Use a new version name.")
        if not background:
            q(
                "UPDATE docs SET state='inline',until_at=? WHERE id=?",
                (int(time.time()) + 30, key),
            )
        audit(q, user, "queue", key)
    return key


def process(db, key, embed=encode):
    lease = uuid.uuid4().hex
    now = int(time.time())
    with db.transaction() as q:
        row = q(
            """UPDATE docs SET state='processing',lease=?,until_at=?,attempts=attempts+1
          WHERE id=? AND (state IN ('queued','inline') OR (state='processing' AND until_at<?))
          RETURNING content,model,tenant,owner,attempts""",
            (lease, now + 600, key, now),
        ).fetchone()
        if not row:
            return None
    failure = "failed"
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("parse.py"))],
            input=bytes(row["content"]),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=20,
            env={
                k: v
                for k, v in os.environ.items()
                if k.upper() in {"SYSTEMROOT", "PATH", "TEMP", "TMP"}
            },
        )
        pages, chunks = json.loads(result.stdout)
        failure = "failed"
        vectors = (
            embed([t for _, t in chunks])
            if row["model"] == MODEL
            else [None] * len(chunks)
        )
        with db.transaction() as q:
            changed = q(
                "UPDATE docs SET state='ready',pages=? WHERE id=? AND lease=?",
                (pages, key, lease),
            )
            if not changed.rowcount:
                return None
            for i, ((page, text), vec) in enumerate(zip(chunks, vectors, strict=True)):
                if vec is not None and len(vec) != 384:
                    raise ValueError()
                q(
                    "INSERT INTO chunks VALUES(?,?,?,?,?)",
                    (
                        key,
                        i,
                        page,
                        text,
                        json.dumps(vec, allow_nan=False) if vec is not None else None,
                    ),
                )
            audit(q, dict(tenant=row["tenant"], login=row["owner"]), "publish", key)
        return dict(pages=pages, chunks=len(chunks))
    except Exception as exc:
        if isinstance(exc, subprocess.CalledProcessError) and exc.returncode == 42:
            failure = "invalid"
        with db.transaction() as q:
            if failure == "invalid":
                q("UPDATE docs SET content=? WHERE id=? AND lease=?", (b"", key, lease))
            q("UPDATE docs SET state=? WHERE id=? AND lease=?", (failure, key, lease))
        raise HTTPException(
            422 if failure == "invalid" else 503,
            "PDF cannot be indexed. Check page limits and readable text."
            if failure == "invalid"
            else "Indexing unavailable",
        )


def worker(db, stop):
    while not stop.wait(1):
        try:
            with db.transaction() as q:
                job = q(
                    """SELECT id FROM docs WHERE state='queued' OR
                    (state IN ('processing','inline') AND until_at<?) ORDER BY attempts LIMIT 1""",
                    (int(time.time()),),
                ).fetchone()
            if job:
                process(db, job["id"])
        except Exception:
            stop.wait(3)
