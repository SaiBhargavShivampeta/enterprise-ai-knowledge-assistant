
import json
import re
import threading
import time
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.core.config import (
    DOCUMENTS_DIR,
    EMBEDDING_MODEL_NAME,
    LLM_MODEL_NAME,
    VECTORSTORE_DIR,
)
from app.rag.generator import (
    NOT_FOUND_MESSAGE,
    generate_answer,
    stream_answer,
)
from app.rag.ingestion import ingest_documents
from app.rag.retriever import (
    refresh_vectorstore,
    retrieve_context,
)
from app.schemas.chat import ChatRequest
from app.utils.logger import logger


router = APIRouter()
_corpus_lock = threading.RLock()
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


# =====================================================
# HEALTH CHECK
# =====================================================

@router.get("/health")
def health_check():
    return {"status": "ok"}


# =====================================================
# LIST DOCUMENTS
# =====================================================

@router.get("/documents")
def list_documents():
    documents = []

    for file_path in DOCUMENTS_DIR.glob("*.pdf"):
        documents.append(
            {
                "filename": file_path.name,
                "size_kb": round(
                    file_path.stat().st_size / 1024, 2
                ),
            }
        )

    return {"documents": documents}


# =====================================================
# DELETE DOCUMENT
# =====================================================

@router.delete("/documents/{filename}")
def delete_document(filename: str):
    safe_filename = Path(filename).name

    if safe_filename != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename",
        )

    file_path = DOCUMENTS_DIR / safe_filename

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Document not found")

    with _corpus_lock:
        file_path.unlink()
        result = ingest_documents()
        refresh_vectorstore()

    logger.info(
        "event=document_deleted filename=%s "
        "pages=%s chunks=%s time_seconds=%s",
        filename,
        result.get("pages", 0),
        result.get("chunks", 0),
        result.get("time_seconds", 0),
    )

    return {
        "message": "Document deleted and index rebuilt",
        "filename": filename,
        "indexing": result,
    }


# =====================================================
# METRICS
# =====================================================

@router.get("/metrics")
def get_metrics():
    documents = list(DOCUMENTS_DIR.glob("*.pdf"))

    index_exists = (
        (VECTORSTORE_DIR / "index.faiss").exists()
        and (VECTORSTORE_DIR / "index.pkl").exists()
    )

    return {
        "documents_indexed": len(documents),
        "embedding_model": EMBEDDING_MODEL_NAME,
        "llm_model": LLM_MODEL_NAME,
        "vector_database": "FAISS",
        "index_available": index_exists,
    }


# =====================================================
# UPLOAD DOCUMENT
# =====================================================

@router.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required",
        )

    # Treat both POSIX and Windows separators as untrusted path syntax.
    supplied_name = file.filename.replace("\\", "/")
    safe_filename = Path(supplied_name).name

    if (
        safe_filename != supplied_name
        or not safe_filename.lower().endswith(".pdf")
    ):
        raise HTTPException(
            status_code=400,
            detail="Only PDF filenames are accepted",
        )

    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    VECTORSTORE_DIR.parent.mkdir(parents=True, exist_ok=True)
    temp_path = DOCUMENTS_DIR / (safe_filename + ".uploading")
    total = 0
    try:
        with _corpus_lock, temp_path.open("wb") as buffer:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="PDF exceeds 25 MiB limit")
                buffer.write(chunk)
            if total == 0 or not temp_path.read_bytes().startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail="Invalid or empty PDF")
            file_path = DOCUMENTS_DIR / safe_filename
            # Keep the prior file recoverable until new contents have been checked.
            previous_path = file_path.with_suffix(file_path.suffix + ".previous")
            if file_path.exists():
                file_path.replace(previous_path)
            temp_path.replace(file_path)
            try:
                result = ingest_documents()
                refresh_vectorstore()
            except Exception:
                file_path.unlink(missing_ok=True)
                if previous_path.exists():
                    previous_path.replace(file_path)
                    try:
                        ingest_documents()
                        refresh_vectorstore()
                    except Exception:
                        logger.exception("event=upload_rollback_index_failed")
                raise
            previous_path.unlink(missing_ok=True)
    finally:
        temp_path.unlink(missing_ok=True)

    logger.info(
        "event=document_uploaded filename=%s "
        "pages=%s chunks=%s time_seconds=%s",
        safe_filename,
        result.get("pages", 0),
        result.get("chunks", 0),
        result.get("time_seconds", 0),
    )

    return {
        "message": "File uploaded successfully",
        "filename": safe_filename,
        "indexing": result,
    }


