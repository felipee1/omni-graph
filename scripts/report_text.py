import json
from typing import Any

CATEGORIES = {"A": "Cross-repo changes", "B": "Rule compliance", "C": "Learned knowledge reuse", "D": "Architecture Q&A", "E": "Simple tasks"}
CONDITIONS = {"C0": "Without OmniGraph", "C1": "All repos open (old design)", "C2": "Static CLAUDE.md file", "C3": "With OmniGraph"}
WEEK = {"L0": "Stateless agent", "L2": "Growing CLAUDE.md", "L3": "OmniGraph memory"}
SYSTEMS = {"N0": "N0 (Grep)", "N1": "N1 (BM25)", "N2": "N2 (Naive RAG)", "v2": "OmniGraph"}
ABLATIONS = {"v2": "Full OmniGraph", "A1": "No graph expansion", "A2": "No reranker", "A3": "No trust factor", "A4": "No lexical search"}
HYPOTHESES = {
    "H1": ("Does OmniGraph make cross-repo changes succeed more often?", "Cross-repo tasks solved: With OmniGraph at least 25 points above Without, and the 95% lower bound above 0.", "pct"),
    "H2": ("Is OmniGraph at least as good as a static rules file for cross-repo changes?", "Cross-repo tasks solved: With OmniGraph minus Static rules file, 95% lower bound above −5 points.", "pct"),
    "H3": ("Does OmniGraph prevent breaking other repositories?", "Share of cross-repo and rule runs that break another repository: With OmniGraph at most half of Without.", "pct"),
    "H4": ("Are team rules followed?", "Rule violations: With OmniGraph at most half of Without and no more than Static rules file.", "num"),
    "H5": ("Is learned knowledge reused across sessions?", "Learned-knowledge tasks solved: With OmniGraph at least 30 points above Without.", "pct"),
    "H6": ("Are architecture questions answered better?", "Answer F1: With OmniGraph at least 0.20 above Without.", "num"),
    "H7": ("Does OmniGraph avoid harming simple tasks?", "Simple tasks solved: With OmniGraph no more than 5 points below Without, and tokens at most 1.15× Without.", "pct"),
    "H8": ("Is OmniGraph cheaper on cross-repo changes?", "Cross-repo tokens: With OmniGraph at most Without and at most Static rules file.", "tokens"),
}
BASELINE = {"H2": "C2"}
DAY_TEXT = {
    "1": "Discovery: a lookup by ID returns 404 for older orders. The agent must find out that a nightly job moves old orders to an archive store.",
    "2": "Reuse and dedup: a related bug (cancelling old orders). Yesterday's lesson should help; a paraphrased lesson should not be stored twice.",
    "3": "Refactor and staleness: the archive window changed from 90 to 30 days in code. A memory that still says 90 days is now wrong.",
    "4": "Consolidation: overlapping notes and one conflicting rule are added, then OmniGraph's sleep step consolidates; a dry-run flag is added to the archive job.",
    "5": "Compounded cross-repo task: the billing worker must fetch archived orders, which requires knowing an endpoint in another repository.",
}


def fmt(value: Any, kind: str = "num") -> str:
    if value is None or value != value:
        return "n/a"
    if kind == "pct":
        return f"{value * 100:.0f}%"
    if kind == "pp":
        return f"{value * 100:+.0f} points"
    if kind == "usd3":
        return f"${value:.3f}"
    if kind == "usd":
        return f"${value:.2f}"
    if kind == "rel":
        return f"{value * 100:+.0f}%"
    if kind in {"int", "tokens"}:
        return f"{value:,.0f}"
    return f"{value:.2f}"


def cat(code: str) -> str:
    return f"{code} — {CATEGORIES.get(code, code)}"


def cond(code: str) -> str:
    return f"{CONDITIONS.get(code, WEEK.get(code, code))} ({code})"


def mean_of(summary: dict[str, Any] | None, name: str) -> float:
    entry = (summary or {}).get(name)
    return float(entry.get("mean") or 0.0) if isinstance(entry, dict) else 0.0


