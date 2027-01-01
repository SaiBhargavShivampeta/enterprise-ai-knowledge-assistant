"""Keep request phrasing out of the evidence terms used by both stages."""

import re

_TARGET = r"(?:(?:this|these|the|my|that|those) )?(?:(?:selected|uploaded) )?(?:documents?|pdfs?|files?|reports?|papers?|assignments?|texts?)"
_OVERVIEW = re.compile(
    rf"(?:what (?:is|are) {_TARGET} (?:about|mainly about)"
    rf"|what (?:does|do) {_TARGET} (?:cover|discuss|describe)"
    rf"|what (?:is|are) the (?:main (?:idea|points?|topic)|key takeaways) (?:of|from|in) {_TARGET}"
    rf"|(?:summari[sz]e|describe|explain|outline|tell me about) {_TARGET}"
    rf"|(?:give me |provide |show me )?(?:(?:an?|the) )?(?:(?:short|brief) )?(?:overview|summary|key points)(?: (?:of|for) {_TARGET})?"
    rf"|summari[sz]e(?: this| these| it)?)"
)
_TOPIC = re.compile(
    rf"(?:tell me about|what (?:can you tell me|do you know) about|"
    rf"what (?:does|do) {_TARGET} (?:say|mention|explain) about|"
    rf"what (?:is|are) said about|what (?:is|are)|who (?:is|are)|"
    rf"explain|describe|summari[sz]e|give me (?:an overview|a summary) of|"
    rf"(?:provide|give me) (?:some )?(?:information|details) (?:about|on)) (.+)"
)


def interpret(question: str) -> tuple[bool, str]:
    text = " ".join(question.casefold().split()).strip(" .?!")
    text = re.sub(r"^what['’]s ", "what is ", text)
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?", "", text)
    if _OVERVIEW.fullmatch(text):
        return True, ""
    retention = re.fullmatch(r"how long (?:is|are) (.+) (?:kept|retained)", text)
    if retention:
        return False, retention[1] + " retention"
    activity = re.fullmatch(r"what does (.+) do", text)
    match = activity or _TOPIC.fullmatch(text)
    return False, match[1] if match else text