# =====================================================
# CITATION HELPERS
# =====================================================

def prepare_cited_context(retrieved):
    """
    Assign source identifiers [S1], [S2], etc.
    to retrieved document chunks.

    The retriever returns context and sources
    in matching order.
    """
    sources = retrieved.get("sources", [])
    raw_context = retrieved.get("context", "")

    if not sources or not raw_context.strip():
        return "", {}

    chunks = raw_context.split("\n\n---\n\n")

    if len(chunks) != len(sources):
        raise ValueError(
            "Retrieved context and source count do not match."
        )

    context_parts = []
    source_map = {}

    for index, (chunk, source) in enumerate(
        zip(chunks, sources),
        start=1,
    ):
        source_id = f"S{index}"

        context_parts.append(
            f"[{source_id}]\n{chunk}"
        )

        source_map[source_id] = source

    return (
        "\n\n---\n\n".join(context_parts),
        source_map,
    )


def extract_cited_sources(answer, source_map):
    """
    Return only retrieved document chunks
    explicitly cited in the generated answer.
    """
    cited_ids = re.findall(
        r"\[S(\d+)\]",
        answer,
        flags=re.IGNORECASE,
    )

    filtered_sources = []
    seen_ids = set()

    for number in cited_ids:
        source_id = f"S{int(number)}"

        if source_id in seen_ids:
            continue

        if source_id not in source_map:
            continue

        seen_ids.add(source_id)

        source = source_map[source_id].copy()
        source["source_id"] = source_id

        filtered_sources.append(source)

    return filtered_sources


# =====================================================
# ORIGINAL NON-STREAMING CHAT
# =====================================================

@router.post("/chat")
def chat(request: ChatRequest):
    start_time = time.perf_counter()

    try:
        retrieved = retrieve_context(request.question)

        context, source_map = prepare_cited_context(
            retrieved
        )

        generation_start = time.perf_counter()

        answer = generate_answer(
            question=request.question,
            context=context,
            history=request.history,
        )

        generation_time = round(
            time.perf_counter() - generation_start,
            3,
        )

        if answer.strip() == NOT_FOUND_MESSAGE:
            filtered_sources = []
        else:
            filtered_sources = extract_cited_sources(
                answer,
                source_map,
            )

        total_time = round(
            time.perf_counter() - start_time,
            3,
        )

        source_files = list(
            {
                source["source_file"]
                for source in filtered_sources
            }
        )

        logger.info(
            (
                "event=chat_success question=%r "
                "retrieval_seconds=%s "
                "generation_seconds=%s "
                "total_seconds=%s "
                "chunks_retrieved=%s "
                "chunks_cited=%s "
                "documents=%s model=%s"
            ),
            request.question,
            retrieved["retrieval_time_seconds"],
            generation_time,
            total_time,
            len(retrieved["sources"]),
            len(filtered_sources),
            source_files,
            LLM_MODEL_NAME,
        )

        if (
            answer != NOT_FOUND_MESSAGE
            and not filtered_sources
        ):
            logger.warning(
                "event=chat_missing_valid_citations "
                "question=%r",
                request.question,
            )

        return {
            "question": request.question,
            "answer": answer,
            "sources": filtered_sources,
            "retrieval_time_seconds": retrieved[
                "retrieval_time_seconds"
            ],
            "generation_time_seconds": generation_time,
            "total_time_seconds": total_time,
        }

    except Exception:
        total_time = round(
            time.perf_counter() - start_time,
            3,
        )

        logger.exception(
            "event=chat_error question=%r "
            "total_seconds=%s",
            request.question,
            total_time,
        )

        raise