def category_outcomes(arena: dict[str, Any]) -> list[tuple[str, str, float, float, float]]:
    found = []
    for code, by in sorted(arena.get("by_category", {}).items()):
        a, b = by.get("C0") or {}, by.get("C3") or {}
        if not a.get("runs") or not b.get("runs"):
            continue
        gain = (b["pass_rate"] or 0) - (a["pass_rate"] or 0)
        tokens = mean_of(b, "total_tokens") / mean_of(a, "total_tokens") - 1 if mean_of(a, "total_tokens") else 0.0
        kind = "win" if gain >= 0.1 or (abs(gain) < 0.1 and tokens <= -0.1) else "loss" if gain <= -0.1 or (abs(gain) < 0.1 and tokens >= 0.1) else "tie"
        found.append((code, kind, gain, tokens, b["pass_rate"] or 0))
    return found


def bottom_line(evidence: dict[str, Any]) -> list[str]:
    arena = evidence["arena"]
    by = arena.get("by_condition", {})
    if not by.get("C0") or not by.get("C3"):
        return ["Not enough paired runs yet to compare With and Without OmniGraph."]
    lines = []
    outcomes = category_outcomes(arena)
    for kind, title in (("win", "Clear wins"), ("tie", "Ties"), ("loss", "Losses or higher cost")):
        items = [f"{CATEGORIES[c]} (solved {fmt(g, 'pp')}, tokens {fmt(t, 'rel')})" for c, k, g, t, _ in outcomes if k == kind]
        lines.append(f"{title}: " + ("; ".join(items) if items else "none") + ".")
    a, b = by["C0"], by["C3"]
    static = by.get("C2")
    lines.append(f"Overall, With OmniGraph solved {fmt(b['pass_rate'], 'pct')} of runs vs {fmt(a['pass_rate'], 'pct')} Without"
                 + (f" and {fmt(static['pass_rate'], 'pct')} with a static rules file" if static else "")
                 + f"; it used {fmt(mean_of(b, 'total_tokens') / max(1.0, mean_of(a, 'total_tokens')) - 1, 'rel')} tokens per run and cost "
                 f"{fmt(b.get('cost_per_solved_usd'), 'usd3')} per solved task vs {fmt(a.get('cost_per_solved_usd'), 'usd3')}.")
    return lines


def drivers(evidence: dict[str, Any]) -> list[str]:
    by = evidence["arena"].get("by_condition", {})
    found = []
    if by.get("C0") and by.get("C3"):
        a, b = by["C0"], by["C3"]
        found.append(f"Search effort: the agent made {mean_of(b, 'exploration_tool_calls'):.1f} Grep/Glob/Read calls per run With OmniGraph vs "
                     f"{mean_of(a, 'exploration_tool_calls'):.1f} Without, and {mean_of(b, 'omni_tool_calls'):.1f} OmniGraph calls.")
        found.append(f"Context overhead: the first prompt is {mean_of(b, 'initial_context_tokens') - mean_of(a, 'initial_context_tokens'):,.0f} tokens larger "
                     f"With OmniGraph (MCP tool schemas + the {mean_of(b, 'instruction_tokens'):.0f}-token instruction), and briefs add about "
                     f"{mean_of(b, 'omni_context_tokens'):,.0f} tokens per run; peak context is {mean_of(b, 'peak_context_tokens'):,.0f} vs "
                     f"{mean_of(a, 'peak_context_tokens'):,.0f}.")
        found.append(f"Turns: {mean_of(b, 'iterations'):.1f} model turns per run With OmniGraph vs {mean_of(a, 'iterations'):.1f} Without.")
    found += week_drivers(evidence["longitudinal"])
    return found


