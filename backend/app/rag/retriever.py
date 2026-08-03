import time
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

from app.core.config import VECTORSTORE_DIR, EMBEDDING_MODEL_NAME, TOP_K


_embeddings = None
_vectorstore = None


def get_embeddings():
    global _embeddings

    if _embeddings is None:
        _embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)

    return _embeddings


def load_vectorstore(force_reload: bool = False):
    global _vectorstore

    if _vectorstore is None or force_reload:
        _vectorstore = FAISS.load_local(
            str(VECTORSTORE_DIR),
            get_embeddings(),
            allow_dangerous_deserialization=True,
        )

    return _vectorstore


def refresh_vectorstore():
    load_vectorstore(force_reload=True)


def retrieve_context(question: str):
    start_time = time.time()

    vectorstore = load_vectorstore()
    results = vectorstore.similarity_search_with_score(question, k=TOP_K)

    context_parts = []
    sources = []

    for doc, score in results:
        context_parts.append(doc.page_content)

        sources.append({
            "source_file": doc.metadata.get("source_file", "unknown"),
            "page": doc.metadata.get("page", "unknown"),
            "chunk_id": doc.metadata.get("chunk_id", "unknown"),
            "score": round(float(score), 4),
            "preview": doc.page_content[:250],
        })

    return {
        "context": "\n\n".join(context_parts),
        "sources": sources,
        "retrieval_time_seconds": round(time.time() - start_time, 3),
    }