# =====================================================
# SERVER-SENT EVENTS FORMATTER
# =====================================================

def make_stream_event(event_type, data):
    """
    Format data as a Server-Sent Event.
    """
    payload = json.dumps(
        data,
        ensure_ascii=False,
    )

    return (
        f"event: {event_type}\n"
        f"data: {payload}\n\n"
    )


# =====================================================
# LIVE AI RESPONSE STREAMING
# =====================================================

@router.post("/chat/stream")
def stream_chat(request: ChatRequest):
    """
    Stream AI-generated text to React.

    Events:
    retrieval - Document retrieval completed
    token     - Newly generated text
    done      - Final answer and source information
    error     - Streaming request failed
    """

    def event_generator():
        start_time = time.perf_counter()

        try:
            # STEP 1: RETRIEVE DOCUMENT CONTEXT

            retrieved = retrieve_context(
                request.question
            )

            context, source_map = prepare_cited_context(
                retrieved
            )

            yield make_stream_event(
                "retrieval",
                {
                    "retrieval_time_seconds": retrieved[
                        "retrieval_time_seconds"
                    ],
                    "chunks_retrieved": len(
                        retrieved["sources"]
                    ),
                },
            )

            # STEP 2: STREAM THE LLM RESPONSE

            generation_start = time.perf_counter()
            answer_parts = []

            for token in stream_answer(
                question=request.question,
                context=context,
                history=request.history,
            ):
                answer_parts.append(token)

                yield make_stream_event(
                    "token",
                    {
                        "text": token,
                    },
                )

            answer = "".join(answer_parts).strip()

            generation_time = round(
                time.perf_counter() - generation_start,
                3,
            )

            # STEP 3: FILTER CITED SOURCES

            if answer == NOT_FOUND_MESSAGE:
                filtered_sources = []
            else:
                filtered_sources = extract_cited_sources(
                    answer,
                    source_map,
                )

            if (
                answer != NOT_FOUND_MESSAGE
                and not filtered_sources
            ):
                logger.warning(
                    "event=chat_stream_missing_citations "
                    "question=%r",
                    request.question,
                )

            # STEP 4: RECORD PERFORMANCE

            total_time = round(
                time.perf_counter() - start_time,
                3,
            )

            source_files = list(
                {
                    source["source_file"]
                    for source in filtered_sources
                }
            )

            logger.info(
                (
                    "event=chat_stream_success "
                    "question=%r "
                    "retrieval_seconds=%s "
                    "generation_seconds=%s "
                    "total_seconds=%s "
                    "chunks_retrieved=%s "
                    "chunks_cited=%s "
                    "documents=%s model=%s"
                ),
                request.question,
                retrieved["retrieval_time_seconds"],
                generation_time,
                total_time,
                len(retrieved["sources"]),
                len(filtered_sources),
                source_files,
                LLM_MODEL_NAME,
            )

            # STEP 5: SEND FINAL RESPONSE

            yield make_stream_event(
                "done",
                {
                    "question": request.question,
                    "answer": answer,
                    "sources": filtered_sources,
                    "retrieval_time_seconds": retrieved[
                        "retrieval_time_seconds"
                    ],
                    "generation_time_seconds": generation_time,
                    "total_time_seconds": total_time,
                },
            )

        except Exception:
            logger.exception(
                "event=chat_stream_error "
                "question=%r",
                request.question,
            )

            yield make_stream_event(
                "error",
                {
                    "message": (
                        "AI streaming failed. "
                        "Check the FastAPI terminal."
                    ),
                },
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