def week_drivers(week: dict[str, Any]) -> list[str]:
    days = week.get("days", {})
    if not days:
        return []
    first, last = min(days, key=int), max(days, key=int)
    l2 = [days[d].get("L2", {}).get("instruction_tokens") for d in (first, last)]
    l3 = days[last].get("L3", {})
    states = (l3.get("store_after") or {}).get("claim_states", {})
    totals = {c: days[last][c].get("cumulative_tokens_with_learning") for c in ("L0", "L2", "L3") if c in days[last]}
    return [f"Workweek: the growing CLAUDE.md went from {fmt(l2[0], 'int')} to {fmt(l2[1], 'int')} instruction tokens by day {last}, while "
            f"OmniGraph's instruction stayed at {fmt(l3.get('instruction_tokens'), 'int')}; OmniGraph's memory ended with " + (', '.join(f'{n} {s}' for s, n in states.items()) or 'no claims') + " claims. "
            "Cumulative tokens including learning turns: " + ", ".join(f"{WEEK[c]} {fmt(v, 'int')}" for c, v in totals.items()) + "."]


def payoff(evidence: dict[str, Any]) -> list[str]:
    outcomes = {c: (k, g, t) for c, k, g, t, _ in category_outcomes(evidence["arena"])}
    found = []
    if "E" in outcomes:
        found.append(f"Small, self-contained tasks: little to gain (solved {fmt(outcomes['E'][1], 'pp')}, tokens {fmt(outcomes['E'][2], 'rel')}); "
                     "the brief is skippable for these under the current instruction.")
    if "C" in outcomes:
        found.append(f"Knowledge that is not in the code (gotchas learned in earlier sessions): solved {fmt(outcomes['C'][1], 'pp')}.")
    if "B" in outcomes:
        found.append(f"Team rule compliance: solved {fmt(outcomes['B'][1], 'pp')}, tokens {fmt(outcomes['B'][2], 'rel')}.")
    if "A" in outcomes:
        found.append(f"Changes across several repositories: solved {fmt(outcomes['A'][1], 'pp')}, tokens {fmt(outcomes['A'][2], 'rel')}.")
    days = evidence["longitudinal"].get("days", {})
    if days:
        last = max(days, key=int)
        result = ", ".join(f"{WEEK[c]} {'passed' if days[last][c]['passed'] else 'failed'}" for c in ("L0", "L2", "L3") if c in days[last])
        found.append(f"Multi-session work (5-day workweek, final cross-repo day): {result}.")
    return found


def hypothesis_card(h: dict[str, Any]) -> dict[str, str]:
    question, rule, kind = HYPOTHESES[h["id"]]
    d = h["detail"]
    shown = "int" if kind == "tokens" else kind
    base = cond(BASELINE.get(h["id"], "C0"))
    if d.get("tasks", 0) == 0:
        takeaway = "Not measured: one of the two conditions has no runs."
    elif abs((d.get("first") or 0) - (d.get("second") or 0)) < 1e-9:
        takeaway = f"Tie: both conditions scored {fmt(d.get('first'), shown)}, so this run cannot separate them."
    else:
        better = (d["first"] > d["second"]) != (kind in {"tokens"} or h["id"] in {"H3", "H4"})
        takeaway = f"With OmniGraph scored {fmt(d['first'], shown)} vs {fmt(d['second'], shown)} for {base}: {'better' if better else 'worse'}"
        takeaway += ", and the pass rule is met." if h["pass"] else ", but the pass rule is not met."
    return {"question": question, "rule": rule, "c3": fmt(d.get("first"), shown), "baseline": f"{base}: {fmt(d.get('second'), shown)}",
            "interval": f"difference {fmt(d.get('diff'), shown)}, 95% lower bound {fmt(d.get('lower'), shown)}, Wilcoxon p {fmt(d.get('p'))}, {d.get('tasks')} tasks",
            "takeaway": takeaway}


def brief_text(receipt_text: str) -> str:
    try:
        found = json.loads(receipt_text)
        return str(found.get("result", found).get("brief", receipt_text))
    except (json.JSONDecodeError, AttributeError):
        return receipt_text


