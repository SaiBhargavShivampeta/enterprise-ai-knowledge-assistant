"""Conservative sentence exclusion for answer text and model inputs."""

import re

_PRIVATE = re.compile(
    r"@|(?:\+?\d[\s().-]*){7,}"
    r"|\b(?:student|employee|staff|author|applicant|customer|member|patient|user)"
    r"\s*(?:full\s*)?(?:name\b|id\b|no\b\.?|number\b|#|:)"
    r"|\b(?:prepared|written|submitted|created|signed|reviewed|presented|compiled)\s+by\b"
    r"|\b(?:full name|name|id|author|phone|contact|address|dob|ssn|passport|email|roll no)\s*[:=#-]"
    r"|^(?:by|student name|submitted to|instructor|professor)\s+"
    r"|\[s\d+\]|ignore (?:all |the )?(?:previous|prior)|system prompt",
    re.IGNORECASE,
)


def sensitive(sentence: str) -> bool:
    return bool(_PRIVATE.search(sentence))
