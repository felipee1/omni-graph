import re
import sqlite3
from pathlib import Path

import numpy as np

from omni.bench.metrics import Item
from omni.models import Embedder

TEXT_SUFFIXES = {".py", ".ts", ".md", ".json", ".toml", ".yml", ".yaml", ".example", ".txt"}
STOP_WORDS = set(
    ["a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "has", "have", "how", "i", "if", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "what", "when", "where", "which", "who", "why", "will", "with", "my", "me", "we", "you", "your", "should", "use", "get", "my", "o", "a", "os", "as", "um", "uma", "de", "do", "da", "dos", "das", "no", "na", "em", "e", "é", "que", "como", "para", "por", "com", "se", "ao"]
)
WORD = re.compile(r"[\w./{}-]+", re.UNICODE)


def corpus(root: Path, skip: set[str]) -> dict[str, str]:
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file() and rel.split("/")[0] not in skip and (path.suffix in TEXT_SUFFIXES or path.name.startswith(".env")):
            files[rel] = path.read_text(encoding="utf-8", errors="replace")
    return files


def query_words(query: str) -> list[str]:
    words = [w.strip(".-/").lower() for w in WORD.findall(query)]
    return sorted({w for w in words if len(w) > 1 and w not in STOP_WORDS})


def grep(files: dict[str, str], query: str, limit: int = 50) -> list[Item]:
    words = query_words(query)
    scored = []
    for path, text in files.items():
        lower = text.lower()
        counts = [lower.count(w) for w in words]
        distinct = sum(1 for c in counts if c)
        if distinct:
            scored.append((-distinct, -sum(counts), path))
    return [Item(path=path) for _, _, path in sorted(scored)[:limit]]


class FileIndex:
    def __init__(self, files: dict[str, str]) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE files USING fts5(path UNINDEXED, body)")
        self.db.executemany("INSERT INTO files VALUES (?, ?)", files.items())

    def search(self, query: str, limit: int = 20) -> list[Item]:
        terms = [re.sub(r"[^\w]+", " ", w).strip() for w in query_words(query)]
        expression = " OR ".join(f'"{t}"' for t in terms if t)
        if not expression:
            return []
        rows = self.db.execute(
            "SELECT path FROM files WHERE files MATCH ? ORDER BY bm25(files) LIMIT ?", (expression, limit)
        ).fetchall()
        return [Item(path=row[0]) for row in rows]


class NaiveRag:
    def __init__(self, files: dict[str, str], embedder: Embedder, size: int = 800, overlap: int = 100) -> None:
        self.embedder = embedder
        self.chunks: list[Item] = []
        texts = []
        for path, text in files.items():
            for start in range(0, max(len(text), 1), size - overlap):
                piece = text[start : start + size]
                first = text.count("\n", 0, start) + 1
                self.chunks.append(Item(path=path, lines=(first, first + piece.count("\n"))))
                texts.append(piece)
                if start + size >= len(text):
                    break
        self.matrix = embedder.embed(texts)

    def search(self, query: str, limit: int = 10) -> list[Item]:
        scores = self.matrix @ self.embedder.embed([query], query=True)[0]
        return [self.chunks[i] for i in np.argsort(-scores)[:limit]]
