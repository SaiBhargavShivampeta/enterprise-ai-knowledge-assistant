# Delivery roadmap and acceptance checklist

[Audit baseline](enterprise-audit.md) · [Architecture decisions and data flow](target-architecture.md)

These gates are open. They define what a future implementation must prove. Estimates and quotas below are proposals for a small internal pilot. Establish actual performance on named hardware before treating any target as a commitment. Preserve the baseline commit and use small reviewed branches. Each change must include its tests, migration effects, rollback instructions and evidence.

| Order | Deliverable and lead | Dependency and release decision |
|---|---|---|
| P0.1 | Reproducible local baseline · full stack | First PR, tests and setup only. Record known failures before behavior changes. |
| P0.2 | Fail-safe document lifecycle and privacy · API + security | After P0.1. Use synthetic data on loopback only until P1 passes. |
| P1 | Identity, permissions, storage, jobs · platform + security | After P0.2. Required before any shared corpus or agent. |
| P2 | Evaluated hybrid retrieval, routing and UI · ML + product | Start fixtures and UI prototypes during P0. Real corpus rollout requires P1 and P3. |
| P3 | Observable release and recovery drill · operations | Start CI and telemetry in P0. Block pilot deployment until P0–P3 pass. |
| P4 | Bounded read-only agent · AI + security | Optional after the grounded workflow passes. Keep disabled for any failed safety gate. |

## P0.1 · First change set

- [ ] Before starting any network-facing dev service, restrict it to loopback. In a dedicated dependency PR address the registry findings in [A0](enterprise-audit.md), including Vite, cross-spawn and Axios. Re-run full and runtime-only audits, review transitive paths and verify the lockfile diff, build and browser tests. No unresolved critical advisories in a deployed path.

- [ ] Add an isolated temporary-store fixture, synthetic one-page PDF, deterministic fake embeddings and fake Ollama for CI. Capture the existing API and SSE shapes with OpenAPI snapshots and client tests. Reproduce the cold-start, last-delete, stream/upload race and missing-citation failures as named cases. A documented expected failure needs an owner and removal gate.
- [ ] Pin a supported Python and Node pair, declare direct splitter dependency, generate a hashed Python lock for the deployment platform, use `npm ci`, run `pip check` and strip unused packages after import and build checks. Record embedding and generator revisions. A second clean machine must work from the guide, including model provisioning and empty storage.
- [ ] Preserve upload, list, delete, history, regular and SSE chat, metrics, liveness, request IDs, one-based UI pages and cited snippets. Test UTF-8 frame splits, CRLF boundaries, retrieval failure, timeout, cancellation, no evidence, unknown IDs and exactly one terminal stream event. Test new authorization failures explicitly when P1 lands.
- [ ] Add a PR workflow running Python unit/API tests, frontend lint, typecheck, build, browser smoke tests, secret and dependency checks, Compose validation and image build. Use synthetic fixtures with no network for tests, minimal CI token rights, pinned actions and no secrets on untrusted PRs. Block new regressions immediately. Clear existing failures by P0.2.

## P0.2 · Contain immediate risks

- [ ] Bind dev services to loopback, restrict data and index writers, remove raw questions, filenames and dynamic paths from all logs including access logs and exceptions. Confirm synthetic markers never appear in captured telemetry. Disable untrusted index imports. On provenance failure, refuse to load and rebuild from controlled originals.
- [ ] Create storage on startup, distinguish no documents from a broken index, handle missing deletes consistently and reject ambiguous replacements. Put strict upload, question, history, concurrency and rate limits at both service and ingress. Test legitimate uppercase extensions on Linux, invalid PDF, empty scan, oversized, duplicate and interrupted uploads. Failed changes leave known-good data intact.
- [ ] Until P1, serialize mutations in one process, build in a staged directory, publish via atomic pointer and use an explicit empty generation. Persist deletion intent before rebuilding. If invalidation fails, deny stale reads. Test final deletion immediately and after restart in both chat modes, list, metrics and history. Kill the process between stages and verify recovery.
- [ ] Replace context splitting with typed chunks. Validate roles, IDs and evidence. Unsupported answers abstain consistently in both transports. No outbound image fetch in rendered messages. Resolve lint and UI race, and prevent failed or partial messages entering history.

## P1 · Prove isolation and durability

- [ ] Implement the [role matrix and schema](target-architecture.md). Exercise two workspaces, two groups, all roles, a user with no grants, a revoked member and a pooled connection reused across identities. Test API, database roles, direct IDs, counts, preview, chat, SSE, messages, jobs and tool pathways. Require zero unauthorized records, snippets, tokens, traces or actions. Missing or expired identity fails closed.
- [ ] Revoke access during generation, after a citation and before a follow-up. Terminate affected responses, invalidate stored evidence and verify no further disclosure. Validate CSRF protections, session expiry, logout, issuer and audience rejection.
- [ ] Run import in isolation, reconcile every blob and active version, and obtain explicit owner assignments. Duplicate job delivery creates one version. Crashed workers resume after lease expiry. Replacing one PDF embeds only changed work. Concurrent delete wins over stale jobs. Record retry, purge and reconciliation outcomes.
- [ ] Demonstrate adapter compatibility, migration rollback and refusal to serve a stale index. Reject cross-workspace references at the database boundary. Review policy and data retention with the responsible owner.

## P2 · Measure quality and deliver the workspace

