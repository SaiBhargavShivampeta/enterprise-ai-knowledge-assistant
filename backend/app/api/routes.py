import shutil
from fastapi import APIRouter, UploadFile, File

from app.core.config import (
    DOCUMENTS_DIR,
    EMBEDDING_MODEL_NAME,
    LLM_MODEL_NAME,
    VECTORSTORE_DIR,
)
from app.rag.ingestion import ingest_documents
from app.rag.retriever import retrieve_context
from app.rag.generator import generate_answer
from app.schemas.chat import ChatRequest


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
        return {"message": "Document not found", "filename": filename}

    file_path.unlink()
    result = ingest_documents()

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

    return {
        "message": "File uploaded successfully",
        "filename": file.filename,
        "indexing": result,
    }


@router.post("/chat")
def chat(request: ChatRequest):
    retrieved = retrieve_context(request.question)

    answer = generate_answer(
        question=request.question,
        context=retrieved["context"],
    )

    return {
        "question": request.question,
        "answer": answer,
        "sources": retrieved["sources"],
        "retrieval_time_seconds": retrieved["retrieval_time_seconds"],
    }