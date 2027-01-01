"""Synthetic page retrieval evaluation. No training or model judge."""

import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

from app.rag import generator, ingestion, retriever

raw = Path("eval_v1.json").read_bytes()
spec = json.loads(raw)
rows = []
cases = []
for i, name in enumerate(spec["development"] + spec["heldout"]):
    for j, subject in enumerate(spec["subjects"]):
        key = f"{name}-{j}"
        passage = f"{name} policy {key} sets the {subject} at {10 + i + j} {spec['units'][j]}."
        rows.append(
            dict(
                doc=key,
                name=key + ".pdf",
                ordinal=0,
                page=0,
                passage=passage,
                embedding=None,
            )
        )
        q = [
            f"What is the {name} {subject}?",
            f"Find {key}",
            f"How much can I spend on trips at {name}?",
            f"When must {name} orders be shipped?",
            f"{name} {subject}",
            f"How long is the {name} {subject}?",
        ][j]
        cases.append((i, q, {key}))
    cases.append(
        (
            i,
            f"Compare {name} archive retention and payment window",
            {name + "-0", name + "-1"},
        )
    )
    cases.append((i, f"What is the {name} pet insurance deductible?", set()))
vectors = [None] * len(cases)
if "--semantic" in sys.argv:
    embeddings = ingestion.encode(
        [r["passage"] for r in rows] + [q for _, q, _ in cases]
    )
    for r, vec in zip(rows, embeddings):
        r["embedding"] = json.dumps(vec)
    vectors = embeddings[len(rows) :]
report = {
    "dataset_sha256": hashlib.sha256(raw).hexdigest(),
    "chunks": len(rows),
    "cases": len(cases),
}
for mode in ["lexical", "dense", "fusion", "rerank"] if vectors[0] else ["lexical"]:
    for split in ("development", "heldout"):
        elapsed = []
        recall = []
        rr = []
        correct = total = abstained = negative = answered = supported = 0
        for (i, q, gold), vec in zip(cases, vectors):
            if (i >= len(spec["development"])) != (split == "heldout"):
                continue
            start = time.perf_counter()
            results = retriever.rank(rows, q, vec, mode)
            selected = results[:5]
            choices = [dict(id=s["source_id"], quote=s["preview"]) for s in selected]
            answer, cited = generator.validate(q, selected, choices)
            elapsed.append((time.perf_counter() - start) * 1000)
            ids = [s["document_id"] for s in results]
            if gold:
                recall.append(len(gold.intersection(ids[:5])) / len(gold))
                rr.append(
                    next((1 / n for n, key in enumerate(ids, 1) if key in gold), 0)
                )
                answered += int(gold.issubset({s["document_id"] for s in cited}))
            else:
                negative += 1
                abstained += int(not cited)
            for s in cited:
                total += 1
                correct += int(s["document_id"] in gold)
                supported += int(
                    any(
                        r["doc"] == s["document_id"] and r["passage"] in answer
                        for r in rows
                    )
                )
        report[mode + "_" + split] = dict(
            recall5=statistics.mean(recall),
            mrr10=statistics.mean(rr),
            gold_citations=[correct, total],
            quote_grounding=[supported, total],
            abstention=[abstained, negative],
            all_gold_cited=[answered, len(rr)],
            p95_rank_validate_ms=round(
                sorted(elapsed)[int(0.95 * len(elapsed)) - 1], 3
            ),
        )
print(json.dumps(report, indent=2))
