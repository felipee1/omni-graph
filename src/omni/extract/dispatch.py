from pathlib import PurePosixPath

from omni.extract.common import Counter
from omni.extract.configs import extract_config
from omni.extract.generic import extract_generic
from omni.extract.langs import spec_for
from omni.extract.markdown import extract_markdown, role_of
from omni.extract.proto import extract_proto
from omni.extract.python import extract_python
from omni.extract.typescript import extract_typescript
from omni.records import Extraction

EXTRACTOR_VERSION = "5"
SCRIPT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
CODE = {".py"} | SCRIPT
CONFIG = {".json", ".toml", ".yml", ".yaml", ".proto"}


def is_indexed(name: str) -> bool:
    suffix = PurePosixPath(name).suffix
    known = suffix in CODE | CONFIG | {".md"} or spec_for(suffix) is not None
    return ".min." not in name and (known or name.startswith(".env"))


def role(display: str) -> str:
    path = PurePosixPath(display)
    if path.suffix in CODE or spec_for(path.suffix) is not None:
        return "code"
    if path.suffix == ".md":
        return role_of(display)
    return "config"


def extract_unit(project: str, path: str, display: str, text: str, count: Counter) -> Extraction:
    suffix = PurePosixPath(path).suffix
    spec = spec_for(suffix)
    if spec is not None:
        return extract_generic(spec, project, path, display, text)
    if suffix == ".py":
        return extract_python(project, path, display, text)
    if suffix in SCRIPT:
        return extract_typescript(project, path, display, text, suffix if suffix == ".ts" else ".tsx")
    if suffix == ".md":
        return extract_markdown(display, text, count)
    if suffix == ".proto":
        return extract_proto(project, path, display, text, count)
    return extract_config(project, path, display, text, count)
