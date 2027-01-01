# Folio implementation and release evidence

**Decision · Use for local evaluation with synthetic PDFs. Shared deployment remains blocked.** The audit and its 25 [acceptance gates](roadmap-and-acceptance.md) remain the release criteria. This report records partial delivery and tests. See the [demo instructions](../README.md).

## What runs

```mermaid
flowchart LR
  User[React workspace] -->|same origin| API[FastAPI]
  API --> Auth[Session and tenant checks]
  Auth --> D[(SQLite or PostgreSQL)]
  API -->|private queued PDF| D
  W[Worker thread] -->|claim with lease| D
  W --> P[PDF parser subprocess]
  W --> M[Optional local MiniLM]
  W -->|commit ready chunks| D
  API --> R[Scoped retrieval]
  R --> D
  R --> M
  R --> A[Excerpt selection]
  A --> O[Optional local Ollama]
  A --> V[Validate quotes and recheck grants]
  V -->|SSE or JSON| User
  API --> T[Optional read workflow]
  T --> D
  T --> V
```

The original FAISS files and unsigned pickle are never opened. Each uploaded document has a random ID. Bytes, lifecycle, permissions, page chunks and vectors live in the same database. Upload and job creation share a transaction. Another transaction publishes all chunks and ready status together. Delete cascades through chunks and grants. Ownership and tenancy come from the session. Duplicate names within one owner's library return 409. Use a new filename for another version. Historical imports and ownership decisions remain manual.

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> processing
  processing --> ready: atomic publication
  processing --> invalid: unsupported content
  processing --> failed: transient error
  failed --> queued: owner retries
  processing --> processing: reclaim expired lease
  ready --> [*]: owner deletes
  processing --> [*]: delete prevents publication
