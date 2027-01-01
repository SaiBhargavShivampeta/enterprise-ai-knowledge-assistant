import json
import math
import re
from collections import Counter

from app.rag.ingestion import MODEL, encode
from app.rag.privacy import sensitive
from app.rag.query import interpret
from app.store import allowed

STOP = set(
    "a an are as at be by do does for from have how i in is it me of on or that the this to what when where which who why with and compare please tell summarize document documents".split()
)


def words(text):
    return [t for t in re.findall(r"[\w-]+", text.casefold()) if t not in STOP]


def rank(rows, question, vector=None, mode="rerank"):
    terms = set(words(interpret(question)[1]))
    if not rows or not terms:
        return []
    tokens = [Counter(words(r["passage"])) for r in rows]
    freq = Counter(term for bag in tokens for term in bag if term in terms)
    lexical = [
        sum(
            math.log(1 + (len(rows) - freq[t] + 0.5) / (freq[t] + 0.5))
            * bag[t]
            * 2.2
            / (bag[t] + 1.2 * (0.25 + 0.75 * bag.total() / 80))
            for t in terms
            if t in bag
        )
        for bag in tokens
    ]
    dense = [
        r["similarity"]
        if r.get("similarity") is not None
        else sum(a * b for a, b in zip(vector, json.loads(r["embedding"]), strict=True))
        if vector is not None and r["embedding"]
        else -1
        for r in rows
    ]
    score = Counter()
    for scores, threshold in [(lexical, 0), (dense, 0.3)]:
        if (
            scores is dense
            and mode == "lexical"
            or scores is lexical
            and mode == "dense"
        ):
            continue
        for n, i in enumerate(
            sorted(range(len(rows)), key=scores.__getitem__, reverse=True)[:30], 1
        ):
            if scores[i] > threshold:
                score[i] += 1 / (60 + n)

    def quality(i):
        coverage = len(terms.intersection(tokens[i])) / len(terms)
        if mode == "rerank":
            return score[i] + 0.04 * coverage + 0.012 * max(0, dense[i])
        return score[i]

    ordered = sorted(score, key=quality, reverse=True)
    if mode == "rerank":
        seen = set()
        first = []
        for i in ordered:
            if rows[i]["doc"] not in seen and len(first) < 4:
                first.append(i)
                seen.add(rows[i]["doc"])
        ordered = first + [i for i in ordered if i not in first]
    return [
        dict(
            source_file=rows[i]["name"],
            document_id=rows[i]["doc"],
            page=rows[i]["page"],
            chunk_id=rows[i]["ordinal"],
            preview=rows[i]["passage"],
            rank_score=quality(i),
            score=2 - 2 * dense[i] if dense[i] >= -0.999 else None,
            source_id=f"S{n}",
        )
        for n, i in enumerate(ordered[:10], 1)
    ]


def overview_sources(rows, scope):
    """Choose representative sentences per authorized document, keeping provenance."""
    groups = {}
    for row in rows:
        groups.setdefault(row["doc"], []).append(row)
    # Never silently pick a different document or fill out a missing scope.
    if (scope and set(scope) != groups.keys()) or (not scope and len(groups) != 1):
        return []
    if len(groups) > 5:
        return []
    sources = []
    for key in dict.fromkeys(scope or groups):
        group = groups[key]
        frequencies = Counter()
        candidates = []
        for index, row in enumerate(group):
            chunks = re.split(r"(?<=[.!?])\s+", row["passage"])
            for i, sentence in enumerate(chunks):
                # Overlapping chunks can start or end midway through a sentence.
                if index and not i and row["page"] == group[index - 1]["page"]:
                    continue
                if len(row["passage"]) == 720 and not sentence.endswith(
                    (".", "?", "!")
                ):
                    continue
                tokens = set(words(sentence))
                if (
                    len(tokens) >= 2
                    and 6 <= len(sentence) <= 450
                    and not sensitive(sentence)
                ):
                    frequencies.update(tokens)
                    candidates.append((row, sentence, tokens))
        if not candidates:
            # Very short or unpunctuated documents can have no sentence boundaries.
            row = group[0]
            candidates = [(row, row["passage"], set(words(row["passage"])))]
        candidates.sort(
            key=lambda c: (
                -sum(frequencies[w] for w in c[2]) / math.sqrt(max(1, len(c[2])))
            )
        )
        used = set()
        for row, sentence, tokens in candidates:
            if row["ordinal"] in used or any(
                s["excerpt"] == sentence and s["document_id"] == key for s in sources
            ):
                continue
            if len(tokens) < 2:
                continue
            used.add(row["ordinal"])
            sources.append(
                dict(
                    source_file=row["name"],
                    document_id=key,
                    page=row["page"],
                    chunk_id=row["ordinal"],
                    preview=row["passage"],
                    excerpt=sentence,
                    score=None,
                    source_id=f"S{len(sources) + 1}",
                )
            )
            if len(used) >= min(3, 5 // len(groups)):
                break
    return sources


def search(db, user, request):
    where, args = allowed(user)
    scope = request.document_ids
    if scope:
        where += " AND d.id IN (" + ",".join("?" for _ in scope) + ")"
        args += tuple(scope)
    overview, topic = interpret(request.question)
    if overview:
        with db.transaction() as q:
            rows = q(
                f"""SELECT c.doc,c.ordinal,c.page,c.passage,d.name
                FROM chunks c JOIN docs d ON c.doc=d.id
                WHERE d.state='ready' AND {where} ORDER BY d.id,c.ordinal""",
                args,
            )
            return overview_sources(rows, scope)
    question = request.question
    if request.history and re.search(
        r"\b(it|its|their|that|those|they)\b", topic, re.I
    ):
        prior = next(
            (h.content for h in reversed(request.history) if h.role == "user"), ""
        )
        question = prior[-250:] + " " + question
    with db.transaction() as q:
        semantic = q(
            f"SELECT 1 FROM docs d WHERE d.state='ready' AND d.model=? AND {where} LIMIT 1",
            (MODEL, *args),
        ).fetchone()
    vector = encode([question])[0] if semantic else None
    projection = "c.embedding"
    if db.pg and vector is not None:
        projection = (
            "NULL AS embedding, 1-(c.embedding <=> CAST(? AS vector)) AS similarity"
        )
        args = (json.dumps(vector), *args)
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                f"""SELECT c.doc,c.ordinal,c.page,c.passage,d.name,d.model,
            {projection} FROM chunks c JOIN docs d ON c.doc=d.id
            WHERE d.state='ready' AND {where} ORDER BY d.id,c.ordinal""",
                args,
            )
        ]
    return rank(rows, question, vector)[:5]
