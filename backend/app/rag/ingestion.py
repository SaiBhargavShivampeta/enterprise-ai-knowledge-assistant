import time
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

from app.core.config import (
    DOCUMENTS_DIR,
    VECTORSTORE_DIR,
    EMBEDDING_MODEL_NAME,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
)


def ingest_documents():
    start_time = time.time()
    documents = []

    DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
    VECTORSTORE_DIR.parent.mkdir(parents=True, exist_ok=True)

    for file_path in DOCUMENTS_DIR.glob("*.pdf"):
        loader = PyPDFLoader(str(file_path))
        pages = loader.load()

        for page in pages:
            page.metadata["source_file"] = file_path.name

        documents.extend(pages)

    if not documents:
        # An empty corpus must replace the persisted generation too. Leaving
        # index.faiss/index.pkl behind makes deleted passages searchable.
        for index_file in (VECTORSTORE_DIR / "index.faiss", VECTORSTORE_DIR / "index.pkl"):
            index_file.unlink(missing_ok=True)
        return {
            "message": "No PDF files found",
            "pages": 0,
            "chunks": 0,
            "time_seconds": 0,
        }

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ".", " ", ""],
    )

    chunks = splitter.split_documents(documents)

    for i, chunk in enumerate(chunks):
        chunk.metadata["chunk_id"] = i

    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)

    vectorstore = FAISS.from_documents(chunks, embeddings)
    vectorstore.save_local(str(VECTORSTORE_DIR))

    return {
        "message": "Documents indexed successfully",
        "pages": len(documents),
        "chunks": len(chunks),
        "time_seconds": round(time.time() - start_time, 2),
    }
