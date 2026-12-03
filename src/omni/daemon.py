import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout
from pydantic import ValidationError

from omni.envs import Service, ToolError
from omni.ingest import background
from omni.tools import dispatch


def state_path(home: Path) -> Path:
    return home / "daemon.json"


def answer(service: Service, request: dict[str, Any]) -> dict[str, Any]:
    try:
        arguments = dict(request.get("arguments", {})) | {"session_id": str(request.get("session", "local"))}
        return {"result": dispatch(service, str(request["tool"]), arguments)}
    except ToolError as error:
        return {"error": error.code, "message": error.message, "candidates": error.candidates}
    except ValidationError as error:
        return {"error": "invalid_arguments", "message": str(error)}


class Handler(BaseHTTPRequestHandler):
    server: "DaemonServer"

    def do_POST(self) -> None:
        if self.headers.get("X-Omni-Token") != self.server.token:
            self.send_error(403)
            return
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/shutdown":
            body: dict[str, Any] = {"result": "stopping"}
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        else:
            with self.server.lock:
                body = answer(self.server.service, request)
        data = json.dumps(body, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        return


class DaemonServer(ThreadingHTTPServer):
    def __init__(self, service: Service) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.service = service
        self.token = secrets.token_hex(16)
        self.lock = threading.Lock()

    def service_actions(self) -> None:
        self.service.release_idle()
        with self.lock:
            background(self.service)


def serve(home: Path) -> int:
    home.mkdir(parents=True, exist_ok=True)
    try:
        lock = FileLock(str(home / "daemon.lock"), timeout=0)
        lock.acquire()
    except Timeout:
        return 1
    server = DaemonServer(Service(home))
    state = {"port": server.server_address[1], "token": server.token, "pid": os.getpid()}
    temporary = state_path(home).with_suffix(".tmp")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    temporary.replace(state_path(home))
    try:
        server.serve_forever()
    finally:
        state_path(home).unlink(missing_ok=True)
        server.service.close()
        lock.release()
    return 0
