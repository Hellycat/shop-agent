"""Поиск по документам магазина (RAG)."""
import math
import os
from functools import lru_cache

from openai import OpenAIError

from agent.llm import BASE_URL, connect

SHOP_FILES = ("courses.md", "rules.md")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")
client = connect(os.environ.get("EMBED_BASE_URL", BASE_URL), timeout=60)


def split(text):
    """Делим документ по заголовкам «##»: один раздел — один фрагмент."""
    parts = text.split("\n## ")[1:]
    return [(part.split("\n", 1)[0].strip(), "## " + part.strip()) for part in parts]


def embed(texts):
    vectors = [item.embedding for item in client.embeddings.create(model=EMBED_MODEL, input=texts).data]
    return [[x / math.sqrt(sum(y * y for y in v)) for x in v] for v in vectors]  # нормируем, чтобы косинус считать как произведение


@lru_cache(maxsize=1)
def index(folder):
    """Векторы всех разделов. Считаются один раз, при первом поиске."""
    chunks = [{"file": name, "section": title, "text": body}
              for name in SHOP_FILES for title, body in split((folder / name).read_text(encoding="utf-8"))]
    return chunks, embed([chunk["text"] for chunk in chunks])


def search(query, folder, top=5):
    try:
        chunks, vectors = index(folder)
        [q] = embed([query])
    except OpenAIError as error:
        raise ValueError(f"поиск недоступен: {error}") from error
    scores = [sum(a * b for a, b in zip(q, v)) for v in vectors]
    best = sorted(range(len(chunks)), key=lambda i: -scores[i])[:top]
    return [{**chunks[i], "score": round(scores[i], 3)} for i in best]