```

The browser polls for job status. Expired claims are retried on worker startup or the next polling cycle. A stale lease cannot publish. Pending and failed documents stay out of search. Synchronous callers may still POST /api/upload. The UI sends background=true. Unsupported uploads have their bytes cleared and the owner can remove the invalid row. Maximum file size is 25 MiB with limits of 150 pages and 500 chunks. Linux imposes parser CPU and address space limits. Windows uses the subprocess deadline and output bounds. The parser shares local OS permissions and lacks a separate network sandbox.

## Access model and API

POST /api/login accepts login and password. Pass the returned opaque token as a bearer header, store it only in memory and invalidate with POST /api/logout. A session lasts one hour. Passwords use salted scrypt. The service stores only session digests. Account setup requires local CLI access. The login throttle is per process and shared by all users.

| Role | Effective permissions |
|---|---|
| Reader | Search, cite and view text pages with explicit read access |
| Contributor | Reader plus upload, retry and delete owned documents |
| Steward | Contributor plus grant or revoke read access on owned documents and view tenant events |
| Operator | Tenant events only, with no implicit access to documents |

A tenant is a department in this pilot. A tenant match alone grants no document access. Every document query includes an ownership or grant check. Composite foreign keys constrain grants. App policies are the primary enforcement boundary. The database runtime role currently owns tables, so independent PostgreSQL row security, group policy, OIDC, user deactivation, separated migration roles and an audited import are open.

| Endpoint | Behavior |
|---|---|
| GET /api/health and /api/ready | Liveness and database connectivity respectively. Model readiness is separate work. |
| GET /api/documents and /api/metrics | Authorized library, active count and pending or unsuccessful jobs |
| DELETE /api/documents/{filename} | Owner-scoped removal. An absent or inaccessible document cannot be deleted. |
| PUT /api/library/{id}/access | Steward supplies login and boolean allow. No cross-tenant sharing. |
| POST /api/library/{id}/retry | Owner retries a failed job. |
| GET /api/library/{id}/pages/{page} | Zero-based extracted text. UI displays one-based pages. |
| POST /api/chat and /api/chat/stream | Question, up to six history messages and optional document_ids. SSE emits retrieval, validated answer fragments and done, or a terminal error. |
| GET /api/admin/events | Recent tenant actions without questions or document text |
| POST /api/agent | Optional bounded workflow with tool, question and ids. |

The experimental agent supports search with one ID and compare with two distinct IDs. The caller explicitly selects the workflow. It runs at most two scoped lexical searches. A fixed plan keeps document instructions out of tool selection. A five-second deadline is checked between steps with a PostgreSQL statement timeout. Blocking system calls can outlast the deadline. Results contain quoted evidence and a step list. The comparison presents supporting passages side by side through the API. It abstains when both sides lack sufficient evidence. There are no mutation, shell, network or arbitrary SQL tools. Side effects require future approval handling and separate review. Keep ENABLE_AGENT unset for routine use.

### Security boundaries

- Both answer transports validate exact substring, source membership, relevance terms and some instruction patterns. Treat quotes as untrusted. React prints plain text. The server checks all contributing document grants again before releasing output. Previously delivered text, including an open browser tab, cannot be recalled. History stays in memory and only a previous user question can influence follow-up retrieval.
- Uploaded content never enters a path. The model client has fixed local destinations and ignores environment proxies. System access logs are disabled by the supplied launch commands. Structured request logs include an opaque trace ID, route name, timing and status. Chat completion logs use the same ID. Avoid launching with default access logs, which can include filenames.
- Current gaps include HTTPS, distributed admission control, abuse resistance, protected audit retention, grant target tracking, encrypted storage, session management, independent parser containment and guaranteed removal from replicas and retained backups. Use an isolated host. Network services still need a security review.
- The database contains original PDFs and readable passages. Backups and old indexes need the same controls. There is no automatic migration, secure physical erase guarantee or restore-time revocation journal. Stop processing before cutover. Reconcile ownership, tombstones and grants in isolation. Roll back only to compatible secured code and retain new writes.

## Retrieval and evaluation

### Document questions and upload progress

Folio now recognizes conversational topic requests and explicit overview requests separately. Previously, a question such as “tell me about Helios” required matching the word “about” as well as the subject. Both ranking and quote checking now use the same topic interpretation. The regular evidence coverage rule remains at 75% rounded up and the comparison rule still requires two documents and full combined term coverage.

For a generic overview, the service collects only authorized ready passages in scope, ranks candidate sentences within each document by repeated content terms and length, and keeps representative verbatim excerpts from distinct chunks. These excerpts go through source ID, substring, instruction-pattern and grant checks. This path needs neither a model nor a similarity threshold. Ambiguous or incomplete selections abstain. The upload banner uses the job's document ID and the same polled state as the library.

Regression verification used temporary synthetic documents. Both the topic and overview cases failed before the fix. Afterward, 14 SQLite tests passed and 13 PostgreSQL tests passed with the SQLite-specific drill skipped. The PostgreSQL restore verified 16 passages and vectors. Edge verified the selected ID in the streaming request, the transition to Ready, page citations, scoped abstention and a comparison across two documents. The lexical benchmark still returned all required citations for 20 of 35 answerable held-out questions. Natural language coverage remains limited.

Retrieval scores words by frequency and document rarity. Hybrid mode adds normalized MiniLM vectors, using pgvector distance for PostgreSQL and exact dot products for SQLite. Reciprocal rank fusion and a deterministic coverage and similarity reranker promote distinct documents. The implementation reads eligible passages for each query. Cost grows with corpus size. Character chunks can exceed model token limits. A trained reranker, approximate index and retrieval by section remain experiments.

[Run 1](evaluation.json) and [follow-up](evaluation-followup.json) use the [versioned synthetic fixture](../backend/eval_v1.json) and [generator](../backend/evaluate.py). Fifteen families produce 90 pages and 120 questions with 40 held out by family. Five held-out questions lack an answer. Rank and validation timings exclude model loading, embedding, database I/O and generation. Exact quotes measure provenance. They cannot establish whether a claim answers the question.

| Held-out ranking method | Recall@5 | MRR@10 | Correct citations in first run |
|---|---:|---:|---:|
| Keyword | 1.000 | 0.798 | 25/100 |
| MiniLM | 1.000 | 0.943 | 25/66 |
| Fusion | 1.000 | 0.986 | 25/100 |
| Reranked | 1.000 | 1.000 | 25/100 |

The first run exposed unrelated evidence that shared topic words. The stricter rule increased labeled citation precision to 25/25 on the repeated reranked set. Verbatim grounding was 25/25. Correct abstention was 5/5, but only 20/35 answerable cases returned all required citations. The follow-up reused inspected cases and includes templated English examples. It is diagnostic. The later two-name comparison adjustment has a separate regression test. Keep release evaluation open until new held-out data, manual review, realistic access cases, table extraction, broader abstention checks and a measured reranker gain are available. This evaluation does not score Llama answer quality.

## Operational evidence

[Original load run](load.json) and [four-slot run](load-followup.json) used 100 requests per concurrency level against an in-process authenticated SQLite API with 100 synthetic documents and 10,000 short passages. One request warmed the service. The original three-slot configuration returned 97 busy responses at four clients. Increasing the cap to four resulted in 100/100 successes in each run with p95 of 784 ms for one client and 3,711 ms for four. Measurements include application dispatch and response validation. No simultaneous upload, production network, model or long PDF was included. The first four-client percentile had only three successes and should be disregarded.

The [browser check](../frontend/demo.mjs) uses a real local server with one delayed chat request. It exercises sign-in, upload while chat is pending, separate notifications, evidence navigation, library deletion, tenant activity and sign-out. It checks horizontal overflow and Send placement at 375 and 320 px. [Desktop](workspace.png) · [Evidence](evidence.png) · [Mobile](mobile.png). Screen reader testing and a full accessibility review are outstanding.

## Execution record

- Reconciled the feature branch by fast-forwarding from the audit to e2bdf6d. The P0 branch remains at that checkpoint. The local backend checkpoint is 81a6f20, the UI is 85be3b8 and the expanded test and evaluation checkpoint is fa6991a.
- SQLite passed 11 tests. PostgreSQL with pgvector passed 10 with the SQLite copy drill skipped there. The separate PostgreSQL drill created a temporary database, restored an archive, compared all 11 passages and vectors to the originals and checked for zero restored sessions. Synthetic recovery does not demonstrate the proposed RPO or RTO.
- One PostgreSQL run under load returned 409 when retrying a failed job. The old code classified all parser faults as unsupported PDFs. The parser now signals permanent data errors separately. A forced timeout test verified retry and successful publication.
- Automated tests substitute a fast test-only password hash in API fixtures. The real browser run uses salted scrypt and fresh random credentials. Edge passed the complete workflow twice. Frontend lint, TypeScript build, full npm audit and runtime npm audit passed. The environment audit flagged pip itself and passed after an isolated upgrade. No advisory scan guarantees absence of defects.
- The original Docker engine was stopped. After starting Docker Desktop, Compose built and served the static app and the readiness probe returned database OK. The final image passed the 21-wheel hash check, pip check and a synthetic sign-in, PDF parsing and retrieval exercise inside the non-root container. Deployment targets Linux amd64. The development and optional semantic environments still resolve transitive packages independently.
- Local Ollama timed out twice at 60 seconds. With two threads, a 2,048-token context, at most three candidate passages and a 110-second read timeout, the application selected the 47-day Helios sentence and its correct source ID in one synthetic check. Longer passages may be truncated and local memory pressure remains a risk. MiniLM returned 384 dimensions and ran the 120-case retrieval benchmark separately. The combined live-model stack was not load tested.
- No external CI or release was triggered. The workflow tests a disposable Compose deployment on a CI runner. Artifact promotion, an approved shared target and an independently reviewed rollback remain open.

## Gate tracking

| Checklist | Evidence and remaining work |
|---|---|
| P0.1 | npm full and runtime audits, backend environment audit, lint, build, API and browser checks. Hosted workflow, optional model environment lock, secret scanning, OpenAPI snapshots and clean-machine proof remain open. |
| P0.2 | Atomic publication, deletion, malformed files, collision, timeout retry, authorization and citation failures exercised. Crash injection at each write boundary, OS sandbox, transport fuzzing and hard cancellation remain open. |
| P1 | Two database paths, account roles, read grants, tenant denial, deletion during embedding, stale access during generation. Group RLS, formal migration rehearsal, external IdP and retention sign-off remain open. |
| P2 | Hybrid path, quote checks, cross-document test, benchmark and UI. Human grounding review, persistent permission-aware threads, quality and accessibility targets remain open. |
| P3 | CI definition, pinned Docker base images, local health, traces, load and isolated recovery exercises. Hosted CI, signed promotion, production monitoring, reviewed rollback, current revocations and recovery objectives remain open. |
| P4 | Optional read-only API, permission and injection tests. No autonomous write execution. Approval service, broader adversarial tests and release sign-off remain open. |