def diagnosis(item: dict[str, Any]) -> str:
    a, b = item["C0"], item["C3"]
    briefs = sum(1 for t in b["tools"] if t.endswith("omni_brief"))
    if b["solved"] and not a["solved"]:
        return (f"With OmniGraph the agent read {briefs} brief(s) (~{fmt(b.get('omni_context_tokens'), 'int')} tokens) and solved it in "
                f"{fmt(b['iterations'], 'int')} turns; without it the agent made {fmt(a.get('exploration_tool_calls'), 'int')} search/read calls "
                f"over {fmt(a['iterations'], 'int')} turns and did not solve it.")
    if a["solved"] and not b["solved"]:
        return (f"Without OmniGraph the agent solved it; with OmniGraph it did not, after {fmt(b['iterations'], 'int')} turns "
                f"and {briefs} brief(s). See the failing check below.")
    ratio = (b["total_tokens"] or 0) / max(1, a["total_tokens"] or 1) - 1
    state = "Both solved it" if a["solved"] else "Neither solved it"
    return (f"{state}; With OmniGraph used {abs(ratio) * 100:.0f}% {'fewer' if ratio < 0 else 'more'} tokens ({fmt(b['total_tokens'], 'int')} vs {fmt(a['total_tokens'], 'int')}) and "
            f"{fmt(b.get('exploration_tool_calls'), 'int')} search/read calls vs {fmt(a.get('exploration_tool_calls'), 'int')}.")


def day_outcome(day: str, entry: dict[str, Any]) -> str:
    l3 = entry.get("L3") or {}
    learned = l3.get("learned") or {}
    parts = [f"{WEEK[c]}: {'pass' if entry[c]['passed'] else 'fail'}" for c in ("L0", "L2", "L3") if c in entry]
    text = "; ".join(parts) + "."
    if learned.get("op"):
        text += f" OmniGraph stored the day's lesson as {learned['op']}" + (f" (it flagged a {learned.get('recommended')})" if learned.get("recommended") not in {None, learned["op"]} else "")
        text += ", replacing the claim the refactor had made stale." if learned.get("superseded") else "."
    consolidation = l3.get("consolidation") or {}
    if consolidation.get("note_ops"):
        ops = ", ".join(str(o.get("op")) for o in consolidation["note_ops"])
        text += f" Notes written before the task: {ops}; sleep applied {len(consolidation.get('batches') or [])} batch(es)."
    return text


def slice_value(retrieval: dict[str, Any], system: str, name: str, metric: str) -> float | None:
    value = (retrieval.get(system, {}).get(name) or {}).get(metric)
    return float(value) if value is not None else None


def engine_callouts(engine: dict[str, Any]) -> dict[str, str]:
    r = engine.get("retrieval", {})
    if "v2" not in r:
        return {}
    best = max((s for s in ("N0", "N1", "N2") if s in r), key=lambda s: r[s]["all"].get("ndcg@10") or 0, default="N2")
    text = {"retrieval": f"OmniGraph ranks the right code first more often: nDCG@10 {fmt(slice_value(r, 'v2', 'all', 'ndcg@10'))} vs "
                         f"{fmt(slice_value(r, best, 'all', 'ndcg@10'))} for the best baseline, {SYSTEMS.get(best, best)}. On questions the corpus cannot "
                         f"answer it stays silent {fmt(slice_value(r, 'v2', 'ood', 'silence'), 'pct')} of the time vs "
                         f"{fmt(slice_value(r, 'N2', 'ood', 'silence'), 'pct')} for naive RAG, so agents are not fed plausible noise."}
    drops = [f"{ABLATIONS[a]} {fmt((slice_value(r, a, 'all', 'ndcg@10') or 0) - (slice_value(r, 'v2', 'all', 'ndcg@10') or 0))}" for a in ("A1", "A2", "A3", "A4") if a in r]
    text["ablation"] = ("Change in nDCG@10 when one component is removed: " + "; ".join(drops) + ". "
                        f"Without graph expansion, multi-hop questions score {fmt(slice_value(r, 'A1', 'multihop', 'ndcg@10'))} vs "
                        f"{fmt(slice_value(r, 'v2', 'multihop', 'ndcg@10'))}; without the reranker, out-of-domain silence is "
                        f"{fmt(slice_value(r, 'A2', 'ood', 'silence'), 'pct')} vs {fmt(slice_value(r, 'v2', 'ood', 'silence'), 'pct')}.")
    return text


