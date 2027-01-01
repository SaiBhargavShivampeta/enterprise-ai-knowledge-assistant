# Folio · Enterprise AI Knowledge Assistant

Folio is a local pilot for asking questions across access-controlled PDFs. It offers checked local synthesis and cited excerpts. It has local accounts and a private library for each contributor. Use synthetic documents until the shared-deployment gates in [implementation evidence](docs/implementation.md) pass.

[Original audit](docs/enterprise-audit.md) · [Acceptance checklist](docs/roadmap-and-acceptance.md) · [Target design](docs/target-architecture.md) · [Verification results](docs/implementation.md)

## Start with Docker

If this checkout already has the verification container on port 8000, use `docker compose -p folioverify exec workspace python -m app.store Research avery steward` to create your first account there. That project has its own private volume. Use `docker compose -p folioverify stop` before starting a different project on the same port.

From the repository root in PowerShell, with Docker Desktop running, run the following commands. The second asks for a new password of at least 14 characters. Input is hidden.

```powershell
docker compose up --build -d --wait
docker compose exec workspace python -m app.store Research avery steward
```

Visit [the local workspace](http://127.0.0.1:8000) and sign in as `avery`. Use a unique username for each account. For a second user run `docker compose exec workspace python -m app.store Research sam reader`. Sign out to switch accounts. Stop the service with `docker compose stop`. Start it again with `docker compose start`. The named volume holds the database.

1. Make a one-page text PDF containing “The Helios archive retention period is 47 days.” Save it as Helios.pdf.
2. Choose **Add PDF**. Open **Library**, wait for Ready and choose **Ask**.
3. Ask “What is the Helios retention period?” Open S1 to check the page and highlighted passage.
4. As the owner, grant Sam access from Library. Sign in as Sam to verify read access. Revoke the grant as Avery and repeat the search in a new session.
5. Review **Activity**. For the repeatable automated version, run the browser check below.

### Asking about a selected file

In Library, check the box beside a ready PDF and switch to Ask. The selection count appears below the question box. Try “What is this document about?” for a short overview, or “Tell me about Helios” for a specific topic. Each source button opens the original extracted page. For a general overview, select one to five documents. If your library contains exactly one accessible ready document, you can leave the selection empty. When multiple documents are available, select the ones you want summarized.

The upload notice follows the document's status during polling. Allow a few seconds for a completed job to appear. Summaries use representative passages and can miss details. A subject-specific question still needs matching evidence.

![Workspace with a cited answer](docs/workspace.png)

Docker serves a static build, SQLite, local keyword retrieval and a choice of answer modes on loopback. The development server, model runtime and PostgreSQL are optional. The original PDFs and FAISS files are outside this database. No automatic import assigns old data to a new account. Confirm ownership and retention before uploading copies. Deletion in Folio removes the active database copy, including vectors. It cannot remove originals elsewhere, old indexes, previously delivered text or backups.

## Windows development

Use Python 3.13 and Node 24. Run from the root. If the ignored environment already exists, reuse it. Keep the local backend on loopback and access logging off. Run the account command once per new user.

```powershell
npm.cmd --prefix frontend ci --ignore-scripts
npm.cmd --prefix frontend run build
Set-Location backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-test.txt
.\venv\Scripts\python.exe -m app.store Research avery steward
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --no-access-log --no-proxy-headers
```

Open the same local address. For UI editing run `npm.cmd --prefix frontend run dev` from a second terminal at the root. The Vite proxy forwards API calls locally. Stop development with Ctrl+C.

### Optional local models

From backend install `-r requirements-semantic.txt` in the same environment. Provision the approved MiniLM model in the local Hugging Face cache before starting. Runtime loads cached files only. Set `$env:SEARCH_MODE="hybrid"` before starting the API to embed **new** documents. Existing lexical records remain searchable. A deployment with embedded records needs that encoder for queries. Leave lexical mode enabled on memory-constrained hosts.

The browser asks for **Local synthesis** by default. To use it, run Ollama locally and pull the free model once with `ollama pull qwen2.5:0.5b`. Folio has no cloud fallback. Choose **Extractive** for immediate quotes without inference. Each answer shows what actually ran. Click an inline citation to see its evidence. See [local setup, benchmarks and limitations](docs/local-synthesis.md).

The API defaults to extraction when `answer_mode` is omitted. Set `$env:ANSWER_MODE="synthesis"` to change this default. The legacy value `ollama` selects the new path. Set `$env:ENABLE_AGENT="1"` for the experimental read workflow in [the implementation guide](docs/implementation.md).

### PostgreSQL

Use an empty dedicated database with pgvector installed by a database administrator. Supply its private PostgreSQL connection URI through the process environment variable `KNOWLEDGE_DB` via a local secret manager, for both account creation and service startup. Use a non-superuser account allowed to create tables in its own schema. Do not point this at an existing business database. No legacy tables need to be converted. The automated PostgreSQL check below provisions a disposable database with generated credentials and exercises a restore without touching the configured database.

### Repeat the checks

Run in backend with the environment above and the built frontend. The browser script uses installed Edge on Windows and writes synthetic screenshots under docs. The PostgreSQL test uses Docker. Evaluation with semantic search requires the optional dependencies and cached MiniLM. Run the performance test alone.

```powershell
.\venv\Scripts\python.exe -m pytest -q
docker pull pgvector/pgvector:pg17
.\venv\Scripts\python.exe check_postgres.py
.\venv\Scripts\python.exe demo_check.py
.\venv\Scripts\python.exe evaluate.py --semantic
.\venv\Scripts\python.exe load_check.py
npm.cmd --prefix ../frontend run lint
npm.cmd --prefix ../frontend audit
```

### Backup and restore

For local SQLite, use `python recovery.py data/workspace.db backup.db` with the project interpreter. Restore separately with `python recovery.py backup.db restored.db`. Both destinations must be new. The tool uses SQLite's backup API, invalidates sessions and checks integrity and foreign keys. Protect backup files as sensitive data. A restored copy may include revoked access and deleted content. Reconcile grants and deletions against current records in isolation before switching the database path. No automatic switch is performed.
