import argparse
import json
import os
import sys
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any


def add_operations(commands: Any) -> None:
    doctor = commands.add_parser("doctor", help="check the environment database")
    doctor.add_argument("--env", default="default")
    sleep = commands.add_parser("sleep", help="prepare and apply consolidation from a snapshot")
    sleep.add_argument("--env", default="default")
    sleep.add_argument("--prepare", action="store_true", help="only prepare a run from a snapshot")
    sleep.add_argument("--apply", metavar="RUN", help="apply a prepared run with compare-and-set")
    rollback = commands.add_parser("rollback", help="roll back a batch")
    rollback.add_argument("batch")
    rollback.add_argument("--env", default="default")
    sql = commands.add_parser("sql", help="read-only SQL against one environment")
    sql.add_argument("query")
    sql.add_argument("--env", default="default")
    promote = commands.add_parser("promote", help="promote a claim, rule, skill or mode to global sources")
    promote.add_argument("id")
    promote.add_argument("--env", default="default")
    export = commands.add_parser("export", help="write an environment snapshot (personal logs removed) or a knowledge pack")
    export.add_argument("--env", default="default")
    export.add_argument("--out", type=Path, required=True)
    export.add_argument("--knowledge-only", action="store_true", help="write active claims as JSONL instead of a database snapshot")
    load = commands.add_parser("import", help="load a snapshot or knowledge pack into an environment")
    load.add_argument("path", type=Path)
    load.add_argument("--env", default="default")
    load.add_argument("--repos-root", type=Path, help="folder holding the cloned repositories, one per project name")
    load.add_argument("--map", action="append", default=[], metavar="PROJECT=PATH", help="where one project is cloned")
    load.add_argument("--force", action="store_true", help="replace an existing environment")
    ingest = commands.add_parser("ingest", help="index an external URL, Markdown/HTML file or OpenAPI JSON/YAML spec")
    ingest.add_argument("source")
    ingest.add_argument("--name", required=True)
    ingest.add_argument("--env", default="default")
    ingest.add_argument("--kind", choices=["html", "markdown", "openapi"])
    ingest.add_argument("--tags", default="", help="comma-separated")
    ingest.add_argument("--ttl-hours", type=int)
    refresh = commands.add_parser("refresh", help="re-fetch external sources (conditional requests) and drop expired ones")
    refresh.add_argument("--env", default="default")


QUERIES = {"brief": ("omni_brief", "query"), "impact": ("omni_impact", "target"), "search": ("omni_search", "query"),
           "read": ("omni_read_symbol", "id"), "trace": ("omni_trace", "start"), "get": ("omni_get", "id")}
INTENTS = ["recall", "understand", "edit", "debug", "explore"]


def add_queries(commands: Any) -> None:
    parsers = {}
    for name, (tool, field) in QUERIES.items():
        parsers[name] = commands.add_parser(name, help=f"{tool} through the warm daemon")
        parsers[name].add_argument(field)
        parsers[name].add_argument("--workspace", type=Path, help="defaults to the current directory")
        parsers[name].add_argument("--json", action="store_true", help="print the raw daemon response")
    parsers["brief"].add_argument("--intent", choices=INTENTS)
    parsers["impact"].add_argument("--depth", type=int)
    parsers["search"].add_argument("--limit", type=int)
    parsers["search"].add_argument("--kinds", help="comma-separated")
    parsers["trace"].add_argument("end")
    parsers["read"].add_argument("--context-lines", type=int)


def query_arguments(args: argparse.Namespace) -> dict[str, Any]:
    field = QUERIES[args.command][1]
    arguments = {field: getattr(args, field), "workspace_path": str((args.workspace or Path.cwd()).resolve())}
    arguments |= {k: getattr(args, k) for k in ("intent", "depth", "limit", "end", "context_lines") if getattr(args, k, None) is not None}
    if getattr(args, "kinds", None):
        arguments["kinds"] = [k.strip() for k in args.kinds.split(",") if k.strip()]
    return arguments


