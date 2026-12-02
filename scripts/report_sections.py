import sys
from html import escape
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_svg import grouped_bars, lines, stacked
from report_text import (
    ABLATIONS,
    CATEGORIES,
    DAY_TEXT,
    SYSTEMS,
    brief_text,
    cond,
    day_outcome,
    diagnosis,
    fmt,
    hypothesis_card,
    mean_of,
)

ORDER = ["C0", "C2", "C3"]
COLOR = {"C0": "#257de0", "C1": "#f47230", "C2": "#00b894", "C3": "#6a4ce2", "L0": "#257de0", "L2": "#00b894", "L3": "#6a4ce2",
         "N0": "#257de0", "N1": "#f47230", "N2": "#00b894", "v2": "#6a4ce2"}


def engine_charts(engine: dict[str, Any]) -> dict[str, str]:
    r = engine.get("retrieval", {})
    systems = [s for s in ("N0", "N1", "N2", "v2") if s in r]
    colors = {SYSTEMS[s]: COLOR[s] for s in systems}
    values = {(m, SYSTEMS[s]): (r[s]["all"].get(m.lower()), None, None) for m in ("nDCG@10", "Recall@20", "MRR") for s in systems
              if r[s]["all"].get(m.lower()) is not None}
    ablations = [s for s in ("v2", "A1", "A2", "A3", "A4") if s in r]
    return {"retrieval": grouped_bars("Retrieval quality vs baselines (test split)", ["nDCG@10", "Recall@20", "MRR"], [SYSTEMS[s] for s in systems],
                                      values, "num", "score", colors),
            "ablation": grouped_bars("nDCG@10 when one component is removed", [ABLATIONS[s] for s in ablations], ["nDCG@10"],
                                     {(ABLATIONS[s], "nDCG@10"): (r[s]["all"]["ndcg@10"], None, None) for s in ablations}, "num", "nDCG@10",
                                     {"nDCG@10": COLOR["v2"]})}


def group_summary(arena: dict[str, Any], group: str, condition: str) -> dict[str, Any]:
    if group == "All":
        return dict(arena["by_condition"].get(condition) or {})
    code = next(k for k, v in CATEGORIES.items() if v == group)
    return dict(arena.get("by_category", {}).get(code, {}).get(condition) or {})


def arena_charts(arena: dict[str, Any]) -> dict[str, str]:
    conditions = [c for c in ORDER if c in arena.get("by_condition", {})]
    colors = {cond(c): COLOR[c] for c in conditions}
    groups = ["All"] + [CATEGORIES[c] for c in sorted(arena.get("by_category", {}))]
    passed, broke = {}, {}
    for g in groups:
        for c in conditions:
            s = group_summary(arena, g, c)
            if s.get("runs"):
                passed[(g, cond(c))] = (s["pass_rate"], *s["pass_rate_ci95"])
                broke[(g, cond(c))] = (s["broke_rate"], None, None)
    metrics = [("Mean turns", "iterations", "mean"), ("Median turns", "iterations", "median"), ("Grep/Glob/Read calls", "exploration_tool_calls", "mean"),
               ("OmniGraph calls", "omni_tool_calls", "mean")]
    turns = {(label, cond(c)): (arena["by_condition"][c][key][stat] or 0.0, None, None) for label, key, stat in metrics for c in conditions}
    curves = arena.get("context_curves", {})
    kinds = (("input", "input_tokens"), ("cache write", "cache_creation_input_tokens"), ("cache read", "cache_read_input_tokens"),
             ("output", "output_tokens"), ("extraction LLM", "extraction_llm_tokens"))
    token_bars = [(cond(c), [(n, mean_of(arena["by_condition"][c], k)) for n, k in kinds],
                   f"· {fmt(arena['by_condition'][c].get('cost_per_solved_usd'), 'usd3')}/solved") for c in conditions]
    return {"pass": grouped_bars("Share of runs solved, by task type (95% bootstrap interval)", groups, list(colors), passed, "pct", "solved", colors),
            "broke": grouped_bars("Runs that broke another repository's tests", groups, list(colors), broke, "pct", "runs with breakage", colors),
            "iterations": grouped_bars("Turns and tool calls per run", [m[0] for m in metrics], list(colors), turns, "count", "per run", colors),
            "context": lines("Prompt size on each turn (mean; curves stop below 3 runs)",
                             {cond(c): [(p["turn"], p["mean"]) for p in curves[c]] for c in conditions if curves.get(c)}, "int", "tokens in context", "turn", None, colors),
            "tokens": stacked("Tokens per run by kind, with cost per solved task", token_bars if any(sum(v for _, v in p) for _, p, _ in token_bars) else [],
                              "int", "tokens per run")}


