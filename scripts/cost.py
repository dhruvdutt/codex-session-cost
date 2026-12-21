"""Offline public-price estimate for one Codex conversation and linked workers."""

import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
NAME = re.compile(r"[@~]?[A-Za-z0-9._:-]+(?:/[A-Za-z0-9._:-]+){0,4}")
ROUTES = ("global", "regional")
PUBLIC_PATHS = ("openai/responses/", "openrouter/openai/", "vercel/openai/", "openai/")
BEDROCK_ROUTES = {"global.openai.": "global", "us.openai.": "regional", "openai.": "auto"}


def aws_ids(cards):
    return {
        prefix + slug: (slug, route) for slug in cards for prefix, route in BEDROCK_ROUTES.items()
    }


def unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("Duplicate price key")
    return d


def valid_name(value):
    return isinstance(value, str) and len(value) <= 180 and NAME.fullmatch(value)


def date_key(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use YYYY-MM-DD")
    return dt.date.fromisoformat(value).isoformat()


def load_prices(path):
    book = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if book["order"] != ["input", "cached", "write_30m", "write_12h", "output"]:
        raise ValueError("Unexpected rate order")
    if book["unit"] != "USD per million tokens, Standard":
        raise ValueError("Unexpected pricing units")
    date_key(book["checked"])
    if type(book["review_after_days"]) is not int or book["review_after_days"] < 1:
        raise ValueError("Invalid review interval")
    models = book["models"]
    if not models:
        raise ValueError("No models")
    if book.get("bedrock_route", "auto") not in ("auto", *ROUTES):
        raise ValueError("Unsupported Bedrock route")
    for section in ("models", "bedrock"):
        for key, versions in book.get(section, {}).items():
            if not valid_name(key) or not isinstance(versions, list) or not versions:
                raise ValueError("Invalid model or empty rate history")
            if section == "bedrock" and key not in models:
                raise ValueError("Missing reference model")
            last = ""
            for index, spec in enumerate(versions):
                if spec["from"] is not None:
                    date = date_key(spec["from"])
                    if date <= last:
                        raise ValueError("Rates must be chronological")
                    last = date
                elif index:
                    raise ValueError("Only initial rate may be undated")
                if type(spec["above"]) is not int or spec["above"] <= 0:
                    raise ValueError("Invalid threshold")
                for row in [spec] if section == "models" else [spec[r] for r in ROUTES]:
                    for tier in ("short", "long"):
                        v = row[tier]
                        if (
                            not isinstance(v, list)
                            or len(v) != (5 if section == "models" else 4)
                            or any(
                                type(x) not in (int, float) or x < 0 or not math.isfinite(x)
                                for x in v
                            )
                        ):
                            raise ValueError("Invalid rates")
    aws = aws_ids(book.get("bedrock", {}))
    for alias, target in book.get("aliases", {}).items():
        if (
            not valid_name(alias)
            or not valid_name(target)
            or alias in models
            or alias == target
            or (target not in models and (target not in aws or aws[target][1] == "auto"))
        ):
            raise ValueError("Map aliases to an exact model or explicit AWS route")
    return book


try:
    checking = __name__ == "__main__" and sys.argv[1:2] == ["--check-prices"]
    BOOK = load_prices(Path(sys.argv[2]) if checking else Path(__file__).with_name("prices.json"))
except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError):
    if __name__ == "__main__" and "--hook" in sys.argv:
        print(json.dumps({"systemMessage": "Session estimate unavailable · check prices.json"}))
        raise SystemExit(0) from None
    raise SystemExit("Check the session-cost prices.json file.") from None
if checking:
    raise SystemExit(0)
RATES = BOOK["models"]
AWS = BOOK.get("bedrock", {})
ALIASES = BOOK.get("aliases", {})
BEDROCK_IDS = aws_ids(AWS)


