"""Local cost status line.

Modified from the OpenAI Codex create-statusline starter, Copyright 2025 OpenAI.
Apache-2.0. See LICENSE and .github/docs/NOTICE.
https://github.com/openai/codex/blob/main/codex-rs/skills/src/assets/samples/create-statusline/assets/statusline.py

Changes include a local cost estimate, a per-thread refresh cache, privacy
controls, selected status items and a right-aligned cost badge.
"""

import importlib.util
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_calculator():
    """Do not fall back to a module from the project or site-packages."""
    script = HERE / "cost.py"
    book = HERE / "prices.json"
    if any(p.is_symlink() or not p.is_file() for p in (Path(__file__), script, book)):
        raise SystemExit("Check the local session-cost installation.")
    spec = importlib.util.spec_from_file_location("_session_cost_local", script)
    if not spec or not spec.loader:
        raise SystemExit("Cannot load the local session-cost calculator.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cost = load_calculator()


def mapping(value):
    return value if isinstance(value, dict) else {}


HOME = HERE.parent.parent
URI = "ui://session-cost/footer"
TOOL = {
    "name": "statusline",
    "title": "Session cost",
    "description": "Read-only Codex CLI footer entrypoint. Select via /statusline. No callable action.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "_meta": {"openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}},
}


def summarize(tid):
    try:
        r = cost.estimate(HOME, tid)
        if r["estimated_standard_usd"] is None:
            return "Unpriced", "warning"
        label = "≈" + cost.money(r["estimated_standard_usd"])
        if "usd_if_regional" in r:
            label += " global / " + cost.money(r["usd_if_regional"]) + " regional"
        if "--show-turn" in sys.argv and r.get("last_turn_usd") is not None:
            label += " · turn ≈" + cost.money(r["last_turn_usd"])
            if "last_turn_usd_if_regional" in r:
                label += " global / " + cost.money(r["last_turn_usd_if_regional"]) + " regional"
            if r["last_turn_partial"]:
                label += " (partial)"
        if "--show-cache" in sys.argv and r.get("last_main_cache_hit_pct") is not None:
            label += f" · cache {r['last_main_cache_hit_pct']:.0f}%"
        if r["workers_priced"]:
            n = r["workers_priced"]
            label += f" · {n} agent" + ("s" if n != 1 else "")
        if r["warnings"]:
            label += " · partial"
        if r["review_due"]:
            label += " · rates due"
        return label, "warning" if r["warnings"] or r["review_due"] else "success"
    except SystemExit:
        return "Cost pending", "secondary"
    except Exception:
        return "Check $session-cost", "warning"


class Snapshot:
    """At most one read in flight. Never reuse a different thread's estimate."""

    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = None
        self.tid = None
        self.result = None
        self.key = None
        self.next_read = 0

    def read(self, thread):
        tid = thread.get("id")
        if not isinstance(tid, str) or not cost.ID.fullmatch(tid):
            return "Cost pending", "secondary"
        totals = mapping(mapping(thread.get("usage")).get("total"))
        state = safe_label(mapping(thread.get("agent")).get("state"), 16)
        key = tuple(
            n if cost.count(n) else None
            for n in (totals.get("total_input_tokens"), totals.get("output_tokens"))
        ) + (state,)
        now = time.monotonic()
        if tid != self.tid:
            self.result = None
            self.key = None
            self.tid = tid
            self.next_read = 0
        if self.job is not None and self.job.done():
            if self.owner == tid:
                self.result = self.job.result()
                if self.result[0] == "Cost pending":
                    self.next_read = now + 3
            self.job = None
        if self.job is None and (now >= self.next_read or key != self.key):
            self.owner = tid
            self.key = key
            self.next_read = now + (20 if state == "ready" else 4)
            self.job = self.pool.submit(summarize, tid)
        return self.result or ("Cost …", "secondary")


CACHE = Snapshot()


