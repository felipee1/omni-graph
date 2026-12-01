import heapq
import math
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field

from omni.ontology import PREDICATES

ALPHA, EPSILON, MAX_PUSHES = 0.2, 1e-3, 500
TAU_E, P_MIN = 0.15, 1e-3
EDGE_CAP, NEIGHBOUR_CAP = 5000, 8
SKIP = {"supersedes", "derived_from"}
STRUCTURAL = "('project', 'document')"


@dataclass
class Arc:
    target: str
    predicate: str
    direction: str
    weight: float


@dataclass
class Subgraph:
    arcs: dict[str, list[Arc]] = field(default_factory=lambda: defaultdict(list))
    nodes: set[str] = field(default_factory=set)


def intent_weight(predicate: str, direction: str, intent: str) -> float:
    weights = PREDICATES[predicate]["weights"]
    return float(weights[intent][direction]) if isinstance(weights, dict) else 0.0


def edges_touching(db: sqlite3.Connection, nodes: list[str], predicates: set[str] | None) -> list[sqlite3.Row]:
    marks = ",".join("?" * len(nodes))
    rows = db.execute(f"SELECT e.src, e.dst, e.predicate, e.confidence FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                      f" WHERE e.state = 'active' AND (e.src IN ({marks}) OR e.dst IN ({marks})) AND s.kind NOT IN {STRUCTURAL}"
                      f" AND d.kind NOT IN {STRUCTURAL}", nodes + nodes).fetchall()
    return [r for r in rows if r["predicate"] not in SKIP and (predicates is None or r["predicate"] in predicates)]


def degrees(db: sqlite3.Connection, nodes: set[str]) -> dict[tuple[str, str, str], int]:
    found: dict[tuple[str, str, str], int] = {}
    listed = list(nodes)
    for start in range(0, len(listed), 500):
        part = listed[start : start + 500]
        marks = ",".join("?" * len(part))
        for column, label in (("dst", "in"), ("src", "out")):
            query = f"SELECT {column}, predicate, COUNT(*) FROM edges WHERE state = 'active' AND {column} IN ({marks}) GROUP BY {column}, predicate"
            for node, predicate, count in db.execute(query, part):
                found[(node, predicate, label)] = count
    return found


def load(db: sqlite3.Connection, seeds: list[str], hops: int, intent: str, predicates: set[str] | None = None) -> Subgraph:
    graph = Subgraph(nodes=set(seeds))
    frontier: list[str] = list(seeds)
    rows: list[sqlite3.Row] = []
    for _ in range(hops):
        if not frontier or len(rows) >= EDGE_CAP:
            break
        found = edges_touching(db, frontier, predicates)
        rows += found
        fresh = {r["src"] for r in found} | {r["dst"] for r in found}
        frontier = list(fresh - graph.nodes)
        graph.nodes |= fresh
    degree = degrees(db, graph.nodes)
    seen: set[tuple[str, str, str]] = set()
    counts: dict[tuple[str, str, str], int] = defaultdict(int)
    for row in sorted(rows[:EDGE_CAP], key=lambda r: -r["confidence"]):
        for u, v, direction, label in ((row["src"], row["dst"], "out", "in"), (row["dst"], row["src"], "in", "out")):
            if (u, v, row["predicate"]) in seen or counts[(u, row["predicate"], direction)] >= NEIGHBOUR_CAP:
                continue
            weight = row["confidence"] * intent_weight(row["predicate"], direction, intent) / math.log2(1 + max(1, degree.get((v, row["predicate"], label), 1)))
            if weight > 0:
                graph.arcs[u].append(Arc(v, row["predicate"], direction, min(1.0, weight)))
                seen.add((u, v, row["predicate"]))
                counts[(u, row["predicate"], direction)] += 1
    return graph


def ppr(graph: Subgraph, restart: dict[str, float]) -> dict[str, float]:
    total = sum(restart.values()) or 1.0
    residual = {k: v / total for k, v in restart.items()}
    estimate: dict[str, float] = defaultdict(float)
    for _ in range(MAX_PUSHES):
        node = next((u for u, r in residual.items() if r > EPSILON * max(1, len(graph.arcs.get(u, [])))), None)
        if node is None:
            break
        mass = residual.pop(node)
        arcs = graph.arcs.get(node, [])
        out = sum(a.weight for a in arcs)
        if out <= 0:
            estimate[node] += mass
            continue
        estimate[node] += ALPHA * mass
        for arc in arcs:
            residual[arc.target] = residual.get(arc.target, 0.0) + (1 - ALPHA) * mass * arc.weight / out
    return dict(estimate)


