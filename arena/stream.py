import json
from collections import Counter
from typing import Any

EXPLORATION = {"Grep", "Glob", "Read", "LS"}
EDITING = {"Edit", "MultiEdit", "Write", "Bash", "NotebookEdit"}
OMNI_PREFIX = "mcp__omni__"
RECEIPT_BYTES = 4096


def events(stdout: str) -> list[dict[str, Any]]:
    found = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found


def result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(c.get("text", "")) for c in content if isinstance(c, dict))
    return ""


def context_of(usage: dict[str, Any]) -> int:
    return sum(int(usage.get(k, 0) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))


class Stream:
    def __init__(self) -> None:
        self.turns: dict[str, dict[str, Any]] = {}
        self.calls: dict[str, dict[str, Any]] = {}
        self.trace: list[dict[str, Any]] = []
        self.tools: Counter[str] = Counter()
        self.model = ""
        self.session = ""
        self.final: dict[str, Any] = {}

    def assistant(self, event: dict[str, Any]) -> None:
        message = event.get("message", {})
        main = event.get("parent_tool_use_id") is None
        key = str(message.get("id") or f"turn-{len(self.turns)}")
        if main:
            turn = self.turns.setdefault(key, {"usage": {}, "index": len(self.turns)})
            for name, value in (message.get("usage") or {}).items():
                if isinstance(value, int | float):
                    turn["usage"][name] = max(int(value), int(turn["usage"].get(name, 0)))
        for item in message.get("content", []) or []:
            if isinstance(item, dict) and item.get("type") == "tool_use":
                name = str(item.get("name", "?"))
                self.tools[name] += 1
                index = self.turns[key]["index"] if main and key in self.turns else -1
                self.calls[str(item.get("id"))] = {"name": name, "turn": index, "chars": 0}
                self.trace.append({"turn": index, "tool": name, "input": json.dumps(item.get("input", {}))[:300], "main": main})

    def user(self, event: dict[str, Any]) -> None:
        for item in event.get("message", {}).get("content", []) or []:
            if not isinstance(item, dict) or item.get("type") != "tool_result":
                continue
            call = self.calls.get(str(item.get("tool_use_id")))
            if call is None:
                continue
            text = result_text(item.get("content"))
            call["chars"] = len(text)
            if call["name"].startswith(OMNI_PREFIX):
                call["receipt"] = text[:RECEIPT_BYTES]

    def feed(self, stdout: str) -> "Stream":
        for event in events(stdout):
            kind = event.get("type")
            if kind == "system" and event.get("subtype") == "init":
                self.model = str(event.get("model", ""))
                self.session = str(event.get("session_id", ""))
            elif kind == "assistant":
                self.assistant(event)
            elif kind == "user":
                self.user(event)
            elif kind == "result":
                self.final = event
        return self


def attributed(stream: Stream, contexts: list[int], outputs: list[int]) -> dict[str, float]:
    found: dict[str, float] = {}
    for index in range(len(contexts) - 1):
        calls = [(key, c) for key, c in stream.calls.items() if c["turn"] == index]
        chars = sum(c["chars"] for _, c in calls)
        growth = max(0, contexts[index + 1] - contexts[index] - outputs[index])
        for key, call in calls:
            found[key] = growth * call["chars"] / chars if chars else 0.0
    return found


def summary(stdout: str) -> dict[str, Any]:
    stream = Stream().feed(stdout)
    ordered = sorted(stream.turns.values(), key=lambda t: t["index"])
    contexts = [context_of(t["usage"]) for t in ordered]
    outputs = [int(t["usage"].get("output_tokens", 0) or 0) for t in ordered]
    share = attributed(stream, contexts, outputs)
    raw = stream.final.get("usage")
    usage: dict[str, Any] = raw if isinstance(raw, dict) else {}
    parts = {k: int(usage.get(k, 0) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
    omni = {k: c for k, c in stream.calls.items() if c["name"].startswith(OMNI_PREFIX)}
    return parts | {
        "model_reported": stream.model,
        "session_id": stream.session,
        "total_tokens": sum(parts.values()),
        "non_cached_tokens": parts["input_tokens"] + parts["output_tokens"] + parts["cache_creation_input_tokens"],
        "cost_usd": float(stream.final.get("total_cost_usd") or 0.0),
        "iterations": int(stream.final.get("num_turns") or len(contexts)),
        "api_turns": len(contexts),
        "turn_context_tokens": contexts,
        "initial_context_tokens": contexts[0] if contexts else 0,
        "peak_context_tokens": max(contexts, default=0),
        "mean_context_tokens": sum(contexts) / len(contexts) if contexts else 0.0,
        "final_context_tokens": contexts[-1] if contexts else 0,
        "tool_calls": dict(stream.tools),
        "tool_calls_total": sum(stream.tools.values()),
        "omni_tool_calls": sum(n for t, n in stream.tools.items() if t.startswith(OMNI_PREFIX)),
        "exploration_tool_calls": sum(n for t, n in stream.tools.items() if t in EXPLORATION),
        "edit_tool_calls": sum(n for t, n in stream.tools.items() if t in EDITING),
        "omni_context_tokens": round(sum(share.get(k, 0.0) for k in omni)),
        "omni_result_chars": sum(c["chars"] for c in omni.values()),
        "trace": stream.trace[:200],
        "receipts": [{"tool": c["name"], "turn": c["turn"], "text": c["receipt"]} for c in omni.values() if "receipt" in c][:8],
        "final_message": str(stream.final.get("result", "")),
        "is_error": bool(stream.final.get("is_error", not stream.final)),
        "duration_ms": stream.final.get("duration_ms"),
    }
