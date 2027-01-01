import json
import logging
import os
import time
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field

from app import agent
from app.rag import generator, ingestion, retriever, synthesis
from app.schemas.chat import ChatRequest
from app.store import allowed, audit, fingerprint, identity, login_user, visible

router = APIRouter()
bearer = HTTPBearer(auto_error=False)
slots = BoundedSemaphore(4)


class Login(BaseModel):
    login: str = Field(max_length=96)
    password: str = Field(max_length=256)


def db_for(request: Request):
    return request.app.state.db


def principal(request: Request, auth=Depends(bearer)):
    if not auth:
        raise HTTPException(401, "Authentication required")
    request.state.token = auth.credentials
    return identity(db_for(request), auth.credentials)


DB = Depends(db_for)
USER = Depends(principal)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(db=DB):
    with db.transaction() as q:
        q("SELECT 1 FROM docs LIMIT 1")
    return {"database": "ok"}


@router.post("/login")
def login(body: Login, db=DB):
    return login_user(db, body.login, body.password)


@router.post("/logout")
def logout(request: Request, user=USER, db=DB):
    with db.transaction() as q:
        q("DELETE FROM sessions WHERE digest=?", (fingerprint(request.state.token),))
    return {"signed_out": True}


@router.get("/documents")
def documents(user=USER, db=DB):
    with db.transaction() as q:
        return {
            "documents": [
                dict(d, size_kb=round(d["size"] / 1024, 2)) for d in visible(q, user)
            ]
        }


@router.get("/metrics")
def metrics(user=USER, db=DB):
    with db.transaction() as q:
        docs = visible(q, user)
        count = sum(d["state"] == "ready" for d in docs)
        return dict(
            documents_indexed=count,
            index_available=bool(count),
            vector_database="pgvector" if db.pg else "SQLite",
            llm_model=os.getenv("ANSWER_MODE", "extract"),
            jobs=len(docs) - count,
        )


@router.post("/upload")
def upload(file: UploadFile = File(...), background: bool = False, user=USER, db=DB):
    if not slots.acquire(False):
        raise HTTPException(429, "Service busy")
    try:
        model = ingestion.MODEL if os.getenv("SEARCH_MODE") == "hybrid" else "lexical"
        key = ingestion.enqueue(
            db,
            user,
            file.filename,
            file.file.read(ingestion.MAX_BYTES + 1),
            model,
            background,
        )
        if background:
            return dict(id=key, state="queued")
        result = ingestion.process(db, key)
        if not result:
            raise HTTPException(409, "Check document status")
        return dict(filename=file.filename, id=key, indexing=result, state="ready")
    finally:
        slots.release()


def owned(q, user, key, legacy=False):
    if user["role"] not in ("contributor", "steward"):
        raise HTTPException(403, "Write permission required")
    field = "canonical" if legacy else "id"
    doc = q(
        f"SELECT id FROM docs WHERE {field}=? AND tenant=? AND owner=?",
        (key.casefold() if legacy else key, user["tenant"], user["login"]),
    ).fetchone()
    if not doc:
        raise HTTPException(404, "Document unavailable")
    return doc["id"]


@router.delete("/documents/{filename}")
def delete(filename: str, user=USER, db=DB):
    with db.transaction() as q:
        key = owned(q, user, filename, True)
        if not q("DELETE FROM docs WHERE id=?", (key,)).rowcount:
            raise HTTPException(404, "Document unavailable")
        audit(q, user, "delete", key)
    return dict(message="Document deleted", filename=filename)


@router.post("/library/{key}/retry")
def retry(key: str, user=USER, db=DB):
    with db.transaction() as q:
        owned(q, user, key)
        if not q(
            "UPDATE docs SET state='queued',attempts=0 WHERE id=? AND state='failed'",
            (key,),
        ).rowcount:
            raise HTTPException(409, "Cannot retry this document")
    return dict(state="queued")


class Grant(BaseModel):
    login: str
    allow: bool


