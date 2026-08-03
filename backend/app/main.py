import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.utils.logger import logger


app = FastAPI(
    title="Enterprise AI Knowledge Assistant",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_tracing_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start_time = time.perf_counter()

    try:
        response = await call_next(request)

        duration = round(time.perf_counter() - start_time, 3)

        response.headers["X-Request-ID"] = request_id

        logger.info(
            (
                "event=http_request request_id=%s "
                "method=%s path=%s status=%s duration_seconds=%s"
            ),
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )

        return response

    except Exception:
        duration = round(time.perf_counter() - start_time, 3)

        logger.exception(
            (
                "event=http_error request_id=%s "
                "method=%s path=%s duration_seconds=%s"
            ),
            request_id,
            request.method,
            request.url.path,
            duration,
        )

        raise


app.include_router(router, prefix="/api")


@app.get("/")
def root():
    return {"message": "Enterprise AI Knowledge Assistant API"}