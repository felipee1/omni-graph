import json
import math
import sqlite3
from functools import lru_cache

LCB_LEVEL = 0.05
STATE_FACTOR = {"active": 1.0, "stale": 0.5}


def beta_continued_fraction(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    result = d
    for m in range(1, 300):
        for numerator in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)), -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1.0 + numerator * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + numerator / c
            c = c if abs(c) > tiny else tiny
            result *= c * d
        if abs(c * d - 1.0) < 1e-12:
            break
    return result


def regularized_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_front = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(log_front) * beta_continued_fraction(a, b, x) / a
    return 1.0 - math.exp(log_front) * beta_continued_fraction(b, a, 1.0 - x) / b


@lru_cache(maxsize=65536)
def beta_quantile(a: float, b: float, level: float) -> float:
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if regularized_beta(a, b, middle) < level:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def lower_bound(a: float, b: float) -> float:
    return beta_quantile(round(max(a, 1e-6), 6), round(max(b, 1e-6), 6), LCB_LEVEL)


def trust_factor(a: float, b: float, state: str) -> float:
    return 0.6 + 0.4 * lower_bound(a, b) * STATE_FACTOR.get(state, 0.0)


POSITIVE = {"helpful": 1.0, "confirmed": 1.0, "equivalent": 1.0, "used_success": 0.5, "cited": 0.25, "reverified": 0.5}
NEGATIVE = {"incorrect": 2.0, "outdated": 2.0, "contradicted": 3.0, "used_failure": 1.0}
DAY_MS = 86_400_000
FRESHNESS_DAYS = 45.0


def half_life_days(subtype: str, anchored: bool) -> float | None:
    if subtype == "rule":
        return None
    if anchored:
        return 365.0
    return 90.0 if subtype == "gotcha" else 180.0


def decay(age_ms: int, half_life: float | None) -> float:
    return 1.0 if half_life is None else 0.5 ** (max(0, age_ms) / DAY_MS / half_life)


def evidence(events: list[tuple[str, str, int]], half_life: float | None, now: int) -> tuple[float, float, dict[str, float]]:
    latest: dict[tuple[str, str], int] = {}
    for session, verdict, created in events:
        latest[(session, verdict)] = max(created, latest.get((session, verdict), 0))
    positive = negative = 0.0
    sessions: dict[str, float] = {}
    for (session, verdict), created in latest.items():
        weight = decay(now - created, half_life)
        if verdict in POSITIVE:
            positive += POSITIVE[verdict] * weight
            sessions[session] = max(sessions.get(session, 0.0), weight)
            if verdict == "confirmed":
                sessions["__confirmed__"] = max(sessions.get("__confirmed__", 0.0), weight)
        negative += NEGATIVE.get(verdict, 0.0) * weight
    return positive, negative, sessions


def claim_trust(prior: tuple[float, float], events: list[tuple[str, str, int]], half_life: float | None, now: int) -> tuple[float, float, bool]:
    a0, b0 = prior[1] * prior[0], prior[1] * (1 - prior[0])
    positive, negative, sessions = evidence(events, half_life, now)
    a, b = a0 + positive, b0 + negative
    confirmed = sessions.pop("__confirmed__", 0.0) >= 0.5
    independent = sum(1 for weight in sessions.values() if weight >= 0.5) >= 2
    return a, b, confirmed or (independent and lower_bound(a, b) >= 0.80)


def node_trust(db: sqlite3.Connection, node_id: str, now: int) -> tuple[float, float, bool]:
    row = db.execute("SELECT n.subtype, r.fields FROM nodes n JOIN node_revisions r ON r.id = n.current_rev WHERE n.id = ?", (node_id,)).fetchone()
    fields = json.loads(row[1]) if row else {}
    prior = fields.get("prior", [0.6, 3.0])
    anchored = db.execute("SELECT 1 FROM edges WHERE src = ? AND predicate = 'about' AND state = 'active'", (node_id,)).fetchone() is not None
    events = [(r[0], r[1], r[2]) for r in db.execute("SELECT session_id, verdict, created_at FROM feedback WHERE target_id = ?", (node_id,))]
    return claim_trust((prior[0], prior[1]), events, half_life_days(row[0] if row else "", anchored), now)


def freshness(created: int, now: int, confirmed: bool) -> float:
    return 1.0 if confirmed else max(0.5, 0.5 ** ((now - created) / DAY_MS / FRESHNESS_DAYS))
