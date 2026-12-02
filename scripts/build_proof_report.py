import json
import re
import sys
from html import escape
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_sections import (
    CONDITION_HEAD,
    TASK_HEAD,
    arena_charts,
    case_html,
    condition_rows,
    engine_charts,
    filters,
    hypothesis_cards,
    kpis,
    limitations,
    storyboard,
    table,
    task_rows,
    week_charts,
)
from report_text import (
    DAY_TEXT,
    LATEST_CHANGES,
    TESTS_NOTE,
    bottom_line,
    callouts,
    cond,
    day_outcome,
    diagnosis,
    drivers,
    fmt,
    hypothesis_card,
    not_tested,
    payoff,
    plain_rows,
    plain_words,
)

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
SECTIONS = [("verdict", "Verdict"), ("setup", "Experiment setup"), ("arena", "Arena results"), ("hypotheses", "Hypotheses"),
            ("tokens", "Tokens & context"), ("week", "5-day workweek"), ("engine", "Engine & scale"), ("tasks", "Task by task"),
            ("cases", "Case studies"), ("glossary", "Glossary"), ("limits", "Limitations")]
GLOSSARY = [
    ("nDCG@10", "How well the top 10 search results are ordered, weighting the first positions most (1.0 = every relevant item on top). It decides whether the agent sees the right code first."),
    ("Recall@20", "Share of all relevant items found in the top 20. Missing items cannot be used, however well the rest is ranked."),
    ("MRR", "Average of 1/rank of the first relevant result (1.0 = always first): how fast the first useful hit appears."),
    ("Out-of-domain silence", "For questions the code base cannot answer, the share of briefs that return nothing instead of plausible noise. Higher is better."),
    ("Turns", "Model round trips the agent needed. Fewer turns usually means less searching and a faster answer."),
    ("Peak prompt size", "The largest prompt the model saw in a run (input + cache-read + cache-write tokens on the biggest turn). It drives cost and the risk of losing details."),
    ("Total vs non-cached tokens", "Total counts every token, including cheap cached re-reads; non-cached excludes those. Both are shown because they answer different cost questions."),
    ("Extraction accountability", "Tokens spent preparing knowledge before a task. OmniGraph indexing is local (tree-sitter + ONNX), so it costs 0 LLM tokens; lessons the LLM writes in the workweek are counted."),
    ("Cost per solved task", "API dollars of a condition divided by the tasks it solved. A cheap condition that solves less can still cost more per solution."),
    ("Bootstrap 95% interval", "Range of the average difference over 10,000 resamples of the tasks. If the whole interval is above zero, the improvement is unlikely to be luck."),
    ("Wilcoxon p", "Paired test over tasks: the chance of a difference this consistent if both conditions were equal. Small samples make it large; read it with the interval."),
    ("AST staleness", "When the code a learned fact is anchored to changes its syntax tree, the fact is marked stale instead of being shown as current truth."),
]
CSS = """:root{color-scheme:light}body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;color:#191919;background:#f6f6f4;margin:0;line-height:1.45}
nav{position:sticky;top:0;z-index:5;background:#191919;padding:8px 16px;display:flex;flex-wrap:wrap;gap:4px}nav a{color:#eee;text-decoration:none;font-size:13px;padding:4px 8px;border-radius:6px}
nav a:hover{background:#333}main{max-width:1180px;margin:0 auto;padding:16px 24px 60px}section{scroll-margin-top:56px}h1{font-size:26px;margin:16px 0 4px}h2{margin:32px 0 8px}
.muted{color:#666}.card{background:#fff;border-radius:10px;padding:16px;margin:12px 0;box-shadow:0 1px 2px #0001}svg{width:100%;height:auto}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}.kpi{background:#fff;border-radius:10px;padding:14px;border:1px solid #e3e3e3}
.kpi.good{background:#eaf7ee;border-color:#bfe3c9}.kpi.bad{background:#fdeeee;border-color:#f1c4c4}.kpi.neutral{background:#fff7e0;border-color:#efdca2}.kpi b{display:block;font-size:21px;margin:4px 0}.kpi span{font-size:12px;color:#555}
.verdict li{margin:4px 0}.callout{background:#f0edfc;border:1px solid #d9d1f7;padding:12px 14px;border-radius:8px;margin-top:10px;font-size:14px}
.setup{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px}.setup div{background:#fafafa;border-radius:8px;padding:10px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}.hyp{background:#fdf3f3;border-radius:10px;padding:16px;border:1px solid #f1c4c4}.hyp.pass{background:#f0f9f2;border-color:#bfe3c9}.hyp h3{font-size:15px;margin:8px 0}
.pill{display:inline-block;padding:4px 10px;border-radius:99px;font-size:12px;font-weight:600;background:#eee}.pill.good{background:#dff3e5;color:#1d6b35}.pill.bad{background:#fbe1e1;color:#9b2222}.pill.neutral{background:#fff2cc;color:#7a5a00}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:12px;width:100%}th,td{border-bottom:1px solid #e6e6e6;padding:6px 8px;text-align:left;vertical-align:top}th{background:#fafafa}
table.mini{width:auto;margin:6px 0}.filters button{margin:0 6px 6px 0;padding:5px 10px;border:1px solid #ccc;background:#fff;border-radius:6px;cursor:pointer}.filters button.on{background:#191919;color:#fff}
.timeline{border-left:3px solid #6a4ce2;margin-left:14px}.step{display:flex;gap:12px;margin:0 0 16px -16px}.dot{min-width:28px;height:28px;border-radius:50%;background:#6a4ce2;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700}
.case{background:#fff;border-radius:10px;padding:14px;margin:12px 0}.diag{font-weight:600}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.side{background:#fafafa;border-radius:8px;padding:10px;min-width:0}
pre{white-space:pre-wrap;background:#f3f3f0;padding:10px;border-radius:6px;font-size:11px;max-height:340px;overflow:auto}.diff .add{color:#1d6b35;background:#e6f6ea;display:block}.diff .del{color:#9b2222;background:#fbeaea;display:block}
.chips{display:flex;flex-wrap:wrap;gap:4px;margin:6px 0}.chip{font-size:11px;padding:4px 8px;border-radius:5px;background:#eee}.chip.explore{background:#ffe9c7}.chip.omni{background:#e6defc}.chip.edit{background:#dff3e5}
@media(max-width:800px){.pair{grid-template-columns:1fr}}"""
SCRIPT = """document.querySelectorAll('.filters button').forEach(function(b){b.addEventListener('click',function(){
document.querySelectorAll('.filters button').forEach(function(x){x.classList.remove('on')});b.classList.add('on');var f=b.dataset.filter;
document.querySelectorAll('#task-table tbody tr').forEach(function(r){var show=f==='all'||(f.indexOf('cat:')===0?r.dataset.cat===f.slice(4):r.dataset.badge===f);r.style.display=show?'':'none'})})});"""


