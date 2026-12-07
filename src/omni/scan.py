import fnmatch
import hashlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from omni.extract.dispatch import is_indexed

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".mypy_cache", ".pytest_cache",
             ".ruff_cache", ".omni-graph", ".idea", ".vscode"}
MAX_BYTES = 1_000_000


@dataclass
class FileStat:
    rel: str
    size: int
    mtime: int


def ignore_patterns(root: Path) -> list[str]:
    patterns = []
    for name in (".gitignore", ".omniignore"):
        path = root / name
        if path.exists():
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            patterns += [p.strip() for p in lines if p.strip() and not p.startswith("#")]
    return patterns


def ignored(rel: str, is_dir: bool, patterns: list[str]) -> bool:
    name = rel.rsplit("/", 1)[-1]
    for pattern in patterns:
        if pattern.endswith("/") and not is_dir:
            continue
        clean = pattern.strip("/")
        if fnmatch.fnmatch(name, clean) or fnmatch.fnmatch(rel, clean) or fnmatch.fnmatch(rel, clean + "/**"):
            return True
    return False


def files_under(root: Path) -> Iterator[tuple[str, os.DirEntry[str]]]:
    patterns = ignore_patterns(root)
    stack = [(root, "")]
    while stack:
        folder, prefix = stack.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                rel = f"{prefix}{entry.name}"
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in SKIP_DIRS and not ignored(rel, True, patterns):
                        stack.append((Path(entry.path), rel + "/"))
                elif entry.is_file() and not ignored(rel, False, patterns):
                    yield rel, entry


def scan(root: Path) -> dict[str, FileStat]:
    found: dict[str, FileStat] = {}
    for rel, entry in files_under(root):
        if is_indexed(entry.name):
            stat = entry.stat()
            if stat.st_size <= MAX_BYTES:
                found[rel] = FileStat(rel, stat.st_size, stat.st_mtime_ns // 1_000_000)
    return dict(sorted(found.items()))


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
