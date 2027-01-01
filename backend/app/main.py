
import time
import uuid
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.utils.logger import logger


# =====================================================
# FASTAPI APPLICATION
# =====================================================

app = FastAPI(
    title="Enterprise AI Knowledge Assistant",
    version="1.0.0",
    description=(
        "Enterprise RAG application with FAISS, "
        "Ollama, document processing, and "
        "live AI response streaming."
    ),
)

# The API has no authentication yet. Fail closed on explicitly requested remote exposure.
if os.getenv("ALLOW_UNAUTHENTICATED_REMOTE", "").lower() == "true":
    raise RuntimeError("Unauthenticated remote access is disabled")


# =====================================================
# CORS CONFIGURATION
# =====================================================

# Allow our local React development servers.
# Keep this restricted to trusted origins.

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://localhost:5175",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
    "http://127.0.0.1:5175",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


# =====================================================
# REQUEST TRACING AND LOGGING
# =====================================================

@app.middleware("http")
async def request_tracing_middleware(
    request: Request,
    call_next,
):
    request_id = str(uuid.uuid4())
    start_time = time.perf_counter()

    try:
        response = await call_next(request)

        duration = round(
            time.perf_counter() - start_time,
            3,
        )

        response.headers["X-Request-ID"] = request_id

        logger.info(
            (
                "event=http_request "
                "request_id=%s "
                "method=%s "
                "path=%s "
                "status=%s "
                "duration_seconds=%s"
            ),
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )

        return response

    except Exception:
        duration = round(
            time.perf_counter() - start_time,
            3,
        )

        logger.exception(
            (
                "event=http_error "
                "request_id=%s "
                "method=%s "
                "path=%s "
                "duration_seconds=%s"
            ),
            request_id,
            request.method,
            request.url.path,
            duration,
        )

        raise


# =====================================================
# API ROUTES
# =====================================================

app.include_router(
    router,
    prefix="/api",
)


# =====================================================
# ROOT ENDPOINT
# =====================================================

@app.get("/")
def root():
    return {
        "message": "Enterprise AI Knowledge Assistant API",
        "version": "1.0.0",
        "streaming_enabled": True,
    }