def resolve(raw):
    """Match only unambiguous formats. A suffix alone is never a provider identity."""
    if not valid_name(raw):
        return "unknown", None
    if raw in RATES:
        return raw, None
    # Explicit private deployments come first. No alias chains or fuzzy matching.
    if raw in ALIASES:
        target = ALIASES[raw]
        if target in RATES:
            return target, None
        return BEDROCK_IDS.get(target, (raw, None))
    model = raw.removeprefix("litellm/")
    if model in RATES:
        return model, None
    if model in ALIASES:
        target = ALIASES[model]
        if target in RATES:
            return target, None
        return BEDROCK_IDS.get(target, (raw, None))
    if model.startswith(("bedrock/", "bedrock_mantle/")) or model in BEDROCK_IDS:
        mantle = model.startswith("bedrock_mantle/")
        aws_id = model.split("/", 1)[-1]
        if aws_id in RATES and aws_id in BEDROCK_IDS:
            return aws_id, None
        if aws_id not in BEDROCK_IDS:
            return raw, None
        slug, route = BEDROCK_IDS[aws_id]
        if mantle:
            return (slug, "regional") if route == "auto" else (raw, None)
        return slug, BOOK.get("bedrock_route", "auto") if route == "auto" else route
    for prefix in PUBLIC_PATHS:
        if model.startswith(prefix):
            model = model[len(prefix) :]
            break
    if not model.startswith("gpt-") or "/" in model:
        return raw, None
    if model in RATES:
        return model, None
    snapshot = re.fullmatch(r"(gpt-[a-z0-9.-]+)-(\d{4}-\d{2}-\d{2})", model)
    if snapshot and snapshot[1] in RATES:
        try:
            date_key(snapshot[2])
            return snapshot[1], None
        except ValueError:
            pass
    return raw, None


def rate_key(raw):
    return resolve(raw)[0]