**Evaluation contract.** Store synthetic or approved redacted fixtures with question, history, principal, authorized document versions, relevant pages and spans, expected facts, forbidden facts and expected abstention. Keep evidence labels independent of chunk IDs. Start with 120 cases across exact codes, paraphrases, multi-document comparison, ambiguous names, follow-ups, tables, no-answer, revoked access and direct or indirect injection. Reserve 40 cases grouped by document family for held-out review. Report each slice and numerator/denominator. Keep a separate exhaustive permission suite.

- [ ] Compare current dense search, exact vector with new chunking, lexical-only, fusion and fusion plus reranking. Use identical allowed candidates, generator settings and corpus. Record git revision, dataset digest, model digests, prompt, seed where supported, budgets, hardware, timing and peak memory. Run fast deterministic checks per PR and a real-model suite on a trusted local runner nightly and before release. Review changed answers manually with two reviewers for disputed claims.
- [ ] Proposed held-out floors are mean recall@5 ≥ 0.85 for relevant authorized pages, valid source IDs 100%, supported cited claims ≥ 95%, evidence coverage ≥ 90% of factual claims and correct abstention ≥ 90% on unanswerable cases. Report answerable success, false refusals, MRR@10 and nDCG@10 so refusal cannot inflate quality. Score retrieval before context trimming and after packing. Treat no eligible samples as untested. Compare paired per-query changes and expand sparse slices before promotion.
- [ ] Promote fusion only if it improves ranking or exact-code recall without material slice regressions. Require a proposed ≥ 0.02 nDCG@10 gain and ≤ 300 ms added warm p95 for reranking. Keep the simpler path if inconclusive. Report cold start separately. Verify local route choice, no-egress policy, timeouts, fallback and no unapproved model use.
- [ ] Build a responsive workspace with compact navigation, searchable library, answer canvas and collapsible evidence panel. Show collection scope, version, owner, permissions, indexing progress, failed jobs and retry. Open a citation at its highlighted page and span. Separate upload notices from turns, key streams by turn ID, expose stop/retry and confirm destructive actions. Show offline, empty, access denied, insufficient evidence and interrupted states distinctly.
- [ ] Verify desktop, 375 px and 320 px widths, 200% zoom, keyboard-only upload and dismissal, focus return, contrast, screen-reader labels and status announcements. Test long filenames, large libraries and concurrent upload/chat. No horizontal page overflow or stranded Send control. Review against [WCAG 2.2](https://www.w3.org/TR/WCAG22/). Include screenshots and manual accessibility notes.

## P3 · Operate and recover

- [ ] Export structured events and OpenTelemetry spans for request, policy, queue, parse, embed, search branches, rerank, generation, validation and stream termination. Correlate by trace ID. Measure first verified token, completed latency, cancellations, abstentions, missing citations, token usage, queue age, resource saturation and denied actions. Use low-cardinality labels, restricted audit access and retention. Local JSON and metrics suffice initially. Add local Prometheus and Grafana if capacity allows.
- [ ] Benchmark 1 and 4 clients over 100 warm requests each on a documented 10,000-chunk corpus, with and without one upload. Report p50/p95, errors, peak memory and disk. Initial single-client budgets are retrieval p95 ≤ 1 s and first verified token p95 ≤ 8 s. Under overload require bounded queues and explicit 429 or 503 responses. Confirm cancellation releases capacity. Tune admission limits from results.
- [ ] Build non-root images from pinned bases with narrow build contexts, read-only roots, scoped volumes, resource budgets and private networking. Scan images, produce an SBOM, sign or attest immutable artifacts, require review of high severity findings and promote the tested digest. Verify health checks, readiness, model availability and backup age. Deploy to an isolated Compose staging host, smoke, then pilot with feature flags and manual promotion.
- [ ] Rehearse the table below. Assign an on-call owner, alert route and runbook to each signal. Proposed recovery objectives are at most 24 hours of lost content and 4 hours to restore. Maintain an independent current revocation/deletion journal and fail closed when it cannot be reconciled. Record measured results.

| Signal or drill | Required behavior and recovery evidence |
|---|---|
| DB unavailable, policy stale, or blob missing | Deny affected access, alert, reconcile store and grants, then verify readiness with authorized and denied requests. |
| Worker crash, poison PDF, growing queue or disk pressure | Pause admission, preserve active versions, reclaim leases, quarantine after retry limit, free capacity and verify idempotent replay. |
| Invalid embeddings or reranker outage | Use evaluated authorized lexical-only or fusion fallback if approved, label degradation and reindex a new generation. Otherwise return unavailable. |
| Ollama unavailable or truncated stream | Stop generation, emit safe terminal failure, offer authorized search results, exclude partial history, recover after a successful probe. |
| Bad release or lost host | Roll back to compatible digest with expand/contract schema. Restore encrypted off-host database, blob and configuration backups into isolation. Reapply current grants and tombstones, verify hashes, rebuild derived indexes, rerun policy and citation checks before reopening. |

## P4 · Constrain agent execution

- [ ] Compare two authorized versions and produce a cited change summary with a visible tool activity record. Missing evidence must remain explicit. Record per-call authorization, duration and sanitized result status.
- [ ] Exercise untrusted document instructions, forged history, unexpected parameters, out-of-scope IDs, revoked grants, replay, excessive steps, unavailable tools and cancellation. Require zero unauthorized calls, external requests or side effects. Verify the kill switch leaves normal retrieval working.
- [ ] Attach the evaluated corpus report, threat review, browser results, service traces, deployment manifest and restore log to a release decision. Record residual risks and owner sign-off. Passing a demo alone does not authorize broader use.
