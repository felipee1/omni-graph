import json
import sys
from pathlib import Path


def main() -> int:
    *stats_paths, results_path = map(Path, sys.argv[1:])
    stats: dict[str, int] = {}
    for path in stats_paths:
        for key, value in json.loads(path.read_text(encoding="utf-8")).items():
            if isinstance(value, int) and not isinstance(value, bool):
                stats[key] = stats.get(key, 0) + value
    killed = int(stats.get("killed", 0)) + int(stats.get("timeout", 0))
    total = killed + int(stats.get("survived", 0)) + int(stats.get("no_tests", 0))
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else {"suites": {}}
    results.setdefault("suites", {})["mutation"] = {"metrics": {"score": killed / total if total else 0.0, "mutants": total}, "stats": stats}
    results_path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(f"C2 mutation score: {killed}/{total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
