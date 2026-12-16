"""Small RAG over your blogs. Move to pgvector when the content grows."""
import math
import os
import time

import data
import llm

MIN_SCORE = float(os.getenv("MIN_SCORE", "0.45"))  # tune with real questions
_index, _built = None, 0.0


def _chunks(text, size=900):
    block = ""
    for para in text.split("\n\n"):
        if block and len(block) + len(para) > size:
            yield block.strip()
            block = ""
        block += para + "\n\n"
    if block.strip():
        yield block.strip()


def _cos(a, b):
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def search_blogs(query, k=3):
    global _index, _built
    if _index is None or time.time() - _built > 3600:  # refresh hourly
        items = [{"title": a["title"], "url": a["url"], "text": c}
                 for a in data.load_articles() for c in _chunks(a["body"])]
        if items:
            for item, vec in zip(items, llm.embed([i["title"] + "\n" + i["text"] for i in items])):
                item["vec"] = vec
        _index, _built = items, time.time()
    if not _index:
        return []
    q = llm.embed([query])[0]
    scored = sorted(((_cos(q, i["vec"]), i) for i in _index), key=lambda s: s[0], reverse=True)
    return [{"title": i["title"], "url": i["url"], "text": i["text"]}
            for score, i in scored[:k] if score >= MIN_SCORE]
