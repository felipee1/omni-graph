import argparse
import json
import random
from pathlib import Path

ENTITIES = ["order", "invoice", "shipment", "payment", "refund", "customer", "parcel", "ticket", "booking", "quote"]
VERBS = ["create", "validate", "compute", "publish", "load", "store", "cancel", "archive", "fetch", "apply", "render", "sync"]
NOUNS = ["total", "lines", "status", "event", "record", "fee", "discount", "window", "batch", "summary"]


def function_name(rng: random.Random, module: int, index: int) -> str:
    return f"{rng.choice(VERBS)}_{rng.choice(ENTITIES)}_{rng.choice(NOUNS)}_{module}_{index}"


def python_module(rng: random.Random, repo: str, module: int, functions: int, calls: int) -> tuple[str, list[str]]:
    names = [function_name(rng, module, i) for i in range(functions)]
    lines = ["import os", "", f'TOPIC_{module} = os.environ.get("{repo.upper()}_TOPIC_{module}", "")', ""]
    for index, name in enumerate(names):
        targets = [names[rng.randrange(index)] for _ in range(min(calls, index))]
        lines += [f"def {name}(value: int) -> int:", f'    """{name.replace("_", " ")} for {repo}."""', "    result = value"]
        lines += [f"    result += {target}(result)" for target in targets]
        lines += ["    return result", "", ""]
    return "\n".join(lines), names


def markdown(rng: random.Random, repo: str, names: list[str], sections: int) -> str:
    parts = [f"# {repo} guide", ""]
    for index in range(sections):
        subject = rng.choice(names)
        parts += [f"## {subject.replace('_', ' ').title()} {index}", ""]
        parts += [f"The {repo} service calls `{subject}` when a {rng.choice(ENTITIES)} changes. " * 3, ""]
    return "\n".join(parts)


def generate(target: Path, repos: int, modules: int, functions: int, calls: int, sections: int, seed: int) -> dict[str, int]:
    rng = random.Random(seed)
    totals = {"repos": repos, "symbols": 0, "calls": 0, "sections": 0}
    for r in range(repos):
        repo = f"svc-{r:02d}"
        root = target / repo
        (root / "app").mkdir(parents=True, exist_ok=True)
        (root / "docs").mkdir(parents=True, exist_ok=True)
        (root / "pyproject.toml").write_text(f'[project]\nname = "{repo}"\nversion = "1.0.0"\n', encoding="utf-8")
        every: list[str] = []
        for m in range(modules):
            text, names = python_module(rng, repo, m, functions, calls)
            (root / "app" / f"module_{m:03d}.py").write_text(text, encoding="utf-8")
            every += names
            totals["calls"] += sum(min(calls, i) for i in range(functions))
        totals["symbols"] += len(every)
        for page in range(0, sections, 100):
            (root / "docs" / f"guide_{page // 100:03d}.md").write_text(markdown(rng, repo, every, min(100, sections - page)), encoding="utf-8")
        totals["sections"] += sections
    return totals


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    parser.add_argument("--repos", type=int, default=30)
    parser.add_argument("--modules", type=int, default=134)
    parser.add_argument("--functions", type=int, default=50)
    parser.add_argument("--calls", type=int, default=5)
    parser.add_argument("--sections", type=int, default=1700)
    parser.add_argument("--seed", type=int, default=20261130)
    args = parser.parse_args()
    totals = generate(args.target, args.repos, args.modules, args.functions, args.calls, args.sections, args.seed)
    print(json.dumps(totals))


if __name__ == "__main__":
    main()
