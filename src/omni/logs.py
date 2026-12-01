import queue
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from omni.store import connect, transaction

Job = tuple[str, Callable[[sqlite3.Connection], Any], "queue.Queue[Any] | None"]


class Writer:
    def __init__(self, path_for: Callable[[str], Path]) -> None:
        self.path_for = path_for
        self.jobs: queue.Queue[Job | None] = queue.Queue()
        self.connections: dict[str, sqlite3.Connection] = {}
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self) -> None:
        while True:
            job = self.jobs.get()
            if job is None:
                for db in self.connections.values():
                    db.close()
                self.connections.clear()
                self.jobs.task_done()
                return
            env, work, reply = job
            try:
                db = self.connections.setdefault(env, connect(self.path_for(env)))
                with transaction(db):
                    result = work(db)
                if reply is not None:
                    reply.put(result)
            except Exception as error:
                if reply is not None:
                    reply.put(error)
            finally:
                self.jobs.task_done()

    def submit(self, env: str, work: Callable[[sqlite3.Connection], Any]) -> None:
        self.jobs.put((env, work, None))

    def call(self, env: str, work: Callable[[sqlite3.Connection], Any]) -> Any:
        reply: queue.Queue[Any] = queue.Queue()
        self.jobs.put((env, work, reply))
        result = reply.get()
        if isinstance(result, Exception):
            raise result
        return result

    def close(self) -> None:
        self.jobs.put(None)
        self.thread.join(timeout=30)