def chart(svgs: dict[str, str], notes: dict[str, str], name: str) -> str:
    note = notes.get(name)
    return f"<div class='card'>{svgs[name]}" + (f"<div class='callout'><b>What this shows &amp; why it matters.</b> {escape(note)}</div>" if note else "") + "</div>"


def setup_card(evidence: dict[str, Any]) -> str:
    dry = evidence.get("dry_run", {})
    items = [("Without OmniGraph (C0)", "All five Acme repositories open; the agent uses its own search and read tools."),
             ("Static rules file (C2)", "Same five repositories plus a CLAUDE.md that pastes every rule and knowledge file."),
             ("With OmniGraph (C3)", "Same five repositories plus the OmniGraph MCP server (Acme pre-indexed, one gotcha learned) and a short instruction."),
             ("Same prompt, verified", f"Every condition gets the byte-identical prompt; its sha256 is stored with each run (dry run: {dry.get('records', 0)} records, "
                                       f"{len(dry.get('prompt_hash_mismatches', []))} mismatches)."),
             ("Extraction accounting", "OmniGraph indexing runs locally (tree-sitter + ONNX) and costs 0 LLM tokens; in the workweek, the LLM turns that write lessons "
                                       "are counted for the CLAUDE.md and OmniGraph variants."),
             ("Workweek (L0 / L2 / L3)", "Five days of related tasks: a stateless agent, an agent with a CLAUDE.md that grows every day, and an agent with OmniGraph memory.")]
    return "<div class='setup'>" + "".join(f"<div><b>{escape(a)}</b><br>{escape(b)}</div>" for a, b in items) + "</div>"


