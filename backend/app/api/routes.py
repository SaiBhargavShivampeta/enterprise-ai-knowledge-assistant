import shutil
import time

from fastapi import APIRouter, File, UploadFile

from app.core.config import (
    DOCUMENTS_DIR,
    EMBEDDING_MODEL_NAME,
    LLM_MODEL_NAME,
    VECTORSTORE_DIR,
)
from app.rag.generator import generate_answer
from app.rag.ingestion import ingest_documents
from app.rag.retriever import refresh_vectorstore, retrieve_context
from app.schemas.chat import ChatRequest
from app.utils.logger import logger


router = APIRouter()


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.get("/documents")
def list_documents():
    documents = []

    for file_path in DOCUMENTS_DIR.glob("*.pdf"):
        documents.append(
            {
                "filename": file_path.name,
                "size_kb": round(file_path.stat().st_size / 1024, 2),
            }
        )

    return {"documents": documents}


@router.delete("/documents/{filename}")
def delete_document(filename: str):
    file_path = DOCUMENTS_DIR / filename

    if not file_path.exists():
        return {
            "message": "Document not found",
            "filename": filename,
        }

    file_path.unlink()

    result = ingest_documents()
    refresh_vectorstore()

    logger.info(
        "event=document_deleted filename=%s pages=%s chunks=%s time_seconds=%s",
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


@router.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    file_path = DOCUMENTS_DIR / file.filename

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    result = ingest_documents()
    refresh_vectorstore()

    logger.info(
        "event=document_uploaded filename=%s pages=%s chunks=%s time_seconds=%s",
        file.filename,
        result.get("pages", 0),
        result.get("chunks", 0),
        result.get("time_seconds", 0),
    )

    return {
        "message": "File uploaded successfully",
        "filename": file.filename,
        "indexing": result,
    }


@router.post("/chat")
def chat(request: ChatRequest):
    start_time = time.perf_counter()

    try:
        retrieved = retrieve_context(request.question)

        generation_start = time.perf_counter()

        answer = generate_answer(
            question=request.question,
            context=retrieved["context"],
            history=request.history,
        )

        generation_time = round(
            time.perf_counter() - generation_start,
            3,
        )

        total_time = round(
            time.perf_counter() - start_time,
            3,
        )

        source_files = list(
            {
                source["source_file"]
                for source in retrieved["sources"]
            }
        )

        logger.info(
            (
                "event=chat_success question=%r "
                "retrieval_seconds=%s generation_seconds=%s "
                "total_seconds=%s chunks_retrieved=%s "
                "documents=%s model=%s"
            ),
            request.question,
            retrieved["retrieval_time_seconds"],
            generation_time,
            total_time,
            len(retrieved["sources"]),
            source_files,
            LLM_MODEL_NAME,
        )

        return {
            "question": request.question,
            "answer": answer,
            "sources": retrieved["sources"],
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
            "event=chat_error question=%r total_seconds=%s",
            request.question,
            total_time,
        )

        raise