def week_charts(week: dict[str, Any]) -> dict[str, str]:
    days = week.get("days", {})
    order = sorted(days, key=int)
    present = [c for c in ("L0", "L2", "L3") if any(c in days[d] for d in order)]
    colors = {cond(c): COLOR[c] for c in present}

    def series(key: str) -> dict[str, list[tuple[int, float]]]:
        return {cond(c): [(int(d), float(days[d][c].get(key) or 0)) for d in order if c in days[d]] for c in present}

    marks = {cond(c): [bool(days[d][c]["passed"]) for d in order if c in days[d]] for c in present}
    return {"week": lines("Cumulative tokens incl. learning turns (hollow = task failed)", series("cumulative_tokens_with_learning"), "int", "tokens", "day", marks, colors),
            "week_context": lines("Peak prompt size per day (hollow = task failed)", series("peak_context_tokens"), "int", "tokens", "day", marks, colors)}


def delta_card(delta: dict[str, Any], name: str, label: str, kind: str, higher_better: bool, note: str) -> tuple[str, str, str, str]:
    entry = delta.get(name) or {}
    value = entry.get("relative") if kind == "rel" else entry.get("diff")
    if value is None:
        return (label, "n/a", note, "neutral")
    good = value > 0.02 if higher_better else value < -0.02
    bad = value < -0.02 if higher_better else value > 0.02
    return (label, fmt(value, kind), note, "good" if good else "bad" if bad else "neutral")


