import json
import sys
from pathlib import Path


def main() -> int:
    stats_path, results_path = Path(sys.argv[1]), Path(sys.argv[2])
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    killed = int(stats.get("killed", 0)) + int(stats.get("timeout", 0))
    total = killed + int(stats.get("survived", 0)) + int(stats.get("no_tests", 0))
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else {"suites": {}}
    results.setdefault("suites", {})["mutation"] = {"metrics": {"score": killed / total if total else 0.0, "mutants": total}, "stats": stats}
    results_path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(f"C2 mutation score: {killed}/{total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