def safe_label(value, limit=64):
    if not isinstance(value, str):
        return ""
    clean = " ".join("".join(c if c.isprintable() else " " for c in value[:512]).split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


def folder(value):
    if not isinstance(value, str) or not value:
        return ""
    home = str(Path.home())
    if value == home or value.startswith(home + "/"):
        value = "~" + value[len(home) :]
    return safe_label(value if len(value) <= 46 else "…" + value[-45:], 46)


def fields(state):
    """Use snapshot values only. Never treat a workspace path as a command."""
    thread = mapping(state.get("thread"))
    config = mapping(state.get("config"))
    app = mapping(state.get("app"))
    account = mapping(state.get("account"))
    model = mapping(thread.get("model"))
    name = safe_label(model.get("display_name") or model.get("id"), 44) or "Codex"
    effort = safe_label(model.get("reasoning_level"), 12)
    usage = mapping(thread.get("usage"))
    context = mapping(usage.get("context"))
    total = mapping(usage.get("total"))
    permissions = mapping(thread.get("permissions"))
    approval = mapping(thread.get("approval"))
    tid = safe_label(thread.get("id"))
    title = safe_label(thread.get("name"), 44)
    cwd = mapping(thread.get("workspace")).get("cwd")
    items = config.get("statusline_items")
    if not isinstance(items, list):
        items = ["model-with-reasoning"]
    values = {
        "model": name,
        "model-with-reasoning": (name + " " + effort).strip(),
        "reasoning": effort,
        "provider": safe_label(model.get("provider")),
        "current-dir": folder(cwd),
        "profile": safe_label(config.get("profile")),
        "thread-id": tid,
        "thread-name": title,
        "thread-title": title or tid,
        "run-state": safe_label(mapping(thread.get("agent")).get("state")).capitalize(),
        "permissions": safe_label(permissions.get("display_name") or permissions.get("profile_id")),
        "approval-mode": safe_label(approval.get("reviewer") or approval.get("policy")),
        "codex-version": safe_label(app.get("cli_version")),
        "workspace-headline": safe_label(mapping(account.get("workspace")).get("headline")),
        "fast-mode": safe_label(
            model.get("service_tier_display_name") or model.get("service_tier")
        ),
        "raw-output": "raw" if app.get("display_mode") == "raw" else "",
    }
    if model.get("access_program") in ("daybreak_blue", "daybreak_red"):
        values["daybreak"] = model["access_program"].replace("_", " ").title()
    used = context.get("used_percentage")
    if type(used) in (int, float) and 0 <= used <= 100:
        values["context-remaining"] = f"{100 - used:.0f}% context left"
        values["context-used"] = f"{used:.0f}% context used"
    for key, num, unit in [
        ("total-input-tokens", total.get("total_input_tokens"), "in"),
        ("total-output-tokens", total.get("output_tokens"), "out"),
        ("context-window-size", context.get("context_window_size"), "window"),
    ]:
        if cost.count(num):
            values[key] = f"{num:,} {unit}"
    a, b = total.get("total_input_tokens"), total.get("output_tokens")
    if cost.count(a) and cost.count(b) and a + b:
        values["used-tokens"] = f"{a + b:,} tokens"
    credits = mapping(usage.get("cost")).get("total_credits")
    if type(credits) in (int, float) and 0 <= credits < 1e12:
        values["thread-credits"] = f"{credits:g} credits"
    limits = account.get("rate_limits")
    for limit in limits[:32] if isinstance(limits, list) else []:
        if not isinstance(limit, dict) or limit.get("limit_id") not in (None, "codex"):
            continue
        for slot in ("primary_limit", "secondary_limit"):
            window = mapping(limit.get(slot))
            minutes = window.get("window_minutes")
            consumed = window.get("used_percent")
            if type(consumed) in (int, float) and 0 <= consumed <= 100:
                if minutes == 300:
                    values["five-hour-limit"] = f"5h {100 - consumed:.0f}% left"
                elif minutes == 10080:
                    values["weekly-limit"] = f"week {100 - consumed:.0f}% left"
    parts = []
    for key in items[:32]:
        if not isinstance(key, str) or not values.get(key):
            continue
        if parts:
            parts.append({"type": "text", "props": {"color": "status-metadata"}, "children": ["·"]})
        color = (
            "status-model"
            if key in ("model", "model-with-reasoning", "reasoning")
            else "status-path"
            if key == "current-dir"
            else "status-usage"
            if key.startswith("context-") or "tokens" in key
            else "status-thread"
            if key.startswith("thread-")
            else "status-metadata"
        )
        parts.append({"type": "text", "props": {"color": color}, "children": [values[key]]})
    return parts


def render(state):
    label, color = CACHE.read(mapping(state.get("thread")))
    parts = fields(state)
    if parts:
        parts.append({"type": "spacer"})
    parts.append({"type": "badge", "props": {"color": color}, "children": [label]})
    return {"type": "row", "props": {"gap": 1, "rowGap": 0, "wrap": "wrap"}, "children": parts}


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "session-cost", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "resources/list":
        return {"resources": [{"name": "footer", "uri": URI, "mimeType": "application/json"}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = mapping(mapping(params.get("_meta")).get("com.openai/codex-statusline-state"))
        return {
            "contents": [
                {
                    "uri": URI,
                    "mimeType": "application/json",
                    "text": json.dumps(render(state), ensure_ascii=False),
                }
            ]
        }
    raise KeyError(method)


def main():
    if sys.stdin.isatty():
        return
    while True:
        line = sys.stdin.buffer.readline(1024 * 1024 + 1)
        if not line or len(line) > 1024 * 1024:
            return
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if (
                not isinstance(request, dict)
                or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)
            ):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            elif not (
                type(request["id"]) is int
                or (isinstance(request["id"], str) and len(request["id"]) <= 256)
            ):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            else:
                reply["id"] = request["id"]
                if not isinstance(request.get("params", {}), dict):
                    raise ValueError("Invalid parameters")
                reply["result"] = respond(request["method"], request.get("params", {}))
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