@router.put("/library/{key}/access")
def access(key: str, grant: Grant, user=USER, db=DB):
    if user["role"] != "steward":
        raise HTTPException(403, "Steward required")
    with db.transaction() as q:
        owned(q, user, key)
        args = (user["tenant"], key, grant.login)
        if not q(
            "SELECT 1 FROM members WHERE tenant=? AND login=? AND role!='operator'",
            (user["tenant"], grant.login),
        ).fetchone():
            raise HTTPException(404, "Member unavailable")
        if grant.allow:
            q("INSERT INTO grants VALUES(?,?,?) ON CONFLICT DO NOTHING", args)
        else:
            q("DELETE FROM grants WHERE tenant=? AND doc=? AND login=?", args)
        audit(q, user, "grant" if grant.allow else "revoke", key)
    return dict(granted=grant.allow)


@router.get("/library/{key}/pages/{page}")
def page_text(key: str, page: int, user=USER, db=DB):
    where, args = allowed(user)
    with db.transaction() as q:
        rows = q(
            f"""SELECT passage FROM chunks JOIN docs d ON doc=d.id WHERE d.id=? AND page=?
        AND d.state='ready' AND {where} ORDER BY ordinal""",
            (key, page, *args),
        ).fetchall()
        if not rows:
            raise HTTPException(404, "Page unavailable")
        return {"passages": [r["passage"] for r in rows]}


@router.get("/admin/events")
def events(user=USER, db=DB):
    if user["role"] not in ("operator", "steward"):
        raise HTTPException(403, "Administrative access required")
    with db.transaction() as q:
        return [
            dict(r)
            for r in q(
                "SELECT actor,action,happened,resource FROM events WHERE tenant=? ORDER BY happened DESC LIMIT 50",
                (user["tenant"],),
            )
        ]


def check_access(db, token, sources):
    user = identity(db, token)
    with db.transaction() as q:
        ids = {d["id"] for d in visible(q, user) if d["state"] == "ready"}
        if any(s["document_id"] not in ids for s in sources):
            raise HTTPException(403, "Access changed")


def pipeline(db, user, token, body, trace_id):
    start = time.perf_counter()
    if not slots.acquire(False):
        raise HTTPException(429, "Service busy")
    outcome = "interrupted"
    stats = {}
    try:
        sources = retriever.search(db, user, body)
        retrieved = time.perf_counter()
        stats.update(
            search_ms=round(1000 * (retrieved - start), 2), candidates=len(sources)
        )
        yield (
            "retrieval",
            dict(
                retrieval_time_seconds=retrieved - start, chunks_retrieved=len(sources)
            ),
        )
        check_access(db, token, sources)
        choices = generator.select(body.question, sources)
        answer, cited = generator.validate(body.question, sources, choices)
        answer, cited, mode, reason = synthesis.compose(
            body.question, sources, answer, cited, body.answer_mode
        )
        stats.update(answer_mode=mode, fallback=reason)
        for offset in range(0, len(answer), 128):
            check_access(db, token, sources)
            yield "token", {"text": answer[offset : offset + 128]}
        check_access(db, token, sources)
        end = time.perf_counter()
        outcome = "answer" if cited else "abstain"
        stats.update(cited=len(cited), generation_ms=round(1000 * (end - retrieved), 2))
        yield (
            "done",
            dict(
                question=body.question,
                answer=answer,
                sources=cited,
                answer_mode=mode,
                fallback_reason=reason,
                model=synthesis.MODEL if mode == "synthesis" else None,
                retrieval_time_seconds=retrieved - start,
                generation_time_seconds=end - retrieved,
                total_time_seconds=end - start,
            ),
        )
    finally:
        slots.release()
        logging.getLogger("uvicorn.error").info(
            json.dumps(
                dict(request_id=trace_id, event="chat", outcome=outcome, **stats)
            )
        )


@router.post("/chat")
def chat(body: ChatRequest, request: Request, user=USER, db=DB):
    return list(pipeline(db, user, request.state.token, body, request.state.trace_id))[
        -1
    ][1]


@router.post("/chat/stream")
def stream(body: ChatRequest, request: Request, user=USER, db=DB):
    def frames():
        try:
            for kind, data in pipeline(
                db, user, request.state.token, body, request.state.trace_id
            ):
                yield f"event: {kind}\ndata: {json.dumps(data)}\n\n"
        except Exception:
            yield 'event: error\ndata: {"message":"Answer unavailable. Refresh and retry."}\n\n'

    return StreamingResponse(
        frames(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@router.post("/agent")
def workflow(body: agent.Task, request: Request, user=USER, db=DB):
    return agent.run(db, request.state.token, body, check_access)
