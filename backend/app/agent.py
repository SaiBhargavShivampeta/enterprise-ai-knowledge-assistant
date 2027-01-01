"""Read-only workflow. User text cannot add steps, change arguments or grant rights."""

import os
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.rag.generator import validate
from app.rag.retriever import rank
from app.store import allowed, audit, identity


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tool: Literal["search", "compare"]
    question: str = Field(min_length=1, max_length=500)
    ids: list[str] = Field(min_length=1, max_length=2)


def run(db, token, task, verify):
    if os.getenv("ENABLE_AGENT") != "1":
        raise HTTPException(404, "Workflow disabled")
    expected = 2 if task.tool == "compare" else 1
    if len(set(task.ids)) != expected or len(task.ids) != expected:
        raise HTTPException(422, "Select the required documents")
    deadline = time.monotonic() + 5
    evidence = []
    steps = []
    for key in task.ids:
        user = identity(db, token)
        where, args = allowed(user)
        with db.transaction() as q:
            if db.pg:
                q("SET LOCAL statement_timeout = '1500ms'")
            rows = [
                dict(r)
                for r in q(
                    f"""SELECT d.name,c.doc,c.ordinal,c.page,c.passage FROM docs d JOIN chunks c ON d.id=c.doc
                WHERE d.id=? AND d.state='ready' AND {where} ORDER BY c.ordinal LIMIT 500""",
                    (key, *args),
                )
            ]
            audit(
                q,
                user,
                "agent.search" if rows else "agent.denied",
                key if rows else "hidden",
            )
        if not rows:
            raise HTTPException(404, "Document unavailable")
        if time.monotonic() > deadline:
            raise HTTPException(504, "Read timed out")
        top = rank(rows, task.question, mode="lexical")[:1]
        if top:
            evidence.append(dict(top[0], source_id=f"S{len(evidence) + 1}"))
        steps.append("search")
    choices = [dict(id=s["source_id"], quote=s["preview"]) for s in evidence]
    answer, sources = validate(task.question, evidence, choices)
    if len(sources) != expected:
        answer, sources = validate(task.question, [], [])
    verify(db, token, evidence)
    if time.monotonic() > deadline:
        raise HTTPException(504, "Read timed out")
    return dict(answer=answer, sources=sources, steps=steps)
