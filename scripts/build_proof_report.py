import json
import sys
from html import escape
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_svg import grouped_bars, lines, stacked

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
ORDER = ["C0", "C1", "C2", "C3"]
NAMES = {"C0": "C0 without OmniGraph (all repos open)", "C1": "C1 all repos open", "C2": "C2 without OmniGraph, static rules/knowledge file",
         "C3": "C3 with OmniGraph", "L0": "L0 stateless", "L2": "L2 growing CLAUDE.md", "L3": "L3 OmniGraph"}
GLOSSARY = [
    ("nDCG@10", "How well the top 10 results are ordered, weighting the first positions most (1.0 = every relevant item at the top). It decides whether the agent sees the right code first."),
    ("Recall@20", "Share of all relevant items found in the top 20. Missing items cannot be used by the agent, however well the rest is ranked."),
    ("MRR", "Average of 1/rank of the first relevant result (1.0 = always first). It measures how fast the first useful hit appears."),
    ("OOD silence", "For questions the corpus cannot answer, the share of briefs that return nothing instead of plausible noise. Higher is better: noise costs tokens and misleads."),
    ("Iterations (turns)", "Number of model turns the agent needed (each turn is one API round trip). Fewer turns usually means less searching and a faster result."),
    ("Peak context size", "The largest prompt the model saw in a run: input + cache-read + cache-creation tokens on the biggest turn. It drives cost and the risk of losing details in a long context."),
    ("Total vs non-cached tokens", "Total counts every token sent or produced, including cached reads; non-cached excludes cache reads, which are billed at a fraction. Both are shown because they answer different cost questions."),
    ("Extraction accountability", "Tokens spent preparing knowledge before a task. OmniGraph indexing is local (tree-sitter + ONNX), so it costs 0 LLM tokens; LLM-written lessons in the workweek are counted and added to C3/L3 totals."),
    ("Cost per solved task", "Total API dollars of a condition divided by the tasks it solved. A cheaper condition that solves fewer tasks can still be more expensive per solution."),
    ("Bootstrap 95% interval", "Range of the average difference over 10,000 resamples of the tasks. If the whole interval is above zero, the improvement is unlikely to be luck."),
    ("Wilcoxon p", "Paired signed-rank test over tasks: the probability of a difference this consistent if both conditions were equal. Small samples make it large, so read it together with the interval."),
    ("AST staleness", "When the code a learned fact is anchored to changes its syntax tree (not just formatting), the fact is marked stale and shown with a badge instead of as current truth."),
]


def fmt(value: Any, kind: str = "num") -> str:
    if value is None:
        return "n/a"
    if kind == "pct":
        return f"{value * 100:.0f}%"
    if kind == "pp":
        return f"{value * 100:+.0f} pp"
    if kind == "usd":
        return f"${value:.2f}"
    if kind == "rel":
        return f"{value * 100:+.0f}%"
    if kind == "int":
        return f"{value:,.0f}"
    return f"{value:.3f}"


def mean(summary: dict[str, Any], name: str) -> float | None:
    entry = summary.get(name)
    return entry.get("mean") if isinstance(entry, dict) else None


