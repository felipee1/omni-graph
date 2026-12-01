import ast
import io
import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCANNED = ["src", "tests", "scripts", "arena/run.py", "fixtures/scale"]
ALLOWED = re.compile(r"^#\s*(type:\s*ignore\[[\w\-, ]+\]|noqa:\s*[A-Z]+\d+)\s*$")


def python_files() -> list[Path]:
    found: list[Path] = []
    for entry in SCANNED:
        path = ROOT / entry
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found.extend(sorted(path.rglob("*.py")))
    return found


def comment_findings(path: Path, source: str) -> list[str]:
    findings = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT:
            continue
        line = token.start[0]
        if line == 1 and token.string.startswith("#!"):
            continue
        if not ALLOWED.match(token.string):
            findings.append(f"{path}:{line}: comment {token.string!r}")
    return findings


def docstring_findings(path: Path, source: str) -> list[str]:
    findings = []
    tree = ast.parse(source)
    holders = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(tree):
        if not isinstance(node, holders) or not node.body:
            continue
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            findings.append(f"{path}:{first.lineno}: docstring")
    return findings


def main() -> int:
    findings: list[str] = []
    for path in python_files():
        source = path.read_text(encoding="utf-8")
        findings += comment_findings(path.relative_to(ROOT), source)
        findings += docstring_findings(path.relative_to(ROOT), source)
    for finding in findings:
        print(finding)
    print(f"E2 comments and docstrings: {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