def best_paths(graph: Subgraph, seeds: dict[str, float], hops: int) -> dict[str, list[tuple[str, Arc]]]:
    queue = [(-math.log(max(score, 1e-9)), 0, seed, seed) for seed, score in seeds.items()]
    heapq.heapify(queue)
    parents: dict[tuple[str, int], tuple[str, int, Arc] | None] = {(s, 0): None for s in seeds}
    settled: dict[str, tuple[str, int]] = {}
    while queue:
        cost, depth, node, _ = heapq.heappop(queue)
        settled.setdefault(node, (node, depth))
        if depth >= hops:
            continue
        for arc in graph.arcs.get(node, []):
            label = (arc.target, depth + 1)
            if label not in parents:
                parents[label] = (node, depth, arc)
                heapq.heappush(queue, (cost - math.log(arc.weight), depth + 1, arc.target, node))
    return {node: unwind(parents, label) for node, label in settled.items()}


def unwind(parents: dict[tuple[str, int], tuple[str, int, Arc] | None], label: tuple[str, int]) -> list[tuple[str, Arc]]:
    path = []
    step = parents.get(label)
    while step is not None:
        node, depth, arc = step
        path.append((node, arc))
        step = parents.get((node, depth))
    return list(reversed(path))


def expand(db: sqlite3.Connection, seeds: dict[str, float], intent: str) -> tuple[list[tuple[str, float, list[tuple[str, Arc]]]], dict[str, float]]:
    hops = 3 if intent == "explore" else 2
    graph = load(db, list(seeds), hops, intent)
    mass = ppr(graph, seeds)
    outside = [v for k, v in mass.items() if k not in seeds]
    top = max(P_MIN, max(outside, default=0.0))
    paths = best_paths(graph, seeds, hops)
    best_seed = max(seeds.values())
    total = sum(seeds.values()) or 1.0
    support = {seed: min(1.0, max(0.0, mass.get(seed, 0.0) - ALPHA * score / total) / top) * best_seed for seed, score in seeds.items()}
    kept = [(node, value / top * best_seed) for node, value in mass.items() if node not in seeds and value / top >= TAU_E]
    kept.sort(key=lambda pair: -pair[1])
    limit = 80 if intent == "explore" else 40
    return [(node, score, paths.get(node, [])) for node, score in kept[:limit]], support


Path = list[tuple[str, Arc]]


def shortest(graph: Subgraph, source: str, end: str, limit: int, banned_nodes: set[str], banned_arcs: set[tuple[str, str, str]]) -> Path | None:
    queue: list[tuple[float, int, str, Path]] = [(0.0, 0, source, [])]
    best: dict[str, float] = {}
    counter = 0
    while queue:
        cost, _, node, path = heapq.heappop(queue)
        if node == end:
            return path
        if best.get(node, math.inf) <= cost or len(path) >= limit:
            continue
        best[node] = cost
        visited = {n for n, _ in path} | banned_nodes
        for arc in graph.arcs.get(node, []):
            if arc.target not in visited and (node, arc.target, arc.predicate) not in banned_arcs:
                counter += 1
                heapq.heappush(queue, (cost - math.log(arc.weight), counter, arc.target, [*path, (node, arc)]))
    return None


def spur_paths(graph: Subgraph, found: list[Path], end: str, limit: int) -> list[Path]:
    previous = found[-1]
    spurs = []
    for index in range(len(previous)):
        root = previous[:index]
        banned = {(p[index][0], p[index][1].target, p[index][1].predicate) for p in found if p[:index] == root and len(p) > index}
        tail = shortest(graph, previous[index][0], end, limit, {n for n, _ in root}, banned)
        if tail is not None:
            spurs.append(root + tail)
    return spurs


def yen(graph: Subgraph, start: str, end: str, k: int, limit: int) -> list[Path]:
    first = shortest(graph, start, end, limit, set(), set())
    found = [first] if first else []
    pool: list[tuple[float, Path]] = []
    while found and len(found) < k:
        for candidate in spur_paths(graph, found, end, limit):
            if candidate not in found and all(candidate != c for _, c in pool):
                pool.append((sum(-math.log(a.weight) for _, a in candidate), candidate))
        if not pool:
            break
        pool.sort(key=lambda pair: pair[0])
        found.append(pool.pop(0)[1])
    return found
