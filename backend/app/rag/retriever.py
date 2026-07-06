import time
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

from app.core.config import VECTORSTORE_DIR, EMBEDDING_MODEL_NAME, TOP_K


def retrieve_context(question: str):
    start_time = time.time()

    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)

    vectorstore = FAISS.load_local(
        str(VECTORSTORE_DIR),
        embeddings,
        allow_dangerous_deserialization=True,
    )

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