def kpis(evidence: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    arena, perf = evidence["arena"], evidence["engine"].get("perf") or {}
    delta = arena.get("deltas", {}).get("C3_vs_C0", {})
    cps = [(arena.get("by_condition", {}).get(c) or {}).get("cost_per_solved_usd") for c in ("C0", "C3")]
    base, mine = cps
    cost_state = "neutral" if base is None or mine is None else "good" if mine < base * 0.98 else "bad" if mine > base * 1.02 else "neutral"
    p95 = perf.get("brief_p95_ms")
    return [delta_card(delta, "pass_rate", "Tasks solved", "pp", True, "With minus Without OmniGraph · higher is better"),
            delta_card(delta, "broke", "Runs breaking other repos", "pp", False, "lower is better"),
            delta_card(delta, "iterations", "Turns per run", "rel", False, "lower is better"),
            delta_card(delta, "peak_context_tokens", "Peak prompt size", "rel", False, "lower is better"),
            delta_card(delta, "total_tokens", "Total tokens per run", "rel", False, "lower is better · local indexing adds 0 LLM tokens"),
            ("Cost per solved task", f"{fmt(cps[1], 'usd3')} vs {fmt(cps[0], 'usd3')}", "With vs Without · lower is better", cost_state),
            ("Brief latency, 256k vectors", f"P95 {fmt(p95, 'int')} ms", f"goal ≤ 250 ms · daemon {fmt(perf.get('daemon_rss_mb'), 'int')} MB",
             "neutral" if p95 is None else "good" if p95 <= 250 else "bad")]


def table(head: list[str], rows: list[list[str]], attrs: list[str] | None = None) -> str:
    if not rows:
        return "<p class='muted'>No data yet.</p>"
    body = "".join(f"<tr{(' ' + attrs[i]) if attrs else ''}>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for i, r in enumerate(rows))
    return "<div class='scroll'><table><thead><tr>" + "".join(f"<th>{escape(h)}</th>" for h in head) + f"</tr></thead><tbody>{body}</tbody></table></div>"


CONDITION_HEAD = ["Condition", "Runs", "Solved", "Broke another repo", "Turns", "Peak prompt", "Task tokens", "+ amortized extraction",
                  "+ full extraction", "Tokens indexed locally", "Total cost", "Cost per solved task"]


def condition_rows(arena: dict[str, Any]) -> list[list[str]]:
    rows = []
    for c in [c for c in ORDER if c in arena.get("by_condition", {})]:
        s = arena["by_condition"][c]
        tt = s["token_totals"]
        rows.append([escape(cond(c)), str(s["runs"]), fmt(s["pass_rate"], "pct"), fmt(s["broke_rate"], "pct"), f"{mean_of(s, 'iterations'):.1f}",
                     fmt(mean_of(s, "peak_context_tokens"), "int"), fmt(tt["task_tokens_mean"], "int"), fmt(tt["task_plus_amortized_extraction_mean"], "int"),
                     fmt(tt["task_plus_full_extraction_mean"], "int"), fmt(mean_of(s, "extraction_local_tokens_indexed"), "int"),
                     fmt(s["cost_total_usd"], "usd"), fmt(s["cost_per_solved_usd"], "usd3")])
    return rows


def hypothesis_cards(arena: dict[str, Any]) -> str:
    cards = []
    for h in arena.get("hypotheses", []):
        c = hypothesis_card(h)
        state = "pass" if h["pass"] else "fail"
        cards.append(f"<div class='hyp {state}'><span class='pill {'good' if h['pass'] else 'bad'}'>{'PASS' if h['pass'] else 'FAIL'}</span>"
                     f"<h3>{escape(h['id'])}: {escape(c['question'])}</h3><p class='muted'>Pass rule: {escape(c['rule'])}</p>"
                     f"<p>With OmniGraph: <b>{escape(c['c3'])}</b> · {escape(c['baseline'])}</p><p class='muted'>{escape(c['interval'])}</p>"
                     f"<p>{escape(c['takeaway'])}</p></div>")
    return "<div class='grid'>" + "".join(cards) + "</div>" if cards else "<p class='muted'>No paired runs yet.</p>"


TASK_HEAD = ["Task", "Type", "What the agent was asked", "Same prompt", "Result", "Without", "Static file", "With OmniGraph",
             "Δ turns", "Δ peak prompt", "Δ total tokens", "Δ cost $"]


def pill(text: str) -> str:
    return f"<span class='pill {({'Omni win': 'good', 'Omni loss': 'bad'}).get(text, 'neutral')}'>{escape(text)}</span>"


def task_rows(arena: dict[str, Any]) -> tuple[list[list[str]], list[str]]:
    rows, attrs = [], []
    for row in arena.get("per_task", []):
        cells = [f"<b>{escape(row['task'])}</b>", escape(CATEGORIES.get(row["category"], row["category"])), escape(row.get("prompt", "")),
                 "✓" if row["prompt_hash_match"] else "✗", pill(row.get("badge", ""))]
        for c in ("C0", "C2", "C3"):
            s = row.get(c)
            cells.append("—" if not s else ("pass" if s["solved"] >= 0.5 else "fail") + (" (reused)" if c in row.get("reused_conditions", []) else ""))
        d = row.get("delta") or {}
        cells += [f"{d['iterations']:+.0f}", f"{d['peak_context_tokens']:+,.0f}", f"{d['total_tokens']:+,.0f}", f"{d['cost_usd']:+.3f}"] if d else ["—"] * 4
        rows.append(cells)
        attrs.append(f"data-badge='{escape(row.get('badge', ''))}' data-cat='{escape(row['category'])}'")
    return rows, attrs


def filters(arena: dict[str, Any]) -> str:
    buttons = [("all", "All"), ("Omni win", "Omni wins"), ("Omni loss", "Omni losses"), ("Both pass", "Both pass"), ("Both fail", "Both fail")]
    buttons += [(f"cat:{c}", CATEGORIES[c]) for c in sorted({r["category"] for r in arena.get("per_task", [])})]
    return "<div class='filters'>" + "".join(f"<button data-filter='{escape(k)}'>{escape(v)}</button>" for k, v in buttons) + "</div>"


def day_table(entry: dict[str, Any]) -> str:
    rows = "".join(f"<tr><td>{escape(cond(c))}</td><td>{'✅ pass' if entry[c]['passed'] else '❌ fail'}</td><td>{fmt(entry[c].get('iterations'), 'int')}</td>"
                   f"<td>{fmt(entry[c].get('peak_context_tokens'), 'int')}</td><td>{fmt(entry[c].get('instruction_tokens'), 'int')}</td>"
                   f"<td>{fmt(entry[c].get('cumulative_tokens_with_learning'), 'int')}</td></tr>" for c in ("L0", "L2", "L3") if c in entry)
    return ("<table class='mini'><thead><tr><th>Condition</th><th>Result</th><th>Turns</th><th>Peak prompt</th><th>Instruction tokens</th>"
            f"<th>Cumulative tokens</th></tr></thead><tbody>{rows}</tbody></table>")


def storyboard(week: dict[str, Any]) -> str:
    days = week.get("days", {})
    if not days:
        return "<p class='muted'>The workweek has not run yet.</p>"
    steps = [f"<div class='step'><div class='dot'>{escape(d)}</div><div><h3>Day {escape(d)}: {escape(str(days[d].get('theme', '')).capitalize())}</h3>"
             f"<p>{escape(DAY_TEXT.get(d, ''))}</p><p class='muted'>{escape(day_outcome(d, days[d]))}</p>{day_table(days[d])}</div></div>"
             for d in sorted(days, key=int)]
    return "<div class='timeline'>" + "".join(steps) + "</div>"


def diff_html(text: str) -> str:
    out = []
    for line in (text or "(no changes)").splitlines():
        kind = "add" if line.startswith("+") and not line.startswith("+++") else "del" if line.startswith("-") and not line.startswith("---") else ""
        out.append(f"<span class='{kind}'>{escape(line)}</span>")
    return "<pre class='diff'>" + "\n".join(out) + "</pre>"


def tool_kind(tool: str) -> str:
    if tool.startswith("mcp__omni"):
        return "omni"
    return "explore" if tool in {"Grep", "Glob", "Read", "LS"} else "edit" if tool in {"Edit", "Write", "MultiEdit", "Bash"} else ""


def timeline(tools: list[str]) -> str:
    return "<div class='chips'>" + "".join(f"<span class='chip {tool_kind(t)}'>{i + 1}. {escape(t.replace('mcp__omni__', ''))}</span>"
                                           for i, t in enumerate(tools[:30])) + "</div>"


def case_side(card: dict[str, Any], title: str) -> str:
    briefs = "".join(f"<details><summary>OmniGraph {escape(r['tool'].replace('mcp__omni__', ''))} output (turn {r['turn']})</summary>"
                     f"<pre>{escape(brief_text(r['text']))}</pre></details>" for r in card.get("receipts", []))
    stats = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in (("Turns", fmt(card["iterations"], "int")), ("Peak prompt", fmt(card["peak_context_tokens"], "int")),
                                                                      ("Total tokens", fmt(card["total_tokens"], "int")), ("Cost", fmt(card["cost_usd"], "usd")),
                                                                      ("Wall time", f"{fmt(card['seconds'], 'int')} s")))
    return (f"<div class='side'><h4>{escape(title)} · {'✅ solved' if card['solved'] else '❌ not solved'}</h4><table class='mini'>{stats}</table>"
            f"{timeline(card['tools'])}{briefs}<details><summary>Code changes (diff)</summary>{diff_html(card['diff'])}</details>"
            f"<details><summary>Hidden check output</summary><pre>{escape(card.get('hidden_log', ''))}</pre></details></div>")


def case_html(item: dict[str, Any]) -> str:
    match = "same prompt ✓ sha256 match" if item["prompt_hash_match"] else "prompt mismatch"
    return (f"<div class='case'><h3>{escape(item['label'])}: task {escape(item['task'])}</h3><p class='diag'>{escape(diagnosis(item))}</p>"
            f"<p><span class='pill {'good' if item['prompt_hash_match'] else 'bad'}'>{match}</span></p><pre>{escape(item['prompt'])}</pre>"
            f"<div class='pair'>{case_side(item['C0'], 'Without OmniGraph')}{case_side(item['C3'], 'With OmniGraph')}</div></div>")


def limitations(evidence: dict[str, Any]) -> list[str]:
    arena, perf, done = evidence["arena"], evidence["engine"].get("perf") or {}, evidence.get("completed", {})
    found = [f"Exploratory, not confirmatory: arena/PREREGISTRATION.md was not frozen before these runs. Source: {arena['source']}; "
             f"model: {', '.join(arena.get('models', [])) or 'none'}.",
             "One attempt per task and condition, on one Windows machine; with 3–6 tasks per type, intervals are wide.",
             "Every condition opens the same five repositories and gets the same prompt; only the knowledge layer differs.",
             "Runs execute three at a time, so wall-clock seconds include contention; tokens, turns and cost are unaffected.",
             "Instruction tokens are estimated as UTF-8 bytes / 4; the measured first-turn prompt size includes the MCP tool schemas.",
             "Brief tokens are estimated by attributing each turn's measured context growth to that turn's tool results by character share.",
             "Architecture Q&A counts as solved only with answer F1 = 1.0; the F1 itself is in the tables.",
             "User-level Claude Code settings, plugins and hooks are excluded from every condition.",
             "Workweek lessons are written by the agent in a reflection turn; their LLM tokens are counted for the CLAUDE.md and OmniGraph variants.",
             "Workweek reviewer policy: a lesson that conflicts with a stale claim supersedes it; one that conflicts with a live claim is rejected."]
    if not evidence["longitudinal"].get("lean_brief_l3", False):
        found.append("The 5-day workweek's OmniGraph runs predate commit 38531ba, so they still include the old brief format (JSON with a "
                     "duplicated item list); the arena's With-OmniGraph runs use the new Markdown-only brief.")
    if done.get("arena_reused"):
        found.append(f"{done['arena_reused']} static-rules-file runs are reused from the 2026-12-01 exploratory run (that condition's workspace and "
                     "instruction did not change); A1, A2 and B2 were rerun because their prompt or judging changed.")
    if perf.get("sync_10_files_s", 0) > 5:
        found.append(f"Scale sync after 10 changed files measured {perf['sync_10_files_s']:.1f} s on a cold disk cache (warm repeats 1.2 s); "
                     "it fails the 5 s goal as measured.")
    return found