def charts(evidence: dict[str, Any]) -> dict[str, str]:
    engine, arena, week = evidence["engine"], evidence["arena"], evidence["longitudinal"]
    retrieval = engine.get("retrieval", {})
    systems = [s for s in ("N0", "N1", "N2", "v2") if s in retrieval]
    found = {"retrieval": grouped_bars("1. Retrieval quality vs baselines (test split)", ["nDCG@10", "Recall@20", "MRR"], systems,
                                       {(m, s): (retrieval[s]["all"].get(m.lower()), None, None) for m in ("nDCG@10", "Recall@20", "MRR") for s in systems
                                        if retrieval[s]["all"].get(m.lower()) is not None}, "num", "score")}
    ablations = [s for s in ("v2", "A1", "A2", "A3", "A4") if s in retrieval]
    labels = {"v2": "full v2", "A1": "no graph", "A2": "no reranker", "A3": "no trust", "A4": "no lexical"}
    found["ablation"] = grouped_bars("2. Ablations: nDCG@10 when one component is removed", [labels[s] for s in ablations], ["v2"],
                                     {(labels[s], "v2"): (retrieval[s]["all"]["ndcg@10"], None, None) for s in ablations}, "num", "nDCG@10")
    by_cat, conditions = arena.get("by_category", {}), [c for c in ORDER if c in arena.get("by_condition", {})]
    groups = ["All", *sorted(by_cat)]
    def cell(summary: dict[str, Any] | None, key: str) -> Any:
        if not summary or not summary.get("runs"):
            return None
        low, high = summary.get(f"{key}_ci95", [None, None])
        return (summary.get(key) or 0.0, low, high)
    values = {(g, c): cell(arena["by_condition"].get(c) if g == "All" else by_cat.get(g, {}).get(c), "pass_rate") for g in groups for c in conditions}
    found["pass"] = grouped_bars("3a. Tasks solved by category (95% bootstrap interval over tasks)", groups, conditions,
                                 {k: v for k, v in values.items() if v is not None}, "pct", "solved")
    broke = {(g, c): ((by_cat.get(g, {}).get(c) or {}).get("broke_rate") if g != "All" else arena["by_condition"][c].get("broke_rate"), None, None)
             for g in groups for c in conditions}
    found["broke"] = grouped_bars("3b. Runs that broke another repository's tests", groups, conditions,
                                  {k: v for k, v in broke.items() if v[0] is not None}, "pct", "runs with breakage")
    metrics = [("mean turns", "iterations", "mean"), ("median turns", "iterations", "median"), ("Grep/Glob/Read calls", "exploration_tool_calls", "mean"),
               ("omni_* calls", "omni_tool_calls", "mean")]
    found["iterations"] = grouped_bars("4. Iterations and exploration per run", [m[0] for m in metrics], conditions,
                                       {(label, c): (arena["by_condition"][c][key][stat] or 0.0, None, None) for label, key, stat in metrics for c in conditions
                                        if arena["by_condition"][c][key]["n"]}, "count", "count per run")
    curves = arena.get("context_curves", {})
    found["context"] = lines("5. Context window per turn (mean tokens sent on turn N; curves stop below 3 runs)",
                             {c: [(p["turn"], p["mean"]) for p in curves[c]] for c in conditions if curves.get(c)}, "int", "tokens in context", "turn")
    bars = []
    for c in conditions:
        s = arena["by_condition"][c]
        parts = [("input", mean(s, "input_tokens") or 0), ("cache write", mean(s, "cache_creation_input_tokens") or 0),
                 ("cache read", mean(s, "cache_read_input_tokens") or 0), ("output", mean(s, "output_tokens") or 0),
                 ("extraction LLM", mean(s, "extraction_llm_tokens") or 0)]
        bars.append((c, parts, f"· {fmt(s.get('cost_per_solved_usd'), 'usd')}/solved"))
    found["tokens"] = stacked("6. Tokens per run by kind (extraction LLM tokens included; local indexing uses 0 LLM tokens)", bars if any(sum(v for _, v in p) for _, p, _ in bars) else [], "int", "tokens per run")
    days = week.get("days", {})
    series = {c: [(int(d), float(days[d][c].get("cumulative_tokens_with_learning") or 0)) for d in sorted(days, key=int) if c in days[d]] for c in ("L0", "L2", "L3")}
    marks = {c: [bool(days[d][c].get("passed")) for d in sorted(days, key=int) if c in days[d]] for c in ("L0", "L2", "L3")}
    found["week"] = lines("7. Five-day workweek: cumulative tokens incl. learning (hollow = task failed)", {c: p for c, p in series.items() if p},
                          "int", "cumulative tokens", "day", marks)
    peak = {c: [(int(d), float(days[d][c].get("peak_context_tokens") or 0)) for d in sorted(days, key=int) if c in days[d]] for c in ("L0", "L2", "L3")}
    found["week_context"] = lines("7b. Five-day workweek: peak context per day (hollow = task failed)", {c: p for c, p in peak.items() if p},
                                  "int", "peak context tokens", "day", marks)
    return found


