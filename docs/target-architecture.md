# Target architecture for a local knowledge and agent platform

**Status** · Proposed against `bd0ca73`. See the [audit](enterprise-audit.md) for evidence and the [release gates](roadmap-and-acceptance.md) for sequencing. Assume one small internal pilot, English text PDFs, a single host and no approved external inference. Validate hardware capacity, identity provider, data classes and retention with the pilot owner before onboarding real data.

## Deployment and trust boundaries

Keep React, FastAPI, PDF ingestion and local Ollama. Split Python into modules with typed interfaces and a separate worker process. One repository, one backend image, two entry points. Start with one worker and one inference slot. Avoid a separate broker, vector service or Kubernetes until load measurements justify them.

```mermaid
flowchart LR
  B[React workspace] -->|HTTPS and SSE| G[Same-origin gateway]
  G --> A[FastAPI session and policy]
  A --> I[Existing OIDC provider or local Keycloak]
  A --> D[Document service]
  A --> Q[Answer service]
  A --> T[Tool broker]
  T -->|Authorized reads only| Q
  D --> P[(PostgreSQL + pgvector and full text)]
  D --> F[(Private file volume)]
  W[Ingestion worker] --> P
  W --> F
  W --> S[Isolated PDF parser]
  Q --> P
  Q --> M[Local embeddings and reranker]
  Q --> R[Local model router]
  R --> O[Ollama]
  W --> M
```

Only the gateway serves users. Serve the built frontend and relative `/api` from one origin, disable SSE buffering, set idle deadlines and propagate disconnects. Bind development ports to loopback. Keep the DB, models, telemetry and file volume private. Restrict egress, including model downloads during requests. Provision approved model revisions in a separate setup step. For a small host, serialize embedding and generation as needed and defer optional reranking, identity demo containers and dashboards when memory is tight. Track RAM, CPU, disk and cold start before sizing. No paid APIs or automatic external fallback.

## Identity and authorization