def check_catalog(doc):
    """Check local Codex or LiteLLM model IDs without making any requests."""
    if not isinstance(doc, dict):
        raise ValueError("Expected a catalog object")
    entries = doc.get("models", doc.get("data"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected a nonempty models or data list")
    day = dt.datetime.now(dt.timezone.utc).date().isoformat()
    report = dict(available=[], ambiguous_route=[], unpriced=[], invalid=0)
    seen = set()
    for entry in entries:
        raw = (entry.get("slug") or entry.get("id")) if isinstance(entry, dict) else entry
        if not valid_name(raw):
            report["invalid"] += 1
            continue
        if raw in seen:
            continue
        seen.add(raw)
        model, route = resolve(raw)
        history = (AWS if route else RATES).get(model, [])
        if not tier(history, 0, day):
            report["unpriced"].append(raw)
        elif route == "auto":
            report["ambiguous_route"].append(raw)
        else:
            report["available"].append(raw)
    return report


def discover(home, tid):
    """Only inspect file headers for parent associations. Never use project names."""
    trees = [home / "sessions", home / "archived_sessions"]
    files = [
        f
        for tree in trees
        for f in tree.rglob("rollout-*.jsonl")
        if not f.is_symlink() and f.is_file()
    ]
    root = [f for f in files if f.name.endswith("-" + tid + ".jsonl")]
    if len(root) != 1:
        raise SystemExit("No unique local rollout for this chat. Cannot estimate this session.")
    children = defaultdict(dict)
    # A child cannot predate its parent.
    start = root[0].name[8:18]
    for path in files:
        if path == root[0] or path.name[8:18] < start:
            continue
        try:
            with path.open("rb") as stream:
                meta = json.loads(stream.readline())
            if meta.get("type") != "session_meta":
                continue
            p = meta["payload"]
            src = p.get("source")
            sub = src.get("subagent") if isinstance(src, dict) else None
            if not isinstance(sub, dict):
                continue
            parent = (sub.get("thread_spawn") or {}).get("parent_thread_id")
            cid = p.get("id", "")
            if parent and ID.fullmatch(cid) and path.name.endswith("-" + cid + ".jsonl"):
                children[parent][cid] = path
        except (ValueError, KeyError, OSError, TypeError, AttributeError):
            continue
    found = {tid: root[0]}
    queue = [tid]
    while queue:
        for child, path in children[queue.pop()].items():
            if child not in found:
                found[child] = path
                queue.append(child)
    return found


def count(x):
    return type(x) is int and 0 <= x <= 2**63 - 1


def records(path, tid, child, warnings, turn_id=None):
    """Account by response within the owning thread; only use legacy rows when needed."""
    calls, legacy, fingerprints = [], [], set()
    model, previous, last = "unknown", 0, 0
    gap = fork = False
    current_turn = None
    modern_seen = legacy_seen = False
    bad = "Skipped malformed usage data."
    with path.open("rb") as stream:
        for line in stream:
            if not any(
                tag in line
                for tag in (b"token_usage_record", b"token_count", b"turn_context", b"session_meta")
            ):
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise ValueError()
            except (ValueError, RecursionError):
                warnings.add("Skipped an incomplete record.")
                continue
            kind = event.get("type")
            if kind not in ("session_meta", "turn_context", "token_usage_record", "event_msg"):
                continue
            p = event.get("payload")
            if not isinstance(p, dict):
                warnings.add(bad)
                continue
            if kind == "session_meta":
                fork |= bool(p.get("forked_from_id"))
                continue
            if kind == "turn_context":
                model = p.get("model") or "unknown"
                current_turn = p.get("turn_id")
                continue
            if kind == "event_msg" and p.get("type") != "token_count":
                continue
            try:
                day = date_key(str(event.get("timestamp", ""))[:10])
            except ValueError:
                day = ""
            if kind == "event_msg":
                info = p.get("info") or {}
                if not isinstance(info, dict):
                    warnings.add(bad)
                    continue
                cumulative = info.get("total_token_usage") or {}
                total = cumulative.get("total_tokens") if isinstance(cumulative, dict) else None
                if not count(total):
                    gap |= bool(info)
                    continue
                if total == previous:
                    continue
                delta = total - previous
                previous = total
                u = info.get("last_token_usage")
                if delta <= 0 or not isinstance(u, dict) or not u:
                    # A reset may still carry the previous turn's last_token_usage.
                    gap = True
                    continue
                if delta != u.get("total_tokens"):
                    gap = True
                    if count(u.get("total_tokens")) and u["total_tokens"] > delta:
                        continue
                # Turn context can be refreshed before an old counter is replayed.
                # Preserve legacy spend without assigning it to a specific turn.
                legacy.append((model, u, total, day, None))
                legacy_seen |= current_turn == turn_id
                continue
            if (child or fork) and not p.get("thread_id"):
                warnings.add("Skipped worker or fork records with missing thread ownership.")
                continue
            if p.get("thread_id") and p["thread_id"] != tid:
                continue
            u = p.get("usage")
            if not isinstance(u, dict):
                warnings.add(bad)
                continue
            running = p.get("thread_token_usage") or {}
            total = running.get("total_tokens") if isinstance(running, dict) else None
            if running and not count(total):
                warnings.add("Invalid cumulative count. Used individual calls.")
                total = None
            rid = p.get("response_id")
            turn = p.get("turn_id")
            if (rid is not None and not isinstance(rid, str)) or (
                turn is not None and not isinstance(turn, str)
            ):
                warnings.add("Invalid record identifiers.")
                rid = turn = None
            raw = p.get("model") or model
            # Some gateways reuse an ID across turns or calls. A rising cumulative
            # token count distinguishes these. A repeated snapshot has no new cost.
            fp = (rid, turn, total, str(raw), json.dumps(u, sort_keys=True))
            if rid or total is not None:
                if fp in fingerprints:
                    if total is None:
                        warnings.add("Indistinguishable repeated call without cumulative usage.")
                    continue
                fingerprints.add(fp)
            if total is not None:
                if calls and last is not None and total - last != u.get("total_tokens"):
                    warnings.add("Usage counter changed unexpectedly. Check coverage.")
                last = total
            else:
                last = None
            # A child can outlive its spawning turn. Only explicit root links
            # associate its calls with a parent turn, never timestamps or order.
            owner = p.get("root_turn_id") if child else turn
            if not isinstance(owner, str) or not owner.strip():
                owner = None
            calls.append((raw, u, total, day, owner))
            modern_seen |= turn == turn_id
    if turn_id and not (modern_seen if calls else legacy_seen):
        warnings.add("Last turn pending.")
    if not calls:
        if child or fork:
            warnings.add(
                "Worker or fork lacks per-response records. Excluded to avoid inherited usage."
            )
            return []
        if gap:
            warnings.add("Legacy counters reset or skipped calls.")
        return legacy
    # Early legacy-only calls after an app update. Only accept a reconciled prefix.
    first = calls[0][2]
    first_usage = calls[0][1].get("total_tokens")
    if first is not None and count(first_usage) and first != first_usage:
        prefix = []
        if not (child or fork) and first > first_usage:
            boundary = first - first_usage
            ends = [n for n, r in enumerate(legacy) if r[2] == boundary]
            if len(ends) == 1:
                candidate = legacy[: ends[0] + 1]
                if (
                    all(count(r[1].get("total_tokens")) for r in candidate)
                    and sum(r[1]["total_tokens"] for r in candidate) == boundary
                ):
                    prefix = candidate
        if prefix:
            calls = prefix + calls
        else:
            warnings.add("Earlier usage could not be reconciled.")
    if previous and previous > sum(
        row[1]["total_tokens"] for row in calls if count(row[1].get("total_tokens"))
    ):
        warnings.add("Additional usage appears only in legacy counters.")
    return calls


def tier(versions, tokens, day):
    if not day and len(versions) > 1:
        return None
    for spec in reversed(versions):
        if spec["from"] is None or day >= spec["from"]:
            return spec, "long" if tokens > spec["above"] else "short"
    return None


def rates_for(model, tokens, day):
    pair = tier(RATES.get(model, []), tokens, day)
    return pair[0][pair[1]] if pair else None


def charge_components(rates, i, c, w, o):
    """The fifth public rate is output. AWS rows have only four rates."""
    return {
        "fresh_input": (i - c - w) * rates[0] / 1e6,
        "cache_read": c * rates[1] / 1e6,
        "cache_write": w * rates[2] / 1e6,
        "output": o * rates[-1] / 1e6,
    }


def price(rates, i, c, w, o):
    return sum(charge_components(rates, i, c, w, o).values())


class TurnCharges:
    """Accumulate priced calls separately from missing or unpriced data."""

    def __init__(self):
        self.amount = {"main": 0.0, "workers": 0.0}
        self.regional = self.amount.copy()
        self.priced = {"main": 0, "workers": 0}
        self.unpriced = 0
        self.missing = set()
        self.ambiguous = False

    def add(self, group, amount, regional):
        self.amount[group] += amount
        self.regional[group] += regional if regional is not None else amount
        self.priced[group] += 1
        self.ambiguous |= regional is not None

    def report(self, incomplete):
        priced = sum(self.priced.values())
        row = dict(
            priced_calls=priced,
            unpriced_calls=self.unpriced,
            partial=incomplete or not priced or bool(self.missing),
        )
        for suffix, amounts in (("", self.amount), ("_if_regional", self.regional)):
            if suffix and not self.ambiguous:
                break
            for group, amount in amounts.items():
                known = self.priced[group] or (group == "workers" and group not in self.missing)
                row[group + "_usd" + suffix] = round(amount, 8) if known else None
            row["usd" + suffix] = round(sum(amounts.values()), 8) if priced else None
        return row


def estimate(home, tid, turn_id=None, *, show_ids=False, by_turn=False):
    warnings = set()
    files = discover(home, tid)
    rows = {}
    totals = {"main": 0.0, "workers": 0.0}
    regional_delta = {"main": 0.0, "workers": 0.0}
    groups = defaultdict(int)
    priced, extra, workers = 0, 0.0, 0
    unpriced = 0
    last_cache_pct = None
    recorded_ids = {}
    components = defaultdict(float)
    regional_components = defaultdict(float)
    # discover() yields the main thread first. Verify worker links against it
    # before attributing costs. This state exists only during the current read.
    main_turns = {}
    latest = TurnCharges()
    unassigned = TurnCharges()
    turn_partial = False
    for thread, path in files.items():
        group = "main" if thread == tid else "workers"
        counted = False
        record_warnings = set()
        try:
            events = records(
                path, thread, thread != tid, record_warnings, turn_id if thread == tid else None
            )
        except OSError:
            warnings.add("A linked session file could not be read.")
            turn_partial = True
            continue
        warnings.update(record_warnings)
        turn_partial |= bool(record_warnings)
        if group == "main" and events:
            # A Stop event for an unflushed turn must never quote an earlier one.
            candidate = turn_id if turn_id is not None else events[-1][4]
            for owner in dict.fromkeys(entry[4] for entry in events if entry[4] is not None):
                # Track every known association, but store only the latest turn's
                # amounts unless an ordered chart export has been requested.
                if owner == candidate:
                    main_turns[owner] = latest
                else:
                    main_turns[owner] = TurnCharges() if by_turn else None
        for raw, u, _, day, owner in events:
            turn = main_turns.get(owner, unassigned)
            if turn is unassigned:
                turn_partial = True
            # Output already includes reasoning. Cached reads and writes are input subsets.
            i, c, w, o = (
                u.get("input_tokens"),
                u.get("cached_input_tokens", 0),
                u.get("cache_write_input_tokens", 0),
                u.get("output_tokens"),
            )
            if not all(count(x) for x in (i, c, w, o)) or c + w > i:
                warnings.add("Skipped inconsistent token counts.")
                if turn is not None:
                    turn.missing.add(group)
                continue
            if not (i or o):
                continue
            if u.get("total_tokens", i + o) != i + o:
                warnings.add("Token totals disagree. Used reported input and output.")
                if turn is not None:
                    turn.missing.add(group)
            if group == "main":
                last_cache_pct = round(100 * c / i, 2) if i and "cached_input_tokens" in u else None
            model, route = resolve(raw)
            if show_ids and not by_turn and valid_name(raw):
                recorded_ids[raw] = {
                    "price_key": model if route or model in RATES else None,
                    "route": route,
                }
            r = rows.setdefault(model, dict(calls=0, input=0, cached=0, write=0, output=0, usd=0.0))
            for k, v in zip(("calls", "input", "cached", "write", "output"), (1, i, c, w, o)):
                r[k] += v
            rates = alternative = None
            if route:
                pair = tier(AWS[model], i, day)
                if pair:
                    card, kind = pair
                    if route == "auto":
                        rates = card["global"][kind]
                        alternative = card["regional"][kind]
                    else:
                        rates = card[route][kind]
                    groups["bedrock_" + route] += 1
                else:
                    groups["unknown"] += 1
            else:
                rates = rates_for(model, i, day)
                groups["standard_or_override" if rates else "unknown"] += 1
            if not rates:
                warnings.add("Unpriced model or date. Total excludes unpriced calls.")
                r["unpriced_calls"] = r.get("unpriced_calls", 0) + 1
                unpriced += 1
                if turn is not None:
                    turn.unpriced += 1
                    turn.missing.add(group)
                continue
            base = charge_components(rates, i, c, w, o)
            regional = charge_components(alternative, i, c, w, o) if alternative else base
            for category, value in base.items():
                components[category] += value
                regional_components[category] += regional[category]
            amount = sum(base.values())
            if turn is not None:
                turn.add(group, amount, sum(regional.values()) if alternative else None)
            if alternative:
                delta = sum(regional.values()) - amount
                regional_delta[group] += delta
                r["regional_delta"] = r.get("regional_delta", 0.0) + delta
            elif len(rates) == 5 and not route:
                extra += w * (rates[3] - rates[2]) / 1e6
            totals[group] += amount
            r["usd"] += amount
            counted = True
            priced += 1
        if group == "workers" and counted:
            workers += 1
        if not counted:
            warnings.add(
                "No priced main-thread calls found."
                if group == "main"
                else "Some workers lack priced calls."
            )
    if not rows:
        raise SystemExit("No usable token counts found for this local session.")
    for r in rows.values():
        if "regional_delta" in r:
            r["usd_if_regional"] = round(r["usd"] + r.pop("regional_delta"), 8)
        r["usd"] = None if r.get("unpriced_calls") == r["calls"] else round(r["usd"], 8)
    amount = sum(totals.values())
    recent = latest.report(turn_partial)
    result = dict(
        estimated_standard_usd=round(amount, 8) if priced else None,
        main_usd=None
        if "No priced main-thread calls found." in warnings
        else round(totals["main"], 8),
        linked_workers_usd=round(totals["workers"], 8) if workers or len(files) == 1 else None,
        workers_priced=workers,
        workers_found=len(files) - 1,
        last_turn_usd=recent["usd"],
        last_turn_partial=recent["partial"],
        last_turn_priced_calls=recent["priced_calls"],
        last_turn_unpriced_calls=recent["unpriced_calls"],
        last_turn_worker_calls=latest.priced["workers"],
        last_main_cache_hit_pct=last_cache_pct,
        components_usd={k: round(v, 8) for k, v in components.items()} if priced else None,
        models=rows,
        route_calls=dict(groups),
        priced_calls=priced,
        unpriced_calls=unpriced,
        warnings=sorted(warnings),
    )
    if by_turn:
        result.pop("models")
        result["turns"] = [
            dict(index=index, **charges.report(turn_partial))
            for index, charges in enumerate(main_turns.values(), 1)
        ]
        other = unassigned.report(False)
        for key in ("priced_calls", "unpriced_calls", "usd", "usd_if_regional"):
            if key in other:
                result["unattributed_" + key] = other[key]
        if not unassigned.missing and not other["priced_calls"]:
            result["unattributed_usd"] = 0.0
    elif show_ids:
        result["recorded_ids"] = recorded_ids
    if latest.ambiguous:
        result["last_turn_usd_if_regional"] = recent["usd_if_regional"]
    if groups.get("bedrock_auto"):
        result["components_usd_if_regional"] = {
            k: round(v, 8) for k, v in regional_components.items()
        }
        result["usd_if_regional"] = round(amount + sum(regional_delta.values()), 8)
        if result["main_usd"] is not None:
            result["main_usd_if_regional"] = round(totals["main"] + regional_delta["main"], 8)
        if workers:
            result["workers_usd_if_regional"] = round(
                totals["workers"] + regional_delta["workers"], 8
            )
    checked = dt.date.fromisoformat(BOOK["checked"])
    result["rates_checked"] = checked.isoformat()
    result["review_due"] = (dt.datetime.now(dt.timezone.utc).date() - checked).days >= BOOK[
        "review_after_days"
    ]
    if extra:
        result["usd_if_all_writes_12h"] = round(amount + extra, 8)
        if "usd_if_regional" in result:
            result["usd_if_regional_and_public_writes_12h"] = round(
                amount + sum(regional_delta.values()) + extra, 8
            )
    return result


def money(value):
    if 0 < value < 0.00001:
        return "<$0.00001"
    # Render the reported decimal amount, with half cents rounded up. Keep
    # sub-cent estimates visible without changing the underlying JSON total.
    unit = Decimal("0.01") if value >= 0.01 else Decimal("0.00001")
    rounded = Decimal(str(value)).quantize(unit, rounding=ROUND_HALF_UP)
    return f"${rounded:,f}"


def notice(r):
    value = r["estimated_standard_usd"]
    if value is None:
        return "Session estimate unavailable · no priced calls · check $session-cost"
    partial = any("pending" not in msg for msg in r["warnings"])
    label = "Session subtotal" if partial else "Session"
    text = f"{label} ≈ {money(value)}"
    if "usd_if_regional" in r:
        text += f" global / {money(r['usd_if_regional'])} regional"
    if r["workers_priced"]:
        text += (
            f" · {r['workers_priced']} subagents included"
            if "usd_if_regional" in r
            else f" · includes {money(r['linked_workers_usd'])} in subagents"
        )
    if r.get("last_turn_usd") is not None:
        turn_label = "turn subtotal" if r["last_turn_partial"] else "turn"
        text += f" · {turn_label} ≈ {money(r['last_turn_usd'])}"
        if "last_turn_usd_if_regional" in r:
            text += f" global / {money(r['last_turn_usd_if_regional'])} regional"
    elif r.get("last_turn_unpriced_calls"):
        text += " · turn unpriced"
    if "Last turn pending." in r["warnings"]:
        text += " · latest turn pending"
    if partial:
        text += " · partial"
    if r["unpriced_calls"]:
        text += f" · {r['unpriced_calls']} unpriced"
    if r["review_due"] or r["unpriced_calls"]:
        text += " · review rates with $session-cost"
    return text


def run_hook(home):
    # Ignore model text, shell settings inside the payload and arbitrary paths.
    payload = json.loads(sys.stdin.buffer.read(8 * 1024 * 1024))
    name = payload.get("hook_event_name")
    if name != "Stop":
        return {}
    tid = payload.get("session_id", "")
    path = payload.get("transcript_path")
    if path:
        match = re.search(r"-(%s)\.jsonl$" % ID.pattern, Path(path).name)
        if match:
            tid = match.group(1)
    if not isinstance(tid, str) or not ID.fullmatch(tid):
        return {}
    turn = payload.get("turn_id")
    # Allow a brief rollout flush. No waiting on a running model.
    for pause in (0, 0.15, 0.3):
        if pause:
            time.sleep(pause)
        try:
            result = estimate(home, tid, turn)
        except SystemExit:
            if pause == 0.3:
                return {"systemMessage": "Session estimate unavailable · no recorded usage yet"}
            continue
        if "Last turn pending." not in result["warnings"]:
            break
    message = notice(result)
    if "--banner" in sys.argv and sys.platform == "darwin":
        # Fixed AppleScript. The only argument is the numeric summary.
        code = 'on run argv\n display notification (item 1 of argv) with title "Codex session"\nend run'
        try:
            subprocess.run(
                ["/usr/bin/osascript", "-e", code, message],
                timeout=2,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    return {"systemMessage": message}


if __name__ == "__main__":
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
    if sys.argv[1:] == ["--check-catalog"]:
        try:
            print(
                json.dumps(
                    check_catalog(json.loads(sys.stdin.buffer.read(8 * 1024 * 1024))), indent=2
                )
            )
        except (ValueError, TypeError, RecursionError):
            raise SystemExit(
                "Supply a valid Codex models or LiteLLM data JSON object on stdin."
            ) from None
    elif sys.argv[1:] in (["-h"], ["--help"]):
        print(
            "Usage: python3 cost.py [--summary | --by-turn | --show-ids | --check-catalog "
            "| --check-prices FILE | --hook [--banner]]"
        )
        print("With no arguments, estimate the local chat selected by CODEX_THREAD_ID.")
        print("Use --summary to omit individual model and deployment names.")
        print("Use --by-turn for ordered cost rows without model, thread or turn IDs.")
        print("Read a saved model list from stdin with --check-catalog. No network access.")
    elif "--hook" in sys.argv:
        try:
            print(json.dumps(run_hook(home)))
        except (Exception, SystemExit):
            print(
                json.dumps({"systemMessage": "Session estimate unavailable · check $session-cost"})
            )
    elif sys.argv[1:] and sys.argv[1:] not in (["--summary"], ["--show-ids"], ["--by-turn"]):
        raise SystemExit("Unsupported arguments. Try --help.")
    else:
        tid = os.getenv("CODEX_THREAD_ID", "")
        if not ID.fullmatch(tid):
            raise SystemExit("No local Codex thread ID available.")
        result = estimate(
            home, tid, show_ids="--show-ids" in sys.argv, by_turn="--by-turn" in sys.argv
        )
        if "--summary" in sys.argv:
            result.pop("models", None)
        print(json.dumps(result, indent=2))
