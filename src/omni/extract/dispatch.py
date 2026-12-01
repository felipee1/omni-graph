from pathlib import PurePosixPath

from omni.extract.common import Counter
from omni.extract.configs import extract_config
from omni.extract.markdown import extract_markdown, role_of
from omni.extract.python import extract_python
from omni.extract.typescript import extract_typescript
from omni.records import Extraction

EXTRACTOR_VERSION = "1"
CODE = {".py", ".ts", ".tsx"}
CONFIG = {".json", ".toml", ".yml", ".yaml"}


def is_indexed(name: str) -> bool:
    suffix = PurePosixPath(name).suffix
    return suffix in CODE | CONFIG | {".md"} or name.startswith(".env")


def role(display: str) -> str:
    path = PurePosixPath(display)
    if path.suffix in CODE:
        return "code"
    if path.suffix == ".md":
        return role_of(display)
    return "config"


def extract_unit(project: str, path: str, display: str, text: str, count: Counter) -> Extraction:
    suffix = PurePosixPath(path).suffix
    if suffix == ".py":
        return extract_python(project, path, display, text)
    if suffix in {".ts", ".tsx"}:
        return extract_typescript(project, path, display, text, suffix)
    if suffix == ".md":
        return extract_markdown(display, text, count)
    return extract_config(project, path, display, text, count)