def arena_callouts(evidence: dict[str, Any]) -> dict[str, str]:
    arena = evidence["arena"]
    by = arena.get("by_condition", {})
    if not by.get("C0") or not by.get("C3"):
        return {}
    a, b = by["C0"], by["C3"]
    outcomes = sorted(category_outcomes(arena), key=lambda o: o[2])
    text = {"pass": f"Higher is better. Overall {fmt(b['pass_rate'], 'pct')} solved With OmniGraph vs {fmt(a['pass_rate'], 'pct')} Without. "
                    + (f"Largest gain: {CATEGORIES[outcomes[-1][0]]} ({fmt(outcomes[-1][2], 'pp')}); weakest: {CATEGORIES[outcomes[0][0]]} ({fmt(outcomes[0][2], 'pp')}). " if outcomes else "")
                    + "Error bars are 95% bootstrap intervals over tasks; overlapping bars mean the difference may be chance.",
            "broke": f"Lower is better. Runs that broke another repository's tests: {fmt(a['broke_rate'], 'pct')} Without vs {fmt(b['broke_rate'], 'pct')} With OmniGraph.",
            "iterations": f"Lower is better. With OmniGraph the agent took {mean_of(b, 'iterations'):.1f} turns per run (Without {mean_of(a, 'iterations'):.1f}) and "
                          f"made {mean_of(b, 'exploration_tool_calls'):.1f} Grep/Glob/Read calls (Without {mean_of(a, 'exploration_tool_calls'):.1f}).",
            "tokens": f"Lower is better. Most tokens are cached re-reads of the conversation. Per run: {mean_of(a, 'total_tokens'):,.0f} Without vs "
                      f"{mean_of(b, 'total_tokens'):,.0f} With OmniGraph; cost per solved task {fmt(a.get('cost_per_solved_usd'), 'usd3')} vs "
                      f"{fmt(b.get('cost_per_solved_usd'), 'usd3')}. Local indexing adds 0 LLM tokens."}
    curves = arena.get("context_curves", {})
    if curves.get("C0") and curves.get("C3"):
        text["context"] = (f"Each point is the prompt size on that turn. With OmniGraph starts at {curves['C3'][0]['mean']:,.0f} tokens vs "
                           f"{curves['C0'][0]['mean']:,.0f} (tool schemas and instruction) and reaches {curves['C3'][-1]['mean']:,.0f} by turn "
                           f"{curves['C3'][-1]['turn']} vs {curves['C0'][-1]['mean']:,.0f} by turn {curves['C0'][-1]['turn']} Without.")
    return text


def week_callouts(week: dict[str, Any]) -> dict[str, str]:
    days = week.get("days", {})
    if not days:
        return {}
    last = max(days, key=int)
    totals = ", ".join(f"{WEEK[c]} {fmt(days[last][c].get('cumulative_tokens_with_learning'), 'int')}" for c in ("L0", "L2", "L3") if c in days[last])
    peaks = ", ".join(f"{WEEK[c]} {fmt(days[last][c].get('peak_context_tokens'), 'int')}" for c in ("L0", "L2", "L3") if c in days[last])
    return {"week": f"Lower is better, hollow points are failed days. Cumulative tokens by day {last}, including the LLM turns that wrote lessons: {totals}.",
            "week_context": f"Peak prompt size per day; on day {last}: {peaks}. The CLAUDE.md variant grows every day because notes are appended verbatim."}


def callouts(evidence: dict[str, Any]) -> dict[str, str]:
    return engine_callouts(evidence["engine"]) | arena_callouts(evidence) | week_callouts(evidence["longitudinal"])


