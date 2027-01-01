import math
import re

from app.rag.privacy import sensitive
from app.rag.query import interpret
from app.rag.retriever import words

NOT_FOUND_MESSAGE = "I couldn't find that information in the uploaded documents."


def select(question, sources):
    """Find exact evidence first, regardless of the requested answer mode."""
    if not sources:
        return []
    overview, topic = interpret(question)
    if overview:
        return [dict(id=s["source_id"], quote=s["excerpt"]) for s in sources]
    terms = set(words(topic))
    choices = []
    seen = set()
    for source in sources:
        sentences = re.split(r"(?<=[.!?])\s+", source["preview"])
        matches = [
            s
            for s in sentences
            if not sensitive(s) and terms and terms.issubset(words(s)) and len(s) >= 6
        ]
        quote = matches[0] if matches else source["preview"]
        key = (source.get("document_id"), quote)
        if key not in seen:
            seen.add(key)
            choices.append(dict(id=source["source_id"], quote=quote))
    return choices


def validate(question, sources, choices):
    evidence = {s["source_id"]: s for s in sources}
    seen = set()
    cited = []
    lines = []
    overview, topic = interpret(question)
    terms = set(words(topic))
    # Require distinctive terms together. A shared topic can occur in many
    # unrelated documents. Multiple subjects may span separate quotes.
    comparing = bool(re.search(r"\b(compare|versus|vs)\b", question, re.I))
    minimum = max(1, math.ceil(len(terms) * (0.5 if comparing else 0.75)))
    covered = set()
    for choice in choices[:5] if isinstance(choices, list) else []:
        if not isinstance(choice, dict):
            continue
        sid = choice.get("id")
        quote = choice.get("quote")
        if (
            not isinstance(sid, str)
            or sid not in evidence
            or sid in seen
            or not isinstance(quote, str)
        ):
            continue
        if (
            len(quote.strip()) < 6
            or sensitive(quote)
            or quote not in evidence[sid]["preview"]
        ):
            continue
        matched = terms.intersection(words(quote))
        if overview:
            if quote != evidence[sid].get("excerpt"):
                continue
        elif len(matched) < minimum:
            continue
        covered.update(matched)
        lines.append(f"“{quote}” [{sid}]")
        cited.append(dict(evidence[sid], preview=quote))
        seen.add(sid)
    if comparing and (len({s["document_id"] for s in cited}) < 2 or covered != terms):
        return NOT_FOUND_MESSAGE, []
    return "\n\n".join(lines) or NOT_FOUND_MESSAGE, cited