def query(args: argparse.Namespace) -> int:
    from omni.client import call_daemon, tool_text
    from omni.envs import default_home

    tool = QUERIES[args.command][0]
    payload = {"tool": tool, "arguments": query_arguments(args), "session": os.environ.get("OMNI_SESSION", "cli")}
    body = call_daemon(default_home(), "/call", payload)
    result = body.get("result")
    if args.json or "error" in body:
        print(json.dumps(body, indent=1, default=str))
    elif tool == "omni_read_symbol" and isinstance(result, dict):
        print(f"{result['key']} {result['path']}:L{result['lines'][0]}-L{result['lines'][1]}{' (drift: run omni sync)' if result['drift'] else ''}")
        print(result["code"])
    else:
        print(tool_text(tool, body))
    return 1 if "error" in body else 0


def add_setup(commands: Any) -> None:
    setup = commands.add_parser("setup", help="install the omnigraph agent skill (MCP stays off unless --mcp)")
    setup.add_argument("--agent", default="claude", help="claude, antigravity, cursor, a comma-separated list, or all")
    setup.add_argument("--scope", choices=["global", "project"], help="default: project when --path is given, else global")
    setup.add_argument("--path", type=Path, help="project directory for --scope project (default: the current directory)")
    setup.add_argument("--mcp", action="store_true", help="also register the optional MCP server")
    setup.add_argument("--force", action="store_true", help="overwrite a skill file that differs")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="omni")
    parser.add_argument("--version", action="version", version=f"omni-graph {version('omni-graph')}")
    commands = parser.add_subparsers(dest="command", required=True)
    goals = commands.add_parser("goals", help="evaluate goals.toml")
    goals.add_argument("--milestone", default="M8")
    goals.add_argument("--results", type=Path)
    goals.add_argument("--skip-tests", action="store_true")
    bench = commands.add_parser("bench", help="run the benchmark")
    bench.add_argument("--suites", default="retrieval")
    bench.add_argument("--profile", default="en")
    bench.add_argument("--out", type=Path)
    bench.add_argument("--fit", action="store_true", help="refit calibration on the training split")
    bench.add_argument("--blocked", action="append", default=[], help="SUITE=REASON for a suite that cannot run here")
    bench.add_argument("--root", type=Path, help="a directory laid out like this repository (fixtures/acme, bench/keys, bench/sets)")
    init = commands.add_parser("init", help="write config.toml and download models")
    init.add_argument("--profile", default="en")
    add = commands.add_parser("add", help="register projects and index them")
    add.add_argument("paths", nargs="+", type=Path)
    add.add_argument("--env", default="default")
    sync = commands.add_parser("sync", help="reconcile every project of an environment")
    sync.add_argument("--env")
    remove = commands.add_parser("remove", help="remove a project from an environment")
    remove.add_argument("project")
    remove.add_argument("--env", default="default")
    add_operations(commands)
    add_queries(commands)
    add_setup(commands)
    tools = commands.add_parser("tools", help="print the tool schemas")
    tools.add_argument("--markdown", action="store_true", help="print TOOLS.md")
    commands.add_parser("daemon", help="run the daemon in the foreground")
    commands.add_parser("mcp", help="stdio MCP proxy to the daemon")
    commands.add_parser("stop", help="stop the daemon")
    tool = commands.add_parser("tool", help="call a tool with JSON arguments")
    tool.add_argument("name")
    tool.add_argument("arguments", default="{}", nargs="?")
    return parser


def sleep_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.sleep import apply_run, omni_sleep, prepare

    if args.apply:
        return apply_run(service, args.env, args.apply)
    return prepare(service, args.env) if args.prepare else omni_sleep(service, args.env)


def rollback_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.batches import rollback

    return rollback(service, args.env, args.batch)


def sql_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.operations import run_sql

    return run_sql(service, args.env, args.query)


def promote_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.operations import promote

    return promote(service, args.env, args.id)


def doctor_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.autosync import pending_embed
    from omni.doctor import run_doctor
    from omni.extract.langs import grammars

    missing, queued = pending_embed(service.db(args.env), service.model_id)
    return {"env": args.env, "findings": run_doctor(service, args.env), "pending_embed": missing if queued else 0, "grammars": grammars()}


def export_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.sharing import export_env

    return export_env(service, args.env, args.out, args.knowledge_only)


def import_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.sharing import import_env

    mapping = {name: Path(path) for name, path in (item.split("=", 1) for item in args.map)}
    return import_env(service, args.path, args.env, args.repos_root, mapping, args.force)