def kpis(evidence: dict[str, Any]) -> list[tuple[str, str, str]]:
    arena, perf = evidence["arena"], evidence["engine"].get("perf") or {}
    delta = arena.get("deltas", {}).get("C3_vs_C0", {})
    cond = arena.get("by_condition", {})
    def d(name: str, kind: str) -> str:
        entry = delta.get(name) or {}
        value = entry.get("relative") if kind == "rel" else entry.get("diff")
        return fmt(value, kind) if value is not None else "n/a"
    cps = [fmt((cond.get(c) or {}).get("cost_per_solved_usd"), "usd") for c in ("C0", "C3")]
    tasks = (delta.get("pass_rate") or {}).get("tasks", 0)
    return [("Solved tasks, C3 vs C0", d("pass_rate", "pp"), f"paired over {tasks} tasks"),
            ("Runs breaking other repos", d("broke", "pp"), "C3 minus C0"),
            ("Iterations", d("iterations", "rel"), "mean turns, C3 vs C0"),
            ("Peak context", d("peak_context_tokens", "rel"), "largest prompt per run"),
            ("Total tokens", d("total_tokens", "rel"), "extraction LLM tokens = 0 (local indexing)"),
            ("Cost per solved task", f"{cps[1]} vs {cps[0]}", "C3 vs C0"),
            ("Brief latency at 256k vectors", f"P95 {fmt(perf.get('brief_p95_ms'), 'int')} ms", f"P50 {fmt(perf.get('brief_p50_ms'), 'int')} ms, daemon RSS {fmt(perf.get('daemon_rss_mb'), 'int')} MB")]


def condition_rows(arena: dict[str, Any]) -> list[list[str]]:
    rows = []
    for c in [c for c in ORDER if c in arena.get("by_condition", {})]:
        s = arena["by_condition"][c]
        tt = s["token_totals"]
        rows.append([NAMES[c], str(s["runs"]), fmt(s["pass_rate"], "pct"), fmt(s["broke_rate"], "pct"), fmt(mean(s, "iterations"), "int"),
                     fmt(s["iterations"]["median"], "int"), fmt(s["iterations"]["p95"], "int"), fmt(mean(s, "peak_context_tokens"), "int"),
                     fmt(mean(s, "mean_context_tokens"), "int"), fmt(tt["task_tokens_mean"], "int"), fmt(tt["task_plus_amortized_extraction_mean"], "int"),
                     fmt(tt["task_plus_full_extraction_mean"], "int"), fmt(mean(s, "extraction_local_tokens_indexed"), "int"),
                     fmt(mean(s, "extraction_wall_seconds"), "num"), fmt(s["cost_total_usd"], "usd"), fmt(s["cost_per_solved_usd"], "usd")])
    return rows


CONDITION_HEAD = ["Condition", "Runs", "Solved", "Broke repos", "Turns mean", "Turns median", "Turns P95", "Peak context", "Mean context",
                  "Task tokens", "+ amortized extraction", "+ full extraction", "Local tokens indexed", "Extraction s", "Cost", "Cost / solved"]


def task_rows(arena: dict[str, Any]) -> list[list[str]]:
    rows = []
    for row in arena.get("per_task", []):
        cells = [row["task"], row["category"], "✓" if row["prompt_hash_match"] else "✗"]
        for c in ("C0", "C3"):
            s = row.get(c)
            cells += ([("pass" if s["solved"] >= 0.5 else "fail") + (f" (F1 {s['answer_f1']:.2f})" if row["category"] == "D" else ""),
                       fmt(s["broke"], "pct"), fmt(s["iterations"], "int"), fmt(s["peak_context_tokens"], "int"),
                       fmt(s["total_tokens"] + s["extraction_llm_tokens"], "int"), fmt(s["cost_usd"], "usd"), f"{s['seconds']:.0f}s"]
                      if s else ["not run"] + [""] * 6)
        rows.append(cells)
    return rows


TASK_HEAD = ["Task", "Cat", "Same prompt"] + [f"{c} {h}" for c in ("C0", "C3") for h in ("result", "broke", "turns", "peak ctx", "tokens", "cost", "wall")]