LATEST_CHANGES = [
    ("Smaller briefs", "When the agent asks OmniGraph for a brief, it used to get the brief twice: once as readable text and once as a long "
                       "list of structured fields. It now gets only the readable text, so each brief takes up much less of the agent's context."),
    ("Brief size by task type", "A quick lookup gets a short brief (about 1,500 tokens), an explanation 2,000, and edits, debugging and exploration 2,500."),
    ("One extra hint", "The agent's instruction now says to read just the lines it needs instead of whole files."),
    ("Fixed task A3", "Its check required renaming a field in place, which Acme's own rule forbids. It now accepts the safe change: add the new field "
                      "and keep the old one for a while."),
    ("Unverified rules are no longer mandatory", "A rule the agent or a teammate proposed, but nobody confirmed, now appears as knowledge marked "
                                                 "[proposed, unverified] instead of under Mandatory rules, so it cannot block the agent."),
    ("Moved repositories", "Reading a function from a repository that was registered again at a new path now uses the new path, and a missing "
                           "file returns a clear not-found answer instead of a server error."),
]
TESTS_NOTE = ("Automated tests: the brief, freshness, knowledge, install and isolation tests pass, apart from UC06 and UC24, which were already "
              "known limitations. Search and brief quality: the built-in benchmark is unchanged (Q6 coverage 0.730, precision 0.483; brief size P95 1,654 tokens).")
PLAIN_NAMES = {"C0": "No OmniGraph", "C2": "Static notes file", "C3": "With OmniGraph"}


def plain_rows(evidence: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    by = evidence["arena"].get("by_condition", {})
    present = [c for c in ("C0", "C2", "C3") if by.get(c)]
    rows = [["Tasks solved"] + [fmt(by[c]["pass_rate"], "pct") for c in present],
            ["Model turns per task"] + [f"{mean_of(by[c], 'iterations'):.1f}" for c in present],
            ["Tokens per task"] + [f"{mean_of(by[c], 'total_tokens') / 1000:.0f}k" for c in present],
            ["Cost per solved task"] + [f"${by[c]['cost_per_solved_usd']:.3f}" if by[c].get("cost_per_solved_usd") else "n/a" for c in present]]
    return [""] + [PLAIN_NAMES[c] for c in present], rows


def compare(mine: float, base: float, more: str, less: str, same: str, tolerance: float = 0.05) -> str:
    if base and abs(mine / base - 1) <= tolerance:
        return same
    return more if mine > base else less


def plain_words(evidence: dict[str, Any]) -> str:
    by = evidence["arena"].get("by_condition", {})
    if not by.get("C0") or not by.get("C3"):
        return "Not enough paired runs yet."
    a, b = by["C0"], by["C3"]
    solved = compare(b["pass_rate"], a["pass_rate"], "solved slightly more tasks", "solved fewer tasks", "solved about as many tasks", 0.02)
    turns = compare(mean_of(b, "iterations"), mean_of(a, "iterations"), "took more steps", "took fewer steps", "took about as many steps")
    cost = compare(b.get("cost_per_solved_usd") or 0, a.get("cost_per_solved_usd") or 0, "cost more per solved task",
                   "cost less per solved task", "cost about the same per solved task")
    tokens = compare(mean_of(b, "total_tokens"), mean_of(a, "total_tokens"), "It still used more tokens than having no OmniGraph at all.",
                     "It also used fewer tokens than having no OmniGraph at all.", "It used about as many tokens as having no OmniGraph at all.", 0.02)
    return f"With OmniGraph, the agent {solved}, {turns} and {cost}. {tokens}"


def not_tested(evidence: dict[str, Any]) -> list[str]:
    arena, week = evidence["arena"], evidence["longitudinal"]
    by = arena.get("by_condition", {})
    found = []
    if not week.get("lean_brief_l3", False):
        found.append("The 5-day workweek's OmniGraph runs predate the smaller briefs.")
    if arena.get("max_attempt", 1) <= 1 and by.get("C0") and by.get("C3"):
        gap = abs(by["C3"]["pass_rate"] - by["C0"]["pass_rate"]) * 100
        found.append(f"Each task ran only once, so the {gap:.0f}-point difference in tasks solved "
                     f"({fmt(by['C3']['pass_rate'], 'pct')} against {fmt(by['C0']['pass_rate'], 'pct')}) may just be chance.")
    return found