def plain_html(evidence: dict[str, Any]) -> str:
    head, rows = plain_rows(evidence)
    changes = "".join(f"<li><b>{escape(a)}.</b> {escape(b)}</li>" for a, b in LATEST_CHANGES)
    missing = "".join(f"<li>{escape(x)}</li>" for x in not_tested(evidence)) or "<li>Nothing open.</li>"
    return (f"<div class='card plain'><h3>In plain terms</h3><p class='muted'>What changed in the latest rounds:</p><ol>{changes}</ol>"
            f"<p>{escape(TESTS_NOTE)}</p><p>Real agent runs (Claude Sonnet doing actual coding tasks, judged by hidden tests), same tasks in every column:</p>"
            f"{table(head, [[escape(c) for c in r] for r in rows])}<p><b>In plain words:</b> {escape(plain_words(evidence))}</p>"
            f"<p class='muted'>Not tested yet:</p><ul>{missing}</ul></div>")


def verdict_html(evidence: dict[str, Any]) -> str:
    def block(title: str, items: list[str]) -> str:
        return f"<h3>{escape(title)}</h3><ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"
    strip = "".join(f"<div class='kpi {s}'>{escape(a)}<b>{escape(b)}</b><span>{escape(c)}</span></div>" for a, b, c, s in kpis(evidence))
    return (f"{plain_html(evidence)}<div class='kpis'>{strip}</div><div class='card verdict'>{block('Bottom line', bottom_line(evidence))}"
            f"{block('Why it happened', drivers(evidence))}{block('When OmniGraph pays off, and when it does not', payoff(evidence))}</div>")


def sections_html(evidence: dict[str, Any], svgs: dict[str, str]) -> dict[str, str]:
    arena, engine, notes = evidence["arena"], evidence["engine"], callouts(evidence)
    rows, attrs = task_rows(arena)
    goals = [[escape(g["goal"]), escape(g["status"]), escape(g["value"][:120]), escape(g["title"])] for g in engine.get("goals", [])]
    return {"verdict": verdict_html(evidence), "setup": f"<div class='card'>{setup_card(evidence)}</div>",
            "arena": chart(svgs, notes, "pass") + chart(svgs, notes, "broke") + f"<div class='card'>{table(CONDITION_HEAD, condition_rows(arena))}</div>",
            "hypotheses": hypothesis_cards(arena),
            "tokens": chart(svgs, notes, "iterations") + chart(svgs, notes, "context") + chart(svgs, notes, "tokens"),
            "week": f"<div class='card'>{storyboard(evidence['longitudinal'])}</div>" + chart(svgs, notes, "week") + chart(svgs, notes, "week_context"),
            "engine": chart(svgs, notes, "retrieval") + chart(svgs, notes, "ablation")
                      + f"<div class='card'><h3>Scale performance (256k vectors)</h3><pre>{escape(json.dumps(engine.get('perf'), indent=1))}</pre>"
                      + f"<h3>Engine goals</h3>{table(['Goal', 'Status', 'Value', 'Title'], goals)}</div>",
            "tasks": f"<div class='card'>{filters(arena)}<div id='task-table'>{table(TASK_HEAD, rows, attrs)}</div></div>",
            "cases": "".join(case_html(item) for item in evidence["receipts"]) or "<p class='muted'>No paired runs yet.</p>",
            "glossary": "<div class='card'>" + "".join(f"<p><b>{escape(n)}</b>: {escape(t)}</p>" for n, t in GLOSSARY) + "</div>",
            "limits": "<div class='card'><ul>" + "".join(f"<li>{escape(x)}</li>" for x in limitations(evidence)) + "</ul></div>"}