def week_rows(week: dict[str, Any]) -> list[list[str]]:
    rows = []
    for day, entry in sorted(week.get("days", {}).items(), key=lambda kv: int(kv[0])):
        for c in ("L0", "L2", "L3"):
            s = entry.get(c)
            if not s:
                continue
            store = s.get("store_after") or {}
            size = f"{store.get('claims')} claims {store.get('claim_states', '')}" if "claims" in store else f"{store.get('notes_lines', 0)} notes, {store.get('notes_bytes', 0)} B"
            learned = s.get("learned") or {}
            rows.append([day, entry.get("theme", ""), NAMES[c], "pass" if s["passed"] else "fail", fmt(s.get("iterations"), "int"),
                         fmt(s.get("peak_context_tokens"), "int"), fmt(s.get("total_tokens"), "int"), fmt(s.get("extraction_llm_tokens"), "int"),
                         fmt(s.get("cumulative_tokens_with_learning"), "int"), fmt(s.get("instruction_tokens"), "int"),
                         f"{learned.get('op', '')}" + (f" (recommended {learned.get('recommended')})" if learned.get("recommended") else ""), size])
    return rows


WEEK_HEAD = ["Day", "Theme", "Condition", "Result", "Turns", "Peak ctx", "Task tokens", "Learning LLM tokens", "Cumulative tokens",
             "Instruction tokens", "Knowledge write", "Store after"]


def limitations(evidence: dict[str, Any]) -> list[str]:
    arena, perf = evidence["arena"], evidence["engine"].get("perf") or {}
    found = [f"Arena data source: {arena['source']} with {arena['runs']} completed runs; models reported: {', '.join(arena.get('models', [])) or 'none'}.",
             "Exploratory, not confirmatory: arena/PREREGISTRATION.md was not frozen before these runs, so they are not the M8 A1 evidence (PLAN 7.4).",
             "One attempt per (task, condition) unless stated, on one Windows machine; small task counts make intervals wide.",
             "Runs executed in parallel (see `jobs` in each record), so wall-clock seconds include contention; tokens, turns and cost are unaffected.",
             "Instruction tokens are estimated as UTF-8 bytes / 4; the exact effect shows in initial context (C3 minus C0 includes the MCP tool schemas).",
             "omni_context_tokens attributes each turn's measured context growth to that turn's tool results by character share; it is an estimate.",
             "Category D counts as solved only with answer F1 = 1.0; partial answers still contribute their F1 in the tables.",
             "User-level Claude Code settings, plugins and hooks are excluded from every condition (--setting-sources project,local).",
             "The workweek lessons are written by the agent in a reflection turn; their LLM tokens are counted as learning cost for L2 and L3.",
             "Day 4 notes and the conflicting rule are fixed text supplied by the harness, identical for L2 and L3.",
             "Exploratory run 2026-12-01 only (fixed before the confirmatory design): A1's hidden check required renaming `total` in place, while Acme's global rule (surfaced by the C3 brief) "
             "says event fields are never renamed in place; the C3 agent followed the rule and kept both fields (see the A1 C3 record's final message).",
             "Exploratory run 2026-12-01 only (all conditions now have every repository open): the brief names dependents with repository-relative paths (e.g. billing-worker/worker/handlers.py), not the "
             "on-disk location of the other repositories, so a C3 agent with one repository open could see but not edit the consumers.",
             "Workweek reviewer policy: when OmniGraph flagged a new lesson as conflicting, the harness chose REJECT; on days 3-5 that kept "
             "the corrected 30-day lesson out even though the old 90-day claim was already stale (SUPERSEDE would have been right).",
             "233 runs returned the account usage-limit message without running; they are marked infrastructure_failure and excluded.",
             "C3/L3 runs made before the environment-resolution fix (caf2bb2) returned empty briefs; they are marked infrastructure_failure "
             "with the reason and rerun, and are excluded from every number here."]
    if perf.get("sync_10_files_s", 0) > 5:
        found.append(f"P2.sync10 measured {perf['sync_10_files_s']:.1f} s on the first, cold-cache sync of the perf run (warm repeats measured 1.2 s); it fails the 5 s goal as measured.")
    if evidence["arena"]["prompt_hash_mismatches"]:
        found.append(f"Prompt hash mismatches: {evidence['arena']['prompt_hash_mismatches']}.")
    return found


