import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_.\-/{}]*[A-Za-z0-9_}]")
IDENTIFIER = re.compile(r"[_.\-/]|[a-z][A-Z]")


def strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)] + [k for k in value if isinstance(k, str)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return []


def fixture_names() -> set[str]:
    names: set[str] = set()
    for path in sorted((ROOT / "bench" / "keys").rglob("*.json")):
        for text in strings(json.loads(path.read_text(encoding="utf-8"))):
            if len(text.split()) >= 4:
                names.add(text)
            for token in TOKEN.findall(text):
                if len(token) >= 6 and IDENTIFIER.search(token):
                    names.add(token)
    for repo in (ROOT / "fixtures" / "acme").iterdir() if (ROOT / "fixtures" / "acme").exists() else []:
        if repo.is_dir() and "-" in repo.name:
            names.add(repo.name)
    return names


def main() -> int:
    names = fixture_names()
    findings = []
    for path in sorted((ROOT / "src").rglob("*")):
        if path.suffix not in {".py", ".sql"}:
            continue
        text = path.read_text(encoding="utf-8")
        for name in sorted(names):
            if re.search(rf"(?<![\w.]){re.escape(name)}(?![\w])", text):
                findings.append(f"{path.relative_to(ROOT)}: fixture name {name!r}")
    for finding in findings:
        print(finding)
    print(f"fixture names: {len(names)} checked, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
