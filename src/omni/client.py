import json
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import psutil

SESSION = uuid.uuid4().hex


def alive(path: Path) -> bool:
    try:
        pid = int(json.loads(path.read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError):
        return False
    return bool(psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE)


def spawn_daemon() -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    command = [sys.executable, "-m", "omni.cli", "daemon"]
    options: dict[str, Any] = {"start_new_session": sys.platform != "win32", "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        subprocess.Popen(command, creationflags=flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), **options)
    except OSError:
        subprocess.Popen(command, creationflags=flags, **options)


def daemon_state(home: Path, start: bool = True) -> dict[str, Any]:
    path = home / "daemon.json"
    if path.exists() and not alive(path):
        path.unlink(missing_ok=True)
    if not path.exists() and start:
        spawn_daemon()
        deadline = time.time() + 60
        while not path.exists() and time.time() < deadline:
            time.sleep(0.1)
    state: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return state


def call_daemon(home: Path, route: str, payload: dict[str, Any], timeout: float = 120) -> dict[str, Any]:
    state = daemon_state(home)
    request = urllib.request.Request(f"http://127.0.0.1:{state['port']}{route}", data=json.dumps(payload).encode("utf-8"),
                                     headers={"X-Omni-Token": state["token"], "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body: dict[str, Any] = json.loads(response.read())
        return body


def tool_text(name: str, body: dict[str, Any]) -> str:
    result = body.get("result")
    if name == "omni_brief" and isinstance(result, dict) and isinstance(result.get("brief"), str):
        return str(result["brief"])
    return json.dumps(body, separators=(",", ":"), default=str)