def html(evidence: dict[str, Any], svgs: dict[str, str]) -> str:
    parts = sections_html(evidence, svgs)
    nav = "".join(f"<a href='#{k}'>{escape(v)}</a>" for k, v in SECTIONS)
    body = "".join(f"<section id='{k}'><h2>{escape(v)}</h2>{parts[k]}</section>" for k, v in SECTIONS)
    meta = (f"Commit {escape(evidence['commit'])} · generated {escape(evidence['generated_at'])} · API spend for these runs ${evidence['spent_usd']:.2f} · "
            f"engine results {escape(str(evidence['engine'].get('commit')))} · every number is computed from JSON/JSONL produced on this machine")
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>OmniGraph: does it help an IDE agent?</title><style>{CSS}</style></head><body><nav>{nav}</nav><main>"
            f"<h1>OmniGraph: does it help an IDE agent?</h1><p class='muted'>{meta}</p>{body}</main><script>{SCRIPT}</script></body></html>")


def table_md(head: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return "_No data yet._\n"
    clean = [[str(c).replace("|", "/").replace("\n", " ") for c in r] for r in rows]
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in clean]) + "\n"


def strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')


def plain_md(evidence: dict[str, Any]) -> str:
    head, rows = plain_rows(evidence)
    changes = "\n".join(f"{i}. **{a}.** {b}" for i, (a, b) in enumerate(LATEST_CHANGES, 1))
    missing = "\n".join(f"- {x}" for x in not_tested(evidence)) or "- Nothing open."
    return (f"## In plain terms\n\nWhat changed in the latest rounds:\n\n{changes}\n\n{TESTS_NOTE}\n\n"
            "Real agent runs (Claude Sonnet doing actual coding tasks, judged by hidden tests), same tasks in every column:\n\n"
            f"{table_md(head, rows)}\n**In plain words:** {plain_words(evidence)}\n\n**Not tested yet:**\n\n{missing}\n")


def week_day_md(day: str, entry: dict[str, Any]) -> str:
    rows = [[cond(c), "pass" if entry[c]["passed"] else "fail", fmt(entry[c].get("iterations"), "int"), fmt(entry[c].get("peak_context_tokens"), "int"),
             fmt(entry[c].get("instruction_tokens"), "int"), fmt(entry[c].get("cumulative_tokens_with_learning"), "int")] for c in ("L0", "L2", "L3") if c in entry]
    return (f"### Day {day}: {str(entry.get('theme', '')).capitalize()}\n\n{DAY_TEXT.get(day, '')}\n\n{day_outcome(day, entry)}\n\n"
            + table_md(["Condition", "Result", "Turns", "Peak prompt", "Instruction tokens", "Cumulative tokens"], rows))


