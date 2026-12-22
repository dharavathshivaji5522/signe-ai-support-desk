"""Tiny retrieval over the Markdown policy file.

Signe's policy is about a page long, so scoring sections by keyword overlap is fast,
free and explainable. Swap in a vector store (e.g. Qdrant) when the knowledge base
grows past a few dozen sections.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .. import config

STOPWORDS = {
    "a", "an", "the", "is", "are", "do", "does", "can", "i", "my", "me", "you", "your",
    "we", "our", "to", "of", "for", "in", "on", "and", "or", "it", "how", "what", "when",
    "if", "be", "with", "this", "that", "will", "any", "have", "has", "there",
}  # fmt: skip

SYNONYMS = {
    "return": "returns", "refund": "refunds", "money": "refunds", "cancel": "cancelled",
    "exchange": "exchanges", "swap": "exchanges", "size": "size", "fit": "size",
    "deliver": "delivery", "shipping": "delivery", "ship": "delivery", "days": "delivery",
    "long": "delivery", "arriv": "delivery", "dispatch": "delivery", "track": "delivery",
    "bulk": "bulk", "club": "bulk", "team": "bulk", "pay": "payment", "upi": "payment",
    "wash": "care", "fabric": "fabric", "cotton": "fabric", "gsm": "fabric",
    "damaged": "defective", "broken": "defective", "torn": "defective", "wrong": "defective",
    "timing": "hours", "contact": "contact", "whatsapp": "contact",
}  # fmt: skip


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = set()
    for w in words:
        if w in STOPWORDS:
            continue
        out.add(w)
        for stem, canon in SYNONYMS.items():
            if w.startswith(stem):
                out.add(canon)
    return out


@lru_cache(maxsize=4)
def _sections(path: str) -> list[tuple[str, str]]:
    text = Path(path).read_text()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    parts = re.split(r"^## ", text, flags=re.MULTILINE)[1:]
    return [(p.split("\n", 1)[0].strip(), p.split("\n", 1)[1].strip()) for p in parts]


def search(question: str, k: int = 2) -> list[tuple[str, str]]:
    q = _tokens(question)
    scored = []
    for title, body in _sections(str(config.POLICY_PATH)):
        score = 2 * len(q & _tokens(title)) + len(q & _tokens(body))
        if title.lower().startswith("about"):
            score -= 1  # brand overview only wins when nothing specific matches
        if score:
            scored.append((score, title, body))
    scored.sort(key=lambda x: -x[0])
    return [(t, b) for _, t, b in scored[:k]]
