import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {
    "onnxruntime",
    "tokenizers",
    "numpy",
    "tree-sitter",
    "tree-sitter-python",
    "tree-sitter-typescript",
    "tree-sitter-go",
    "tree-sitter-java",
    "tree-sitter-kotlin",
    "tree-sitter-c-sharp",
    "tree-sitter-cpp",
    "tree-sitter-rust",
    "markdown-it-py",
    "pydantic",
    "mcp",
    "filelock",
    "psutil",
    "datasketch",
    "prance",
    "jsonref",
    "trafilatura",
    "usearch",
    "pyyaml",
}


def name_of(requirement: str) -> str:
    match = re.match(r"[A-Za-z0-9_.\-]+", requirement.strip())
    return match.group(0).lower().replace("_", "-") if match else requirement


def main() -> int:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    requirements = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        requirements += extra
    unknown = sorted({name_of(r) for r in requirements} - ALLOWED)
    for name in unknown:
        print(f"dependency not on the allowlist: {name}")
    print(f"E6 dependencies: {len(requirements)} declared, {len(unknown)} not allowed")
    return 1 if unknown else 0


if __name__ == "__main__":
    sys.exit(main())