def markdown(evidence: dict[str, Any]) -> str:
    arena, week, notes = evidence["arena"], evidence["longitudinal"], callouts(evidence)
    rows, _ = task_rows(arena)
    hyp = [f"- **{h['id']} {'PASS' if h['pass'] else 'FAIL'}: {c['question']}** Rule: {c['rule']} With OmniGraph {c['c3']}; {c['baseline']} ({c['interval']}). {c['takeaway']}"
           for h in arena.get("hypotheses", []) for c in [hypothesis_card(h)]]
    days = week.get("days", {})
    story = [week_day_md(d, days[d]) for d in sorted(days, key=int)]
    cases = [f"- **{i['label']}, task {i['task']}**: {diagnosis(i)}" for i in evidence["receipts"]]
    out = [f"# OmniGraph: does it help an IDE agent?\n\nCommit `{evidence['commit']}` · generated {evidence['generated_at']} · API spend ${evidence['spent_usd']:.2f}. "
           "Every number is computed by `scripts/collect_evidence.py` from files produced on this machine; the interactive version is `reports/omni-empirical-proof.html`.\n",
           plain_md(evidence),
           "## Verdict\n\n" + table_md(["Measure", "Value", "Note", "Direction"], [list(k) for k in kpis(evidence)]),
           "### Bottom line\n\n" + "\n".join(f"- {x}" for x in bottom_line(evidence)), "\n### Why it happened\n\n" + "\n".join(f"- {x}" for x in drivers(evidence)),
           "\n### When OmniGraph pays off\n\n" + "\n".join(f"- {x}" for x in payoff(evidence)),
           "\n## Experiment setup\n\n" + " ".join(strip_tags(setup_card(evidence)).split()),
           "\n## Arena results\n\n![solved](charts/pass.svg)\n\n" + notes.get("pass", "") + "\n\n![broke](charts/broke.svg)\n\n" + notes.get("broke", "") + "\n\n"
           + table_md(CONDITION_HEAD, [[strip_tags(c) for c in r] for r in condition_rows(arena)]),
           "## Hypotheses\n\n" + "\n".join(hyp),
           "\n## Tokens and context\n\n" + "\n\n".join(f"![{n}](charts/{n}.svg)\n\n{notes.get(n, '')}" for n in ("iterations", "context", "tokens")),
           "\n## Five-day workweek\n\n" + "\n".join(story) + "\n" + "\n\n".join(f"![{n}](charts/{n}.svg)\n\n{notes.get(n, '')}" for n in ("week", "week_context")),
           "\n## Engine and scale\n\n" + "\n\n".join(f"![{n}](charts/{n}.svg)\n\n{notes.get(n, '')}" for n in ("retrieval", "ablation"))
           + "\n\nScale: " + json.dumps(evidence["engine"].get("perf")),
           "\n## Task by task\n\n" + table_md(TASK_HEAD, [[strip_tags(c) for c in r] for r in rows]),
           "## Case studies\n\n" + "\n".join(cases), "\n## Glossary\n\n" + "\n".join(f"- **{n}**: {t}" for n, t in GLOSSARY),
           "\n## Limitations\n\n" + "\n".join(f"- {x}" for x in limitations(evidence)),
           "\n## Reproduce\n\n```powershell\nuv run python arena/run.py --model claude-sonnet-5-5 --conditions C0,C2,C3 --attempts 1 --jobs 3 --out arena/results.jsonl\n"
           "uv run python arena/longitudinal.py --model claude-sonnet-5-5 --out arena/longitudinal.jsonl\nuv run python scripts/collect_evidence.py\n"
           "uv run python scripts/build_proof_report.py\n```\n"]
    return "\n".join(out)


def brief(evidence: dict[str, Any]) -> str:
    done = evidence.get("completed", {})
    return "\n".join(["# Morning brief", "", f"- Commit `{evidence['commit']}`; model {', '.join(evidence['arena'].get('models', [])) or 'n/a'}; window {evidence.get('window')}.",
                      f"- API spend for these runs: ${evidence['spent_usd']:.2f}. Arena runs {done.get('arena', 0)} new + {done.get('arena_reused', 0)} reused; "
                      f"workweek {done.get('longitudinal', 0)}/15.", "", "## Verdict", "", *[f"- {x}" for x in bottom_line(evidence)], "",
                      table_md(["Measure", "Value", "Note", "Direction"], [list(k) for k in kpis(evidence)]),
                      "Open `reports/omni-empirical-proof.html`, `reports/EXECUTIVE_REPORT.md` and `arena/report.md`.", ""])


def main() -> None:
    evidence = json.loads((REPORTS / "evidence.json").read_text(encoding="utf-8"))
    svgs = engine_charts(evidence["engine"]) | arena_charts(evidence["arena"]) | week_charts(evidence["longitudinal"])
    (REPORTS / "charts").mkdir(parents=True, exist_ok=True)
    for name, svg in svgs.items():
        (REPORTS / "charts" / f"{name}.svg").write_text(svg, encoding="utf-8")
    (REPORTS / "omni-empirical-proof.html").write_text(html(evidence, svgs), encoding="utf-8")
    (REPORTS / "EXECUTIVE_REPORT.md").write_text(markdown(evidence), encoding="utf-8")
    (REPORTS / "MORNING_BRIEF.md").write_text(brief(evidence), encoding="utf-8")
    print(REPORTS / "omni-empirical-proof.html")


if __name__ == "__main__":
    main()
