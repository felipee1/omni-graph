import math
import re
from typing import Any

from pydantic import BaseModel

PARAM = re.compile(r"\{[^}]*\}")


class Item(BaseModel):
    id: str | None = None
    path: str | None = None
    lines: tuple[int, int] | None = None


def normal(key: str) -> str:
    return PARAM.sub("{}", key)


def overlaps(a: tuple[int, int], b: list[int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def matches(item: Item, entry: dict[str, Any]) -> bool:
    if item.id is not None and normal(item.id) == normal(entry["id"]):
        return True
    if item.path is None:
        return False
    if entry["kind"] == "contract":
        return item.path in entry["paths"]
    if item.path != entry.get("path"):
        return False
    return item.lines is None or overlaps(item.lines, entry["lines"])


def gains(items: list[Item], relevant: list[dict[str, Any]]) -> list[int]:
    used: set[int] = set()
    result = []
    for item in items:
        best = -1
        for index, entry in enumerate(relevant):
            if index in used or not matches(item, entry):
                continue
            exact = item.id is not None and normal(item.id) == normal(entry["id"])
            if best < 0 or exact or entry["grade"] > relevant[best]["grade"]:
                best = index
                if exact:
                    break
        if best >= 0:
            used.add(best)
        result.append(relevant[best]["grade"] if best >= 0 else 0)
    return result


def ndcg(found: list[int], relevant: list[dict[str, Any]], k: int = 10) -> float:
    dcg = sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(found[:k]))
    ideal = sorted((e["grade"] for e in relevant), reverse=True)[:k]
    idcg = sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def query_metrics(items: list[Item], relevant: list[dict[str, Any]]) -> dict[str, float | None]:
    if not relevant:
        return {"silence": 1.0 if not items else 0.0}
    found = gains(items, relevant)
    important = sum(1 for e in relevant if e["grade"] >= 2)
    top = max(e["grade"] for e in relevant)
    first = next((i for i, g in enumerate(found) if g >= 2), None)
    return {
        "ndcg@10": ndcg(found, relevant),
        "recall@20": sum(1 for g in found[:20] if g >= 2) / important if important else None,
        "mrr": 1.0 / (first + 1) if first is not None else 0.0,
        "hit@1": 1.0 if found[:1] == [top] else 0.0,
    }


def brief_metrics(items: list[Item], relevant: list[dict[str, Any]]) -> dict[str, float | None]:
    if not relevant:
        return {"silence": 1.0 if not items else 0.0}
    important = [e for e in relevant if e["grade"] >= 2]
    covered = sum(1 for e in important if any(matches(i, e) for i in items))
    useful = sum(1 for i in items if any(matches(i, e) for e in relevant if e["grade"] >= 1))
    return {
        "coverage": covered / len(important) if important else None,
        "precision": useful / len(items) if items else None,
    }