Use OIDC authorization code with S256 PKCE and server-managed sessions. Validate issuer, audience, signature, expiry, state and nonce. Use Secure, HttpOnly, SameSite cookies, CSRF checks on state changes, expiry, logout and revocation. Derive user, active workspace membership and groups server-side. Require a verified identity on all business routes. Minimize public liveness and restrict API docs, diagnostics and metrics. See [OWASP OAuth guidance](https://cheatsheetseries.owasp.org/cheatsheets/OAuth2_Cheat_Sheet.html).

| Workspace role | Maximum authority, still subject to resource checks |
|---|---|
| Reader | List, search, cite and preview granted active versions. Read own authorized conversations. |
| Contributor | Reader plus upload to permitted collections and replace or retire own documents with write grants. |
| Steward | Manage grants, versions, reindex and deletion for assigned collections. |
| Operator | Inspect redacted service health, jobs and recovery tools. No implicit document access. |

Apply **workspace membership AND role capability AND document grant AND lifecycle state** for each operation. Deny missing context, stale membership or ambiguous scope. Derive new document owner grants transactionally. Document grants target a user or group for read, write or manage. Treat a requested list of document IDs as a narrowing filter. Authorize before exposing counts, filenames, matches, previews, generated text, history or tool results. Use indistinguishable missing/forbidden responses for inaccessible IDs. No shared answer cache initially.

Use PostgreSQL row-level security on tenant and document tables including chunks, job views, messages and evidence. Use transaction-local verified principal settings and reset pooled connections. Separate migration owner, scoped API role, leased worker role and backup operator. Force RLS where appropriate and forbid app ownership, superuser and BYPASSRLS. Test policies directly with the real runtime roles. See [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) and [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).

## Authoritative state and ingestion

| Proposed records | Required properties |
|---|---|
| workspaces, memberships, groups, grants | Workspace-scoped IDs and foreign keys, unique subject/resource/action, policy revision and change audit |
| documents, versions | Opaque document ID, workspace, owner, collection, display name, sensitivity, active version, lifecycle, delete time. Immutable version stores digest, private blob key, bytes, pages, parser and splitter revisions. |
| chunks, embeddings | Unique version/page/ordinal with stable ID, text, offsets, language, token count, full-text vector with GIN index. Key vectors by chunk and embedding revision, enforce dimension per revision and matching query encoder. |
| jobs, audit_events | Idempotency key, expected document generation, state, lease, attempts, next run, sanitized failure code. Append-only actor, action, opaque resource, outcome and trace ID. |
| conversations, messages, evidence, tool_runs | Workspace and owner, completion status, model and prompt revisions, cited and contributing version IDs, approvals, expiry. Sensitive text obeys retention and access rules. |

1. Authenticate, authorize and stream to quarantine under a server-generated key. Bound bytes at gateway and application, check type and structure, cap pages, extracted text, CPU, memory and time. Parse in an unprivileged, network-disabled process with access to one input. Reject unsupported, encrypted or empty files with safe codes. Mark scans as needing OCR. See [OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html).
2. Finalize immutable local blob, then commit version and job together. Reconcile orphaned files and missing blobs. Enforce idempotency per workspace and request. A filename collision requires explicit version selection. Never overwrite by display name.
3. Claim queued work with a renewable lease. Extract per page, split by section and tokenizer limits, retain headings and offsets, deduplicate overlaps, batch embeddings and stage both indexes. Reuse model instances. Retry transient faults with bounded backoff, isolate permanent failures and support audited replay.
4. Validate counts, dimensions and checksums. Atomically switch the active version only if the expected generation is still current. Failed replacements leave the previous version active. Queries join to active versions only.
5. Delete or revoke in a transaction, increment the policy revision, invalidate pending jobs and cancel affected streams. Check permission again before dispatch, each release of buffered output and every reopen. Hide whole dependent turns when any contributing source becomes inaccessible. Already delivered content cannot be recalled. Purge obsolete chunks, vectors and blobs asynchronously under retention policy. Replay tombstones on restore.

## Retrieval and trusted output

Both chat routes call one answer service. Resolve a follow-up from bounded authorized turns, preserve original identifiers and explicit scope. Query lexical and vector branches over the same eligible rows and snapshot. Start with exact cosine search over authorized candidates and PostgreSQL full-text ranking plus exact identifier matches. PostgreSQL native text rank is distinct from BM25. Evaluate a local BM25 alternative only if the lexical baseline misses targets and it can enforce identical ACLs.

Start with 20 results per branch. Fuse by stable chunk ID using reciprocal rank fusion, summing `1 / (60 + rank)` over present branches. Deduplicate neighboring spans and cap repeated pages. Optionally rerank the top 12 with a pinned local cross-encoder, then pack 4–6 complementary chunks within the actual model token budget. Reserve space for instructions, history, question and output. Tune on development data. Compare approximate indexes against filtered exact recall before enabling them. See [pgvector hybrid search](https://github.com/pgvector/pgvector#hybrid-search) and the [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2).

Pass structured evidence records to the prompt renderer. Treat filenames, history, user content, documents and tool returns as untrusted data. Bind each citation to an allowed chunk/version, page and span. Require support for factual claims, verify quotations against spans and reject invalid IDs. Calibrate abstention on unrelated and ambiguous cases. On failed validation allow one bounded repair, then abstain. IDs alone cannot establish factual support. Evaluate support independently.

For streaming, buffer and check claim-sized units before emitting text, or buffer the full answer when required by policy. Recheck grants and abort on changes. Never expose unvalidated drafts, model internals or raw tool results. Disable remote Markdown images and automatic previews, allow only safe links and use a restrictive content security policy. See [OWASP prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html).

## Model and tool control

- Route by policy, data class, task, context capacity and available resources. A versioned registry records approved local model digest, license review, token limits, timeout and measured quality. Start with current Llama 3.2 for grounded answers. Skip inference without evidence. Enable another local model only after a comparative evaluation. Limit concurrency, queue length and per-user tokens. Enforce deadlines and a circuit breaker.
- Make the first agent workflow a scoped comparison of two selected policies. A bounded planner proposes typed calls to `search`, `read_passage` and `compare_versions`. The broker verifies membership, grants, tool allowlist and JSON schema per call, injects identity, caps results, disallows arbitrary URLs, file paths, shell and SQL, and audits decisions. Restrict to three calls, one retry within that budget and a wall-clock deadline. Return cited differences or explicitly missing evidence.
- Keep tools off by default. No ambient credentials or write tools in the pilot. Later side effects require a separate review, preview, explicit expiring approval bound to actor, action and arguments, permission recheck, idempotency and a kill switch. A model response cannot grant approval.

## Compatibility and migration

Keep both POST chat endpoints, existing timing fields, zero-based API page numbers, source previews and SSE `retrieval → token* → done | error` semantics. Preserve the not-found wording. Terminal errors can occur before retrieval. Add fields without reinterpreting the current distance score. Introduce versioned ID-based APIs for upload jobs, status, preview, grants and deletion. Retain filename routes as authorized adapters only for unambiguous matches. Legacy upload must wait for publication within a deadline or return an explicit non-success with job reference. Migrate the UI before retiring adapters.

Snapshot originals and record checksums. Freeze legacy writes during import, assign an owner and default-private workspace explicitly, quarantine unknown ownership, and rebuild from PDFs without loading legacy pickle. Reconcile versions, pages, checksums, permissions and representative citations. Compare both systems offline on the same allowed corpus. Cut over via flags after gates pass. Keep the old installation isolated and read-only for reconciliation. Once shared access begins, rollback must preserve policy enforcement, tombstones and new writes. Disable affected capabilities or use the last compatible secured release.