def table_html(head: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "<p class='muted'>No data yet.</p>"
    return ("<div class='scroll'><table><thead><tr>" + "".join(f"<th>{escape(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


def table_md(head: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "_No data yet._\n"
    clean = [[str(c).replace("|", "/") for c in r] for r in rows]
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in clean]) + "\n"


def receipt_html(item: dict[str, Any]) -> str:
    def side(name: str) -> str:
        card = item[name]
        receipts = "".join(f"<p class='muted'>{escape(r['tool'])} (turn {r['turn']})</p><pre>{escape(r['text'])}</pre>" for r in card.get("receipts", []))
        return (f"<div class='side'><h3>{escape(NAMES[name])}</h3><p>{'solved' if card['solved'] else 'not solved'} · {fmt(card['iterations'], 'int')} turns · "
                f"peak context {fmt(card['peak_context_tokens'], 'int')} · {fmt(card['total_tokens'], 'int')} tokens · {fmt(card['cost_usd'], 'usd')}</p>"
                f"<p class='muted'>Tools: {escape(' → '.join(card['tools'][:30]))}</p>{receipts}"
                f"<details><summary>Final diff</summary><pre>{escape(card['diff'] or '(no changes)')}</pre></details>"
                f"<details><summary>Final message</summary><pre>{escape(card['final_message'])}</pre></details></div>")
    return (f"<details class='receipt'><summary><b>{escape(item['label'])}</b>: task {escape(item['task'])} ({escape(item['kind'])})</summary>"
            f"<p>Same prompt for both: {'✓ sha256 match' if item['prompt_hash_match'] else '✗ mismatch'}</p><pre>{escape(item['prompt'])}</pre>"
            f"<div class='pair'>{side('C0')}{side('C3')}</div></details>")


CSS = """body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;color:#191919;background:#f6f6f4;margin:0;color-scheme:light}
main{max-width:1180px;margin:0 auto;padding:24px}h1{font-size:26px;margin:0 0 4px}.muted{color:#666}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:20px 0}
.kpi{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 2px #0001}.kpi b{display:block;font-size:22px;margin:6px 0}.kpi span{font-size:12px;color:#666}
.tabs input{display:none}.tabs label{display:inline-block;padding:8px 14px;margin:0 4px 8px 0;border-radius:8px;background:#e9e9e6;cursor:pointer}
.tabs input:checked+label{background:#191919;color:#fff}.panel{display:none}""" + "".join(f"#t{i}:checked~#p{i}" + ("," if i < 7 else "") for i in range(8)) + """{display:block}
.card{background:#fff;border-radius:10px;padding:16px;margin:12px 0;box-shadow:0 1px 2px #0001}svg{width:100%;height:auto}.scroll{overflow-x:auto}
table{border-collapse:collapse;font-size:12px;width:100%}th,td{border-bottom:1px solid #e6e6e6;padding:6px 8px;text-align:left;white-space:nowrap}th{background:#fafafa;position:sticky;top:0}
pre{white-space:pre-wrap;background:#f6f6f4;padding:10px;border-radius:6px;font-size:11px;max-height:320px;overflow:auto}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.receipt{background:#fff;border-radius:10px;padding:12px;margin:10px 0}.banner{background:#fff4d6;border-radius:8px;padding:10px 14px;margin:10px 0}"""


def html(evidence: dict[str, Any], svgs: dict[str, str]) -> str:
    arena, week, engine = evidence["arena"], evidence["longitudinal"], evidence["engine"]
    banner = "" if arena["runs"] >= 20 else f"<div class='banner'>Partial evidence: {arena['runs']} paired-arena runs so far ({escape(arena['source'])}). Numbers update after every stage.</div>"
    goals = [[g["goal"], g["status"], g["value"][:120], g["title"]] for g in engine.get("goals", [])]
    tabs = [("Overview", f"<div class='card'>{svgs['pass']}</div><div class='card'>{svgs['broke']}</div><div class='card'>{table_html(CONDITION_HEAD, condition_rows(arena))}</div>"),
            ("Iterations & context", f"<div class='card'>{svgs['iterations']}</div><div class='card'>{svgs['context']}</div><div class='card'>{svgs['tokens']}</div>"),
            ("Engine", f"<div class='card'>{svgs['retrieval']}</div><div class='card'>{svgs['ablation']}</div><div class='card'><h2>Goals ({escape(str(engine.get('goals_report')))} from {escape(str(engine.get('source')))})</h2>{table_html(['Goal', 'Status', 'Value', 'Title'], goals)}</div>"),
            ("5-day workweek", f"<div class='card'>{svgs['week']}</div><div class='card'>{svgs['week_context']}</div><div class='card'>{table_html(WEEK_HEAD, week_rows(week))}</div>"),
            ("Task by task", f"<div class='card'>{table_html(TASK_HEAD, task_rows(arena))}</div>"),
            ("Receipts", "".join(receipt_html(r) for r in evidence["receipts"]) or "<p class='muted'>No paired runs yet.</p>"),
            ("Glossary", "<div class='card'>" + "".join(f"<p><b>{escape(n)}</b>: {escape(t)}</p>" for n, t in GLOSSARY) + "</div>"),
            ("Limitations", "<div class='card'><ul>" + "".join(f"<li>{escape(x)}</li>" for x in limitations(evidence)) + "</ul></div>")]
    nav = "".join(f"<input type='radio' name='tab' id='t{i}'{' checked' if i == 0 else ''}><label for='t{i}'>{escape(n)}</label>" for i, (n, _) in enumerate(tabs))
    panels = "".join(f"<section class='panel' id='p{i}'>{body}</section>" for i, (_, body) in enumerate(tabs))
    strip = "".join(f"<div class='kpi'>{escape(a)}<b>{escape(b)}</b><span>{escape(c)}</span></div>" for a, b, c in kpis(evidence))
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>OmniGraph v2: empirical proof</title><style>{CSS}</style></head><body><main><h1>OmniGraph v2: does it help an IDE agent?</h1>"
            f"<p class='muted'>Commit {escape(evidence['commit'])} · generated {escape(evidence['generated_at'])} · API spend ${evidence['spent_usd']:.2f} · "
            f"engine results {escape(str(engine.get('commit')))} · all numbers computed from JSON/JSONL produced on this machine</p>{banner}"
            f"<div class='kpis'>{strip}</div><div class='tabs'>{nav}{panels}</div></main></body></html>")


def markdown(evidence: dict[str, Any]) -> str:
    arena, week, engine = evidence["arena"], evidence["longitudinal"], evidence["engine"]
    retrieval = engine.get("retrieval", {})
    rows = [[s, fmt(retrieval[s]["all"].get("ndcg@10")), fmt(retrieval[s]["all"].get("recall@20")), fmt(retrieval[s]["all"].get("mrr")),
             fmt((retrieval[s].get("ood") or {}).get("silence"))] for s in ("N0", "N1", "N2", "v2", "A1", "A2", "A3", "A4") if s in retrieval]
    hyp = [[h["id"], "yes" if h["pass"] else "no", fmt(h["detail"].get("first")), fmt(h["detail"].get("second")), fmt(h["detail"].get("diff")),
            fmt(h["detail"].get("lower")), fmt(h["detail"].get("p")), str(h["detail"].get("tasks"))] for h in arena.get("hypotheses", [])]
    parts = [f"# OmniGraph v2: empirical proof (executive report)\n\nCommit `{evidence['commit']}` · generated {evidence['generated_at']} · API spend "
             f"${evidence['spent_usd']:.2f} · arena source `{arena['source']}` ({arena['runs']} runs). Every number below is computed by "
             "`scripts/collect_evidence.py` from JSON/JSONL files produced on this machine.\n",
             "## Headline\n\n" + table_md(["Measure", "Value", "Note"], [list(k) for k in kpis(evidence)]),
             "## With vs. without OmniGraph, by condition\n\n![pass](charts/pass.svg)\n\n" + table_md(CONDITION_HEAD, condition_rows(arena)),
             "## Arena hypotheses H1–H8\n\n" + table_md(["H", "Pass", "C3", "Baseline", "Diff", "95% lower", "Wilcoxon p", "Tasks"], hyp),
             "## Iterations, context and tokens\n\n![iterations](charts/iterations.svg)\n\n![context](charts/context.svg)\n\n![tokens](charts/tokens.svg)\n",
             "## Engine ground truth\n\n![retrieval](charts/retrieval.svg)\n\n![ablation](charts/ablation.svg)\n\n" +
             table_md(["System", "nDCG@10", "Recall@20", "MRR", "OOD silence"], rows) + "\nScale perf: " + json.dumps(engine.get("perf")) + "\n",
             "## Five-day workweek\n\n![week](charts/week.svg)\n\n![week context](charts/week_context.svg)\n\n" + table_md(WEEK_HEAD, week_rows(week)),
             "## Task by task (C0 vs C3)\n\n" + table_md(TASK_HEAD, task_rows(arena)),
             "## Receipts\n\n" + "\n".join(f"- **{r['label']}**: task {r['task']} ({r['kind']}); C0 {('solved' if r['C0']['solved'] else 'not solved')}, "
                                          f"{fmt(r['C0']['total_tokens'], 'int')} tokens; C3 {('solved' if r['C3']['solved'] else 'not solved')}, "
                                          f"{fmt(r['C3']['total_tokens'], 'int')} tokens. Open the HTML report for traces and diffs." for r in evidence["receipts"]) + "\n",
             "## Glossary\n\n" + "\n".join(f"- **{n}**: {t}" for n, t in GLOSSARY) + "\n",
             "## Limitations and threats to validity\n\n" + "\n".join(f"- {x}" for x in limitations(evidence)) + "\n",
             "## Reproduce\n\n```powershell\nuv run python arena/run.py --model <model> --conditions C0,C3 --attempts 1 --jobs 3 --out arena/results.jsonl\n"
             "uv run python arena/longitudinal.py --model <model> --out arena/longitudinal.jsonl\nuv run python arena/analyze.py\n"
             "uv run python scripts/collect_evidence.py\nuv run python scripts/build_proof_report.py\n```\n"]
    return "\n".join(parts)


def brief(evidence: dict[str, Any]) -> str:
    arena, week = evidence["arena"], evidence["longitudinal"]
    done, planned = evidence.get("completed", {}), evidence.get("planned", {})
    final_day = max((int(d) for d in week.get("days", {})), default=0)
    day5 = week.get("days", {}).get(str(final_day), {})
    outcome = ", ".join(f"{c} {'pass' if day5[c]['passed'] else 'fail'} ({fmt(day5[c].get('cumulative_tokens_with_learning'), 'int')} cumulative tokens)"
                        for c in ("L0", "L2", "L3") if c in day5) or "not run"
    return "\n".join([
        "# Morning brief", "",
        f"- Commit: `{evidence['commit']}`; models: {', '.join(arena.get('models', [])) or 'n/a'}; run window: {evidence.get('window')}.",
        f"- API spend: ${evidence['spent_usd']:.2f} of the $25.00 cap.",
        f"- Runs completed: pilot {done.get('pilot', 0)}/{planned.get('pilot')}, workweek {done.get('longitudinal', 0)}/{planned.get('longitudinal')}, "
        f"arena {done.get('arena', 0)} (C0+C3 one attempt: {planned.get('arena_c0_c3_one_attempt')}; full design: {planned.get('arena_full')}).", "",
        "## Scorecard (C3 with OmniGraph vs C0 without)", "", table_md(["Measure", "Value", "Note"], [list(k) for k in kpis(evidence)]),
        f"Five-day workweek, day {final_day}: {outcome}.", "",
        "## Open", "", "- `reports/omni-empirical-proof.html` (interactive report)", "- `reports/EXECUTIVE_REPORT.md`", "- `arena/report.md` (H1–H8)", "",
        "## Resume", "", "Stage 3 stopped when the account usage limit was reached during attempt 2, past the 8-hour wall budget. One command finishes attempts 2-3:", "",
        "```powershell", "uv run python arena/run.py --model claude-sonnet-5-5 --conditions C0,C1,C2,C3 --attempts 3 --jobs 3 --max-cost-usd 25 --out arena/results.jsonl",
        "```", "", "Completed runs are skipped; the cost cap counts every `arena/*.jsonl` file; a usage-limit reply stops the run and is retried next time.", ""])


def main() -> None:
    evidence = json.loads((REPORTS / "evidence.json").read_text(encoding="utf-8"))
    svgs = charts(evidence)
    (REPORTS / "charts").mkdir(parents=True, exist_ok=True)
    for name, svg in svgs.items():
        (REPORTS / "charts" / f"{name}.svg").write_text(svg, encoding="utf-8")
    (REPORTS / "omni-empirical-proof.html").write_text(html(evidence, svgs), encoding="utf-8")
    (REPORTS / "EXECUTIVE_REPORT.md").write_text(markdown(evidence), encoding="utf-8")
    (REPORTS / "MORNING_BRIEF.md").write_text(brief(evidence), encoding="utf-8")
    print(REPORTS / "omni-empirical-proof.html")


if __name__ == "__main__":
    main()
