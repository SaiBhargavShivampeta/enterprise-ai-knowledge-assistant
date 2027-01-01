import json
import logging
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router
from app.rag.ingestion import MAX_BYTES, worker
from app.store import Database

log = logging.getLogger("uvicorn.error")


def create_app(target=None, run_worker=True):
    @asynccontextmanager
    async def lifespan(app):
        app.state.db = Database(target)
        stop = Event()
        thread = Thread(target=worker, args=(app.state.db, stop), daemon=True)
        if run_worker:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if run_worker:
                thread.join(timeout=2)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )
    logins = deque()

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request fields"}, 422)

    @app.middleware("http")
    async def trace(request: Request, call_next):
        key = uuid.uuid4().hex
        request.state.trace_id = key
        start = time.monotonic()
        path = request.url.path
        try:
            limit = MAX_BYTES + 65536 if path == "/api/upload" else 160000
            length = request.headers.get("content-length", "0")
            while logins and logins[0] < start - 60:
                logins.popleft()
            if request.method in ("PUT", "POST") and (
                "content-length" not in request.headers
                or "transfer-encoding" in request.headers
            ):
                response = JSONResponse({"detail": "Content length required"}, 411)
            elif not length.isdecimal() or int(length) > limit:
                response = JSONResponse({"detail": "Request too large"}, 413)
            elif path.rstrip("/") == "/api/login" and len(logins) >= 15:
                response = JSONResponse({"detail": "Try again later"}, 429)
            else:
                if path.rstrip("/") == "/api/login":
                    logins.append(start)
                response = await call_next(request)
        except Exception:
            response = JSONResponse({"detail": "Service unavailable"}, 503)
        response.headers.update(
            {
                "X-Request-ID": key,
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
            }
        )
        log.info(
            json.dumps(
                dict(
                    request_id=key,
                    operation=getattr(request.scope.get("route"), "name", "static"),
                    status=response.status_code,
                    headers_ms=round(1000 * (time.monotonic() - start), 2),
                )
            )
        )
        return response

    app.include_router(router, prefix="/api")
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app


app = create_app()
