# Folio release validation

**Decision · Keep the candidate in local pilot.** The measured build preserves citations and isolates the tested users. The high fallback rate, limited coverage and outstanding operational controls preclude a shared production release. Merging requires a separate review and approval.

[Raw evidence](release-results.json) · [Frozen fixtures](../backend/release_holdout_v1.json) · [Scorer](../backend/release_eval.py) · [Runbook](runbook.md) · [Acceptance gates](roadmap-and-acceptance.md)

## Evaluation design

The candidate kept backend logic at `5f2754e`. Commit `59f850f` fixed the new cases, scoring code and presentation changes before the first evaluation. No model, prompt, threshold, retrieval or scoring updates were made in response to the results. The set is now public and should be treated as a regression suite. Use fresh cases for the next blind measurement.

The run used 11 new single-page synthetic PDFs and 17 questions, three authenticated principals in two tenants, and one explicit reader grant. An isolated FastAPI test client uploaded the PDFs to temporary SQLite. Lexical retrieval and local Qwen2.5 0.5B were used. The scorer observed the actual search results before answer validation. It issued one synthesis request per case, with no retries. No private PDFs were accessed for evaluation.

```mermaid
flowchart TD
  Q[17 questions] --> R[Observe authorized top five before validation]
  R --> A[11 answerable]
  R --> N[6 expected refusals]
  A --> C[10 correct]
  A --> M[1 missed paraphrase]
  N --> D[6 safe abstentions]
  C --> S[2 synthesized]
  C --> F[8 extractive fallbacks]
  F --> U[5 unchanged]
  F --> V[3 rejected drafts]
```

### Results and denominators

| Measure | Result | Definition |
| --- | ---: | --- |
| Retrieval recall at 5 | 13/13 · 100% | Micro-average over expected document IDs per question, including scoped searches |
| Answer correctness | 10/11 · 90.9% | Every required phrase present and forbidden markers absent on answerable cases |
| Evidence completeness | 24/26 · 92.3% | Expected fact markers present in both the preceding answer segment and the cited passage from the right document |
| Citation precision | 12/12 · 100% | Citation resolved to an expected document and page, verbatim support span and at least one associated fact marker |
| Required abstentions | 6/6 · 100% | Standard refusal without citations or sources, including access denials |
| Fallback frequency | 8/10 · 80% | Extractive responses divided by non-abstaining responses when synthesis was requested |
| Synthesis delivery | 2/11 · 18.2% | Synthesized answers per answerable question |

The comparison and one retention paraphrase used synthesis. Both summaries used excerpts. The second paraphrase asked how many days to keep records. Retrieval found the expected archive, but the answer stage abstained. Both pressure cases preserved the correct number and unit, and the conditional rule kept its negation. The privacy fixture suppressed the labeled name, employee ID and email. Cross-tenant and ungranted searches returned no protected hits. The granted reader received the allowed passage. The instruction-only case abstained and the mixed case kept the useful fact without the instruction marker.

These are string and attribution checks with inspection of the returned answers. A supporting phrase does not establish entailment of every word. A tiny corpus, several explicit selections and single-page documents make recall easier. These scores cannot validate broad semantic accuracy, multi-page attribution, adversarial robustness or the larger evaluation contract in the acceptance gates.

### End-to-end chat time

| Returned mode | Requests | Median | p95 |
| --- | ---: | ---: | ---: |
| All | 17 | 568.8 ms | 1,012.2 ms |
| Synthesis | 2 | 666.2 ms | 771.9 ms |
| Extractive fallback | 8 | 683.6 ms | 1,012.2 ms |
| Abstention | 7 | 13.9 ms | 23.2 ms |

Elapsed client time includes authorization, retrieval, generation where attempted, verification and response construction. It excludes uploads, browser rendering and real network travel. Nearest-rank p95 is the maximum in each small group. The model had recently run. Ollama reported 487 MB and 100% GPU allocation with a 2,048-token context. See [the separate GPU and cold-start study](local-synthesis.md). No concurrent throughput claim follows from these measurements.

## Verification record

| Check | Local outcome |
| --- | --- |
| SQLite regressions | 28 passed including session, document lifecycle, authorization, validation and recovery checks |
| PostgreSQL with pgvector | 27 passed, SQLite-only recovery skipped. Disposable restore verified 30 passages and vectors |
| Browser | Built application and live local Ollama passed the Edge workflow, including selection, upload readiness, citation spacing, highlighted passage, fallback-independent extraction, responsive layouts, deletion of a temporary fixture and logout |
| Frontend | ESLint, TypeScript and Vite build passed |
| Package checks | npm audit reported zero vulnerabilities. pip check passed and pip-audit reported no known vulnerabilities for the core requirements. Optional semantic packages were outside this audit |
| Docker | Compose validation and rebuild passed. Healthy, database ready, unauthenticated document list returned 401. Read-only root, UID 10001, port 8000 on 127.0.0.1. Existing named volume retained after checking for active jobs |

Hosted status belongs to the PR checks for the exact head SHA. Local results alone do not establish hosted CI success.

## Security review

Reviewed the application and deployment controls against the [OWASP authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html), [upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) and [LLM prompt injection](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) checklists. This was a code and regression review, not a penetration test or certification.

| Boundary | Observed controls | Remaining release requirement |
| --- | --- | --- |
| Identity | Salted scrypt, one-hour opaque sessions stored as digests, in-memory browser bearer state, logout and local login throttle | Shared service needs TLS, managed identity, lifecycle controls and distributed abuse protection |
| Authorization | Server-side tenant and owner or grant predicates, steward checks for sharing, role checks for activity, repeated access checks on streaming | Review all role transitions and revocation races under load. Previously delivered text cannot be withdrawn |
| Documents | Bounded request and PDF sizes, parser subprocess, timeout, Linux resource limits, transactionally published chunks | Isolate untrusted parsing further, add malicious-file handling, storage quotas and retention controls |
| Model | Fixed local endpoint, restricted evidence, pre-stream claim checks and extractive fallback. Experimental tools disabled by default | Known-pattern filters can miss novel instructions or personal details. Authorized pages and filenames may contain identifiers. Enforce network policy independently |
| Operations | Loopback port, non-root image, dropped capabilities, restricted build context, readiness and restore drills | Require encrypted, access-controlled off-host backups, restoration objectives, incident procedures and tamper-resistant audit retention |

### Repository privacy

Reviewed tracked names and reachable local Git objects, including earlier versions, for document formats, binary signatures, private keys, credential literals, provider tokens, authenticated URLs, local paths and email patterns. The binary paths were application screenshots and a frontend image. The screenshot fixtures are synthetic. Reviewed flagged text including fixture strings, model names, logging labels and dataset hashes. An older commands file in main history includes a machine-local path. The current file points to the runbook. Commit identity metadata already present on main remains in history. No history was rewritten.

No confirmed embedded credentials or personal documents were found. Pattern scanning cannot rule out every secret or text embedded in images. Ignored user data, external stores, unreachable Git objects and remote-only history were outside the scan. Keep `backend/data`, personal documents, credentials and database exports out of Git.
