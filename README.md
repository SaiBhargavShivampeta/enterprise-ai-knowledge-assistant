# Enterprise AI Knowledge Assistant

An enterprise-grade Retrieval-Augmented Generation (RAG) application that enables users to upload PDF documents and ask natural language questions grounded in the uploaded content. The system combines semantic search, vector embeddings, and local LLM inference to provide accurate, context-aware responses with source citations.

---

## Features

- Upload and index PDF documents
- Semantic search using FAISS vector database
- Retrieval-Augmented Generation (RAG)
- Local LLM inference using Ollama (Llama 3.2)
- Source citation with page references
- Multi-document knowledge base
- Conversation history support
- Document management (upload/delete)
- Backend metrics endpoint
- REST API with FastAPI
- React + TypeScript frontend
- Docker support

---

## Tech Stack

### Backend
- Python
- FastAPI
- LangChain
- FAISS
- Sentence Transformers
- Ollama
- Llama 3.2
- PyPDF
- Docker

### Frontend
- React
- TypeScript
- Vite
- Axios
- React Markdown

---

## System Architecture

```
               Upload PDF
                    │
                    ▼
            Document Ingestion
                    │
                    ▼
          Text Chunking Pipeline
                    │
                    ▼
      Sentence Transformer Embeddings
                    │
                    ▼
          FAISS Vector Database
                    │
         User Question
                    │
                    ▼
        Semantic Similarity Search
                    │
                    ▼
         Retrieved Context + History
                    │
                    ▼
           Ollama (Llama 3.2)
                    │
                    ▼
      Answer + Source Citations
```

---

## Project Structure

```
enterprise-ai-knowledge-assistant/

backend/
    app/
        api/
        core/
        rag/
        schemas/

frontend/
    src/

docs/

README.md
docker-compose.yml
```

---

## REST API

| Endpoint | Description |
|----------|-------------|
| GET /api/health | Health check |
| GET /api/documents | List indexed documents |
| POST /api/upload | Upload PDF |
| DELETE /api/documents/{filename} | Delete document |
| POST /api/chat | Ask questions |
| GET /api/metrics | System metrics |

---

## RAG Pipeline

1. Upload PDF
2. Extract document text
3. Split into chunks
4. Generate embeddings
5. Store vectors in FAISS
6. Retrieve top matching chunks
7. Send retrieved context to Llama 3.2
8. Return grounded response with citations

---

## Running Locally

### Backend

```bash
cd backend
python -m uvicorn app.main:app --reload
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

---

## Docker

```bash
docker compose up --build
```

---

## Example Questions

- Summarize this document.
- What cloud technologies are mentioned?
- Which machine learning frameworks are used?
- What certifications are listed?
- What experience does the candidate have with Azure?
- Compare the uploaded documents.

---

## Future Enhancements

- Hybrid Search (BM25 + Vector Search)
- Role-based Authentication
- Streaming Responses
- Multi-user Support
- PostgreSQL Metadata Store
- Cloud Deployment
- Redis Caching
- Evaluation Dashboard

---

## Author

Sai Bhargav Shivampeta