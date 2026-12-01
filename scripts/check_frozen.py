import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FREEZE = ROOT / "docs" / "FREEZE.md"
LINE = re.compile(r"^`([0-9a-f]{64})`\s+`(.+)`$")


def frozen_files() -> list[Path]:
    files = [ROOT / "goals.toml"]
    for folder in ("bench/keys", "bench/sets", "fixtures/acme"):
        files += [p for p in (ROOT / folder).rglob("*") if p.is_file()]
    for hidden in (ROOT / "arena" / "tasks").glob("*/hidden"):
        files += [p for p in hidden.rglob("*") if p.is_file()]
    return sorted(p for p in files if "__pycache__" not in p.parts)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def current() -> dict[str, str]:
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in frozen_files()}


def recorded() -> dict[str, str]:
    entries = {}
    for line in FREEZE.read_text(encoding="utf-8").splitlines():
        match = LINE.match(line.strip())
        if match:
            entries[match.group(2)] = match.group(1)
    return entries


def write(header: str) -> None:
    rows = [f"`{h}`  `{p}`" for p, h in current().items()]
    FREEZE.write_text(header + "\n\n" + "\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(rows)} hashes to {FREEZE.relative_to(ROOT)}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", metavar="HEADER")
    args = parser.parse_args()
    if args.write:
        write(args.write)
        return 0
    if not FREEZE.exists():
        print("frozen set: docs/FREEZE.md does not exist yet (before m1-freeze)")
        return 0
    want, have = recorded(), current()
    findings = [f"changed: {p}" for p in want if p in have and have[p] != want[p]]
    findings += [f"missing: {p}" for p in want if p not in have]
    findings += [f"added: {p}" for p in have if p not in want]
    for finding in findings:
        print(finding)
    print(f"frozen set: {len(want)} files recorded, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
