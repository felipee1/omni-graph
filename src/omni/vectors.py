import hashlib
import sqlite3

import numpy as np
from numpy.typing import NDArray

from omni.store import epoch


class VectorIndex:
    def __init__(self, db: sqlite3.Connection, model_id: str) -> None:
        self.db, self.model_id = db, model_id
        self.epoch = -1
        self.rids: NDArray[np.int64] = np.zeros(0, dtype=np.int64)
        self.matrix: NDArray[np.float32] = np.zeros((0, 0), dtype=np.float32)
        self.builds = 0

    def refresh(self) -> None:
        current = epoch(self.db)
        if current == self.epoch:
            return
        count, dim = self.db.execute("SELECT COUNT(*), MAX(dim) FROM chunk_vectors WHERE model_id = ?", (self.model_id,)).fetchone()
        self.rids = np.zeros(count, dtype=np.int64)
        self.matrix = np.zeros((count, dim or 0), dtype=np.float32)
        cursor = self.db.execute("SELECT chunk_rid, vec FROM chunk_vectors WHERE model_id = ? ORDER BY chunk_rid", (self.model_id,))
        for index, (rid, vec) in enumerate(cursor):
            if index >= count:
                break
            self.rids[index] = rid
            self.matrix[index] = np.frombuffer(vec, dtype=np.float16)
        self.epoch = current
        self.builds += 1

    def search(self, query: NDArray[np.float32], limit: int) -> list[tuple[int, float]]:
        self.refresh()
        if not len(self.rids):
            return []
        scores = self.matrix @ query
        top = np.argpartition(-scores, min(limit, len(scores) - 1))[:limit]
        return [(int(self.rids[i]), float(scores[i])) for i in top[np.argsort(-scores[top])]]

    def checksum(self) -> str:
        self.refresh()
        return hashlib.sha256(self.rids.tobytes() + self.matrix.astype(np.float16).tobytes()).hexdigest()


def stored_checksum(db: sqlite3.Connection, model_id: str) -> str:
    rows = db.execute("SELECT chunk_rid, vec FROM chunk_vectors WHERE model_id = ? ORDER BY chunk_rid", (model_id,)).fetchall()
    rids = np.array([r[0] for r in rows], dtype=np.int64)
    return hashlib.sha256(rids.tobytes() + b"".join(r[1] for r in rows)).hexdigest()