def ingest_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.ingest import ingest
    from omni.schemas import IngestInput

    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    request = IngestInput(name=args.name, source=args.source, workspace_path=".", kind=args.kind, tags=tags, ttl_hours=args.ttl_hours)
    return ingest(service, args.env, request)


def refresh_command(service: Any, args: argparse.Namespace) -> Any:
    from omni.ingest import refresh

    return {"env": args.env, "external": refresh(service, args.env)}


OPERATIONS = {"sleep": sleep_command, "rollback": rollback_command, "sql": sql_command, "promote": promote_command, "doctor": doctor_command,
              "export": export_command, "import": import_command, "ingest": ingest_command, "refresh": refresh_command}


def run_service(args: argparse.Namespace) -> Any:
    from omni.envs import Service, default_home
    from omni.models import PROFILES, ensure

    service = Service(default_home())
    if args.command == "init":
        service.home.mkdir(parents=True, exist_ok=True)
        if not service.config_path.exists():
            service.config_path.write_text(f'profile = "{args.profile}"\n', encoding="utf-8")
        for spec in (PROFILES[args.profile].embedder, PROFILES[args.profile].reranker):
            ensure(spec, service.models_dir)
        return {"home": str(service.home), "profile": args.profile}
    if args.command == "add":
        return vars(service.add(args.paths, args.env)) | {"projects": None}
    if args.command == "sync":
        started = time.perf_counter()
        from omni.ingest import refresh

        reports = {env: vars(service.sync(env)) | {"projects": None, "external": refresh(service, env)}
                   for env in ([args.env] if args.env else service.envs())}
        return {"envs": reports, "seconds": round(time.perf_counter() - started, 3)}
    if args.command == "remove":
        service.remove(args.env, args.project)
        return {"removed": args.project}
    if args.command in OPERATIONS:
        return OPERATIONS[args.command](service, args)
    from omni.tools import dispatch

    return dispatch(service, args.name, json.loads(args.arguments))


def processes(command: str) -> int:
    home = Path(os.environ.get("OMNI_HOME", Path.home() / ".omni-graph"))
    if command == "daemon":
        from omni.daemon import serve

        return serve(home)
    from omni.client import alive, call_daemon, daemon_state

    if command == "mcp":
        try:
            from omni.mcp import run_proxy
        except ImportError:
            print('MCP support is optional and disabled by default. Install it with: uv tool install "omni-graph[mcp]"', file=sys.stderr)
            return 1
        run_proxy(home)
        return 0
    if (home / "daemon.json").exists() and alive(home / "daemon.json"):
        pid = int(daemon_state(home, start=False)["pid"])
        print(json.dumps(call_daemon(home, "/shutdown", {})))
        stop_process(home, pid)
    return 0


def stop_process(home: Path, pid: int) -> None:
    import psutil

    try:
        process = psutil.Process(pid)
        process.wait(timeout=30)
    except psutil.NoSuchProcess:
        return
    except psutil.TimeoutExpired:
        process.terminate()
        process.wait(timeout=30)
        (home / "daemon.json").unlink(missing_ok=True)
        print(json.dumps({"result": "terminated", "pid": pid, "reason": "background work did not finish within 30 s; it resumes on the next start"}))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "goals":
        from omni.bench.goals import goals_main

        return goals_main(Path.cwd(), args.milestone, args.results, args.skip_tests)
    if args.command == "bench":
        from omni.bench.runner import run_bench

        blocked = dict(item.split("=", 1) for item in args.blocked)
        print(run_bench(args.root or Path.cwd(), set(args.suites.split(",")), args.profile, args.out, args.fit, blocked))
        return 0
    if args.command == "tools":
        from omni.schemas import tool_schemas, tools_markdown

        print(tools_markdown() if args.markdown else json.dumps({"tools": tool_schemas()}, indent=1))
        return 0
    if args.command in {"daemon", "mcp", "stop"}:
        return processes(args.command)
    if args.command in QUERIES:
        return query(args)
    if args.command == "setup":
        from omni.setup import setup

        try:
            print(json.dumps(setup(args.agent, args.scope, args.path, args.mcp, args.force), indent=1))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
        return 0
    from omni.envs import ToolError

    try:
        print(json.dumps(run_service(args), indent=1, default=str))
    except ToolError as error:
        print(json.dumps({"error": error.code, "message": error.message, "candidates": error.candidates}, indent=1))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
