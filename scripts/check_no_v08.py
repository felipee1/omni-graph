import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V08_NAMES = [
    "retrieve_knowledge",
    "prepare_knowledge",
    "auto_enhance",
    "register_dependency",
    "enrich_edges",
    "link_knowledge",
    "unified_edges",
    "exposed_interfaces",
    "project_dependencies",
    "knowledge_links",
    "edge_feedback",
    "_last_traversal",
    "graphify",
    "chromadb",
    "omniagent",
]
PATTERN = re.compile("|".join(re.escape(n) for n in V08_NAMES), re.IGNORECASE)


def main() -> int:
    findings = []
    for folder in ("src", "tests"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.suffix not in {".py", ".sql", ".md", ".toml"}:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if PATTERN.search(line):
                    findings.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    for finding in findings:
        print(finding)
    print(f"E1 v0.8 names: {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
