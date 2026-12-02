import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_MAX = 7000
FILE_MAX = 400
FUNCTION_MAX = 40
README_MAX = 180
CLAUDE_MAX = 80
DOCS_ALLOWED = {"RFC.md", "PLAN.md", "TOOLS.md", "FINDINGS.md", "FREEZE.md", "ARCHITECTURE.md", "ALGORITHMS_AND_REFERENCES.md",
                "EXPERIMENTS.md", "TEAM_SHARING.md"}


def non_blank(path: Path) -> int:
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def function_findings(path: Path) -> list[str]:
    findings = []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            if length > FUNCTION_MAX:
                findings.append(f"{path.relative_to(ROOT)}:{node.lineno}: {node.name} has {length} lines")
    return findings


def source_findings() -> tuple[int, list[str]]:
    total = 0
    findings: list[str] = []
    for path in sorted((ROOT / "src").rglob("*")):
        if path.suffix not in {".py", ".sql"}:
            continue
        lines = non_blank(path)
        total += lines
        if lines > FILE_MAX:
            findings.append(f"{path.relative_to(ROOT)}: {lines} lines > {FILE_MAX}")
        if path.suffix == ".py":
            findings += function_findings(path)
    if total > SRC_MAX:
        findings.append(f"src: {total} lines > {SRC_MAX}")
    return total, findings


def doc_findings() -> list[str]:
    findings = []
    for name, limit in (("README.md", README_MAX), ("CLAUDE.md", CLAUDE_MAX)):
        path = ROOT / name
        if path.exists() and len(path.read_text(encoding="utf-8").splitlines()) > limit:
            findings.append(f"{name}: more than {limit} lines")
    for path in (ROOT / "docs").iterdir():
        if path.name not in DOCS_ALLOWED:
            findings.append(f"docs/{path.name}: not an allowed document")
    return findings


def main() -> int:
    total, findings = source_findings()
    findings += doc_findings()
    for finding in findings:
        print(finding)
    print(f"E3/E10 size: src {total} non-blank lines; {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
