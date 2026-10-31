
import time
import re

from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings

from app.core.config import (
    DOCUMENTS_DIR,
    EMBEDDING_MODEL_NAME,
    TOP_K,
    VECTORSTORE_DIR,
)


# ==========================================
# EMBEDDINGS AND FAISS
# ==========================================

_embeddings = None
_vectorstore = None

MAX_CONTEXT_CHARS = 7000


def get_embeddings():
    global _embeddings

    if _embeddings is None:
        _embeddings = HuggingFaceEmbeddings(
            model_name=EMBEDDING_MODEL_NAME
        )

    return _embeddings


def load_vectorstore(force_reload=False):
    global _vectorstore

    if _vectorstore is None or force_reload:
        _vectorstore = FAISS.load_local(
            str(VECTORSTORE_DIR),
            get_embeddings(),
            allow_dangerous_deserialization=True,
        )

    return _vectorstore


def refresh_vectorstore():
    return load_vectorstore(force_reload=True)


# ==========================================
# SIMPLE DOCUMENT MATCHING
# ==========================================

def normalize_text(text):
    text = str(text).lower()
    return re.sub(r"[^a-z0-9]+", "", text)



def find_requested_document(question, vectorstore):
    question_lower = question.lower()
    question_compact = normalize_text(question)

    filenames = {
        doc.metadata.get("source_file", "")
        for doc in vectorstore.docstore._dict.values()
    }
    filenames.discard("")

    # First check whether a complete filename is mentioned.
    for filename in sorted(filenames, key=len, reverse=True):
        stem = filename.rsplit(".", 1)[0]
        if normalize_text(stem) in question_compact:
            return filename

    # For resume questions, search only resume filenames.
    if "resume" in question_lower or re.search(r"\bcv\b", question_lower):
        resumes = [
            filename for filename in filenames
            if "resume" in filename.lower()
            or re.search(r"\bcv\b", filename.lower())
        ]

        if len(resumes) == 1:
            return resumes[0]

        # Ignore punctuation and spaces in names.
        # Example: Sai Bhargav -> saibhargav
        question_name = re.sub(
            r"\b(resume|cv|explain|describe|summarize|of|the)\b",
            "",
            question_lower
        )
        question_name = re.sub(r"'s\b", "", question_name)
        question_name = normalize_text(question_name)

        for filename in sorted(resumes):
            filename_name = re.sub(
                r"(?i)resume|cv|final|updated",
                "",
                filename.rsplit(".", 1)[0]
            )
            filename_name = normalize_text(filename_name)

            if question_name and (
                question_name in filename_name
                or filename_name in question_name
            ):
                return filename

    return None

    """
    Select a document only when the user clearly
    requests a particular PDF or resume.

    Otherwise, use normal FAISS semantic search.
    """

    question_normalized = normalize_text(question)
    question_lower = question.lower()

    filenames = {
        doc.metadata.get("source_file", "")
        for doc in vectorstore.docstore._dict.values()
    }

    filenames.discard("")

    # Match an explicitly mentioned PDF filename.
    for filename in sorted(filenames, key=len, reverse=True):
        stem = filename.rsplit(".", 1)[0]

        if normalize_text(stem) in question_normalized:
            return filename

    # Match resume requests to indexed resume documents.
    if "resume" in question_lower or re.search(
        r"\bcv\b", question_lower
    ):
        resumes = [
            name for name in filenames
            if "resume" in name.lower()
            or re.search(r"\bcv\b", name.lower())
        ]

        if len(resumes) == 1:
            return resumes[0]

        # Match person name when several resumes exist.
        question_words = set(
            re.findall(r"[a-z]+", question_lower)
        )

        best_filename = None
        best_score = 0

        for filename in resumes:
            filename_words = set(
                re.findall(r"[a-z]+", filename.lower())
            )

            filename_words -= {
                "resume", "cv", "pdf", "final", "updated"
            }

            score = len(question_words & filename_words)

            if score > best_score:
                best_score = score
                best_filename = filename

        if best_filename:
            return best_filename

    return None


# ==========================================
# BASIC FAISS RETRIEVAL
# ==========================================

def retrieve_context(question: str):
    start_time = time.perf_counter()

    vectorstore = load_vectorstore()

    print("\n========== RAG RETRIEVAL ==========")
    print(f"Question: {question}")

    matched_document = find_requested_document(
        question,
        vectorstore
    )

    if matched_document:
        print(f"Matched document: {matched_document}")

        # Search only the selected document.
        results = vectorstore.similarity_search_with_score(
            question,
            k=max(TOP_K, 5),
            filter={"source_file": matched_document},
            fetch_k=vectorstore.index.ntotal,
        )

    else:
        print("Using basic FAISS semantic search")

        # No hybrid ranking or keyword scoring.
        results = vectorstore.similarity_search_with_score(
            question,
            k=TOP_K,
        )

    context_parts = []
    sources = []
    total_context_length = 0

    for doc, distance in results:
        source_file = doc.metadata.get(
            "source_file", "unknown"
        )

        page = int(doc.metadata.get("page", 0))

        chunk_id = doc.metadata.get(
            "chunk_id", "unknown"
        )

        header = (
            f"Document: {source_file}\n"
            f"Page: {page + 1}\n"
            f"Content:\n"
        )

        remaining = (
            MAX_CONTEXT_CHARS
            - total_context_length
            - len(header)
        )

        if remaining <= 0:
            break

        content = doc.page_content[:remaining]

        context_parts.append(header + content)

        total_context_length += (
            len(header) + len(content)
        )

        sources.append({
            "source_file": source_file,
            "page": page,
            "chunk_id": chunk_id,
            "score": round(float(distance), 4),
            "preview": content[:250],
        })

        print(
            f"Selected: {source_file} | "
            f"Page: {page + 1} | "
            f"FAISS distance: {distance:.4f}"
        )

    retrieval_time = round(
        time.perf_counter() - start_time,
        3
    )

    print(f"Selected chunks: {len(sources)}")
    print(f"Retrieval time: {retrieval_time}s")
    print("===================================\n")

    return {
        "context": "\n\n---\n\n".join(context_parts),
        "sources": sources,
        "retrieval_time_seconds": retrieval_time,
        "matched_document": matched_document,
    }
