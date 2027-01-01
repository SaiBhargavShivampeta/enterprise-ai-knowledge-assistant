# Folio · Enterprise AI Knowledge Assistant

Ask questions across private PDF libraries, compare documents and inspect the passages behind each answer. Folio runs locally with FastAPI, React and SQLite. Optional PostgreSQL, pgvector and Ollama support larger experiments.

**Release status · Local pilot**

Use synthetic data on a trusted machine. Shared deployment remains blocked by the [security and release review](docs/release-validation.md#security-review).

[Runbook](docs/runbook.md) · [Measured results](docs/release-validation.md) · [Original audit](docs/enterprise-audit.md) · [Acceptance checklist](docs/roadmap-and-acceptance.md)

![Folio showing a cited retention answer, two ready documents and an answer mode selector](docs/workspace.png)

## Run a local demo

Start Docker Desktop. Run the following from the repository root in PowerShell for a **new** workspace. The account command asks for a password of at least 14 characters without displaying it.

```powershell
docker compose up --build --wait -d
docker compose exec workspace python -m app.store Research avery steward
Invoke-RestMethod http://127.0.0.1:8000/api/ready
```

Already using the verification workspace? Keep the existing project name with `docker compose -p folioverify up --build --wait -d` and sign in with your existing account. Changing the project name selects a different data volume.

1. Create a one-page PDF named **Helios.pdf** containing “The Helios archive retention period is 47 days.” Use selectable text.
2. Open [Folio on localhost](http://127.0.0.1:8000), sign in, choose **Add PDF** and wait for **Ready**. In **Library**, select the PDF and return to **Ask**.
3. Choose **Extractive** and ask “How long is the Helios archive kept?” Click **[S1]** to verify 47 days on the highlighted page.
4. Ask “What is the Helios licensing fee?” The assistant should decline to answer without sources.
5. Optionally start Ollama on the host, run `ollama pull qwen2.5:0.5b` once and choose **Local synthesis**. Ask for an overview. Check the label on the reply to see which mode delivered the answer.

Stop with `docker compose stop` using the same project name. The named volume retains the workspace. See the [runbook](docs/runbook.md) for sharing, development, model setup, PostgreSQL and recovery.

| Check a citation | Ask on a phone-sized screen |
| --- | --- |
| ![The original extracted page with the cited sentence highlighted](docs/evidence.png) | ![Mobile view with the citation next to the claim](docs/mobile.png) |

## What runs where

```mermaid
flowchart LR
    UI[React workspace] -->|Loopback HTTP| API[FastAPI]
    API --> Auth[Sessions and document grants]
    API -->|Queue PDF| DB[(SQLite or PostgreSQL)]
    DB --> Worker[Ingestion worker]
    Worker --> Parser[PDF subprocess]
    Parser --> Worker
    Worker -->|Publish passages and optional vectors| DB
    Auth --> Search[Scoped search and rerank]
    DB --> Search
    Search --> Answer[Evidence checks]
    Answer <-->|Optional local inference| Model[Ollama]
    Answer -->|Recheck access| UI
```

The default image uses keyword retrieval. A separate Python installation with cached MiniLM can add dense retrieval and rank fusion. The worker shares the API process. PDF bytes, permissions and chunks live in the database. The experimental read-only tool workflow is disabled by default. See the [implementation record](docs/implementation.md) and [longer-term design](docs/target-architecture.md).

## How the release candidate performed

One fixed run used 11 unseen synthetic PDFs and 17 questions. The browser requests local synthesis. If the model cannot produce a checked rewrite, the application can return the original evidence. The main quality limitation was frequent fallback.

| Measure | Result |
| --- | ---: |
| Expected documents retrieved in top five | 13/13 |
| Correct responses to answerable questions | 10/11 |
| Expected facts supported by citations | 24/26 |
| Precise citations under the fixture rules | 12/12 |
| Required abstentions | 6/6 |
| Extractive fallback among displayed answers | 8/10 |
| Median / p95 chat latency, all requests | 569 / 1,012 ms |

Two answers used synthesis. One answerable paraphrase was missed despite successful retrieval. The small sample includes scoped queries and warm local inference. These measurements do not establish general accuracy or a service-level guarantee.

[Evaluation method and security review](docs/release-validation.md) · [Raw output](docs/release-results.json) · [GPU benchmark](docs/local-synthesis.md)

## Reproduce validation

Follow [Windows development setup](docs/runbook.md#windows-development) to install the frontend and Python dependencies. Run the checks separately on low-memory hosts. For the live browser test, have Edge and local Ollama with the Qwen model available.

```powershell
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
Set-Location backend
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe release_eval.py
$env:LIVE_MODEL = '1'
.\venv\Scripts\python.exe demo_check.py
```

The evaluation and browser test create temporary workspaces. The browser test refreshes the synthetic screenshots. Running without `LIVE_MODEL` exercises extraction. The [GitHub workflow](.github/workflows/checks.yml) also checks dependencies, PostgreSQL restore and container readiness. Hosted CI does not benchmark the laptop GPU.
