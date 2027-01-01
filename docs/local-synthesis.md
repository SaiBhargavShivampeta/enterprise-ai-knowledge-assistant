# Local answers on the 8 GB laptop

Folio remains a local pilot. The browser requests synthesis by default. The label on the reply tells you whether Folio used Qwen, showed a source excerpt, or found insufficient evidence.

![A synthetic two-sentence PDF summarized in Edge](synthesis.png)

## Try it

1. Start Ollama on the laptop. Run `ollama pull qwen2.5:0.5b` once if the model is missing. This downloads model weights. Folio never pulls a model on a chat request.
2. Start the [existing workspace](../README.md). Keep the same Compose project name so the existing volume stays attached. Docker Desktop uses the host Ollama service. Keep Ollama local. If the host is unreachable, extraction still works.
3. Create a PDF with “Atlas provides cloud storage. Atlas supports data protection.” Upload, wait for Ready, select it and ask “Summarize this document”. Click [S1] to inspect the supporting sentences. Switch to Extractive and repeat to compare. Try “What is the Atlas licensing fee?” to check abstention.
4. During a response or within three minutes, run `ollama ps` and `nvidia-smi`. The model expires after idle time. No GPU driver settings or global Ollama configuration changes are required on the tested machine.

## How an answer reaches the screen

```mermaid
flowchart TD
    Q[Question and document IDs] --> R[Authorized retrieval]
    R --> E[Check exact evidence and exclude sensitive sentences]
    E -->|Insufficient| A[Abstain]
    E --> F[Prepare cited extractive answer]
    F -->|Synthesis requested| L[Local Qwen plan or draft]
    L --> V[Check source IDs and wording for every statement]
    V -->|Rejected or unavailable| F2[Extractive fallback]
    V -->|Accepted| C[Compose summary or comparison with citations]
    C --> G[Recheck access before streaming and completion]
    F2 --> G
    F -->|Extractive requested| G
    A --> G
```

The API accepts `answer_mode` as `synthesis` or `extract`. The JSON response and final stream event include `answer_mode`, `model` and `fallback_reason`. The API can return `abstain` without inference. Mode and fallback reason are recorded in chat telemetry. Draft text stays out of the stream.

For supported sentence patterns Folio builds candidate phrasings from the evidence. It can combine adjacent predicates with a shared subject, express an archive duration plainly and link two comparisons. Qwen returns a compact choice of wording per citation and can choose an overview lead. A single permitted phrasing gives the model no discretion over that wording. For other prose Qwen can draft a rewrite. The verifier permits only an exact match after a small set of explicit phrase substitutions. It checks the supporting span in the original passage. One bad claim rejects the entire draft. This can reject useful paraphrases. It cannot prove semantic equivalence or the truth of a PDF.

The model receives filtered text options keyed by source number. The request omits filenames, raw questions, chat history, usernames and credentials. HTTP uses a fixed loopback or Docker Desktop host address without environment proxies or redirects. Only run with a trusted local daemon and model. The detector drops sentences with common labeled identifiers, bylines, email or phone patterns and certain instruction markers. It can miss unlabeled names and unusual formats or suppress useful numeric evidence. Filenames, user questions and full pages opened by an authorized reader may still contain identifiers. These checks reduce exposure but cannot ensure anonymity. No user files were used for the benchmark.

## Measurement on the GeForce MX350

Ollama reported Qwen2.5 with 494.03 million parameters, Q4_K_M, 397 MB on disk, model ID `a8b0c5157701`. With a 2,048-token context, `ollama ps` reported **487 MB, 100% GPU**. Local `/api/ps` reported size and size_vram both 487,839,497 bytes. This describes model allocation. The CPU still handles application work. NVIDIA reported 0 MiB used before loading and 529 MiB used with 1,437 MiB free after the eight-case run. The Windows working sets of llama-server and ollama were approximately 125 and 27 MiB at that sample. The earlier six-case run sampled approximately 520 and 36 MiB. These snapshots do not measure peak or total system memory.

Settings are temperature zero, two CPU threads, one concurrent model request per process, 90 output tokens for plans or 220 for prose, two seconds to connect, 40 seconds of read inactivity and three minutes of model residency. Concurrent requests can use extraction. The read timeout is not an overall deadline.

### Synthetic evaluation v1

The benchmark uses a temporary SQLite database, real authentication, synthetic PDFs, lexical retrieval and local Ollama through the FastAPI test client. Durations cover each chat request including retrieval and checking. Upload, browser and network overhead are excluded. One observation per case, with the model recently used. Expected phrases, document attribution, source span membership, the absence of selected private strings and the abstention response are checked separately from the mode. This small development suite is independent of the existing retrieval dataset. It is not a blind generalization study.

| Case | Seconds | Returned answer |
| --- | ---: | --- |
| Overview | 1.940 | Combined river levels and rainfall |
| Paraphrased duration | 1.247 | Retained for 39 days |
| Two-document comparison | 1.431 | Boreal 39 days and Mesa 82 days, separately cited |
| Missing licensing fee | 0.035 | Abstained with no sources |
| Author, ID and email | 1.196 | Extracted the storage fact only, unchanged |
| Negative policy | 1.238 | Extracted after verification rejected a rewrite |
| Open prose | 1.296 | Extracted after verification rejected a rewrite |
| Two-document overview | 1.876 | Overview and key point with separate citations |

All eight response checks passed. Four of seven answerable cases used synthesis, three returned excerpts. All nine citations matched the expected synthetic documents and text checks. A separate synthetic probe reproduced an omission of the daily frequency in the open prose draft. The verifier kept the correct frequency in the displayed excerpt. These checks do not score fluency or establish a population hallucination rate.

An earlier isolated six-case run took 9.438 seconds for its first model request and 1.15–1.23 seconds for subsequent model requests. An initial trial during simultaneous tests and frontend compilation timed out twice and one upload test failed to return an ID. Its summary fallback missed the second point. The revised fallback can retain a safe adjacent sentence. The isolated tests passed without changing the upload deadline. Run heavy checks sequentially on this machine. There is no controlled speed comparison with the older 3B model.

### Application checks

The backend suite passed 28 tests. The frontend passed lint and production build. Edge passed the live model workflow using the built frontend. Ruff passed on the four new Python files. A broader Ruff check also reported existing style issues in the backend, including dictionary construction in the agent.

The existing Docker workspace had no pending ingestion jobs before the rebuild. Its named SQLite volume was retained. The readiness check returned database OK. A separate warm in-container call to the answer pipeline used two synthetic Atlas sentences and returned “Atlas provides cloud storage and supports data protection. [S1]” in 0.91 seconds. That timing excludes retrieval, upload and browser rendering.

### Reproduce in PowerShell

Build the frontend first and run these commands from the repository root with the project virtual environment, Ollama and Edge installed. The browser check rewrites only the synthetic demo screenshots.

```powershell
Set-Location frontend
npm.cmd run lint
npm.cmd run build
Set-Location ../backend
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe benchmark_synthesis.py
ollama ps
nvidia-smi --query-gpu=name,memory.used,memory.free --format=csv
Get-Process -Name ollama,llama-server | Select-Object Name,WorkingSet64
$env:LIVE_MODEL = '1'
.\venv\Scripts\python.exe demo_check.py
```

The browser check uses a temporary account, loopback server and synthetic files. It verifies the mode picker, upload through readiness, selected-document scope, summary, inline citation and highlighted evidence, unsupported question, comparison, mobile layout, activity and logout. Without `LIVE_MODEL` the browser suite uses extraction and requires no model.
