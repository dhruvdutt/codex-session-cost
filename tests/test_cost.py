"""Offline synthetic regression tests. No access to the user's chats or settings."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
RUNTIME = HERE / "scripts" if (HERE / "scripts").is_dir() else HERE
sys.path.insert(0, str(RUNTIME))
import cost  # noqa: E402

MAIN, CHILD, NESTED, OTHER = [str(uuid.uuid4()) for _ in range(4)]
MODEL = "gpt-6.2-astra"
USAGE = dict(
    input_tokens=10000,
    output_tokens=1000,
    total_tokens=11000,
    reasoning_output_tokens=800,
    cached_input_tokens=0,
)
FIXED = {
    "from": None,
    "short": [8, 0.4, 10, 20, 40],
    "long": [16, 0.8, 20, 40, 60],
    "above": 272000,
}


def event(kind, **fields):
    return dict(type=kind, timestamp="2026-12-21T00:00:00Z", payload=fields)


def call(rid, n, tid=MAIN, model=MODEL, *, turn="turn", root=None):
    return event(
        "token_usage_record",
        thread_id=tid,
        turn_id=turn,
        root_turn_id=root,
        model=model,
        response_id=rid,
        usage=USAGE,
        thread_token_usage=dict(total_tokens=11000 * n),
    )


def legacy(n):
    return event(
        "event_msg",
        type="token_count",
        info=dict(
            last_token_usage=USAGE,
            total_token_usage=dict(total_tokens=11000 * n),
            last_usage_includes_reasoning=False,
        ),
    )


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "Mock home"
        (self.home / "sessions").mkdir(parents=True)
        route = patch.dict(cost.BOOK, bedrock_route="auto")
        route.start()
        self.addCleanup(route.stop)
        rates = patch.dict(cost.RATES, {MODEL: [FIXED]}, clear=True)
        rates.start()
        self.addCleanup(rates.stop)

    def log(self, tid, parent, *entries):
        path = self.home / "sessions" / ("rollout-2026-12-21T13-30-10-" + tid + ".jsonl")
        src = {"subagent": {"thread_spawn": {"parent_thread_id": parent}}} if parent else "desktop"
        first = event("session_meta", id=tid, source=src)
        path.write_text("".join(json.dumps(e) + "\n" for e in (first,) + entries))
        return path

    def test_compact_and_resume(self):
        self.log(
            MAIN,
            None,
            call("a", 1),
            legacy(1),
            legacy(1),
            call("b", 2),
            event("compacted"),
            call("c", 3),
            call("c", 3),
        )
        self.assertEqual(cost.estimate(self.home, MAIN)["main_usd"], 0.36)
        self.log(MAIN, None, call("a", 1), event("compacted"), call("b", 1))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["main_usd"], 0.24)
        self.assertTrue(r["warnings"])

    def test_legacy(self):
        ctx = event("turn_context", model=MODEL)
        self.log(MAIN, None, ctx, legacy(1), legacy(1))
        self.assertEqual(cost.estimate(self.home, MAIN)["main_usd"], 0.12)
        self.log(MAIN, None, ctx, legacy(1), call("b", 2), legacy(2))
        self.assertEqual(cost.estimate(self.home, MAIN)["main_usd"], 0.24)

    def test_nested(self):
        self.log(MAIN, None, call("a", 1))
        self.log(CHILD, MAIN, call("a", 1), call("b", 1, CHILD))
        self.log(NESTED, CHILD, call("c", 1, NESTED))
        self.log(OTHER, None, call("d", 1, OTHER))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(
            (r["workers_priced"], r["linked_workers_usd"], r["estimated_standard_usd"]),
            (2, 0.24, 0.36),
        )

    def test_latest_turn_and_explicit_stop_use_recorded_calls(self):
        self.log(
            MAIN,
            None,
            call("x", 1, turn="private-first"),
            event("compacted"),
            call("x", 2, turn="private-second"),
            call("x", 2, turn="private-second"),
            call("y", 3, turn="private-second"),
        )
        self.log(
            CHILD,
            MAIN,
            call("a", 1, CHILD, turn="worker", root="private-second"),
            # A late call whose root is the previous turn stays with that turn.
            call("b", 2, CHILD, turn="worker", root="private-first"),
        )
        self.log(NESTED, CHILD, call("c", 1, NESTED, turn="nested", root="private-second"))
        latest = cost.estimate(self.home, MAIN)
        first = cost.estimate(self.home, MAIN, "private-first")
        self.assertEqual(latest["estimated_standard_usd"], 0.72)
        self.assertEqual(first["estimated_standard_usd"], 0.72)
        self.assertEqual(first["last_turn_usd"], 0.24)
        self.assertEqual(latest["last_turn_usd"], 0.48)
        self.assertEqual(latest["last_turn_worker_calls"], 2)
        self.assertEqual(latest["last_turn_priced_calls"], 4)
        self.assertFalse(latest["last_turn_partial"])
        self.assertTrue(cost.notice(latest).startswith("Session ≈ $0.72"))
        self.assertIn("turn ≈ $0.48", cost.notice(latest))
        for private in ("private-first", "private-second", MAIN, CHILD, NESTED):
            self.assertNotIn(private, json.dumps(latest))

    def test_by_turn_preserves_order_and_both_route_totals(self):
        self.log(
            MAIN,
            None,
            call("a", 1, turn="z-first"),
            call("b", 2, model="openai." + MODEL, turn="a-second"),
            event("compacted"),
            call("c", 3, turn="z-first"),
            call("c", 3, turn="z-first"),
        )
        self.log(
            CHILD,
            MAIN,
            call("w1", 1, CHILD, root="a-second"),
            call("w2", 2, CHILD, "openai." + MODEL, root="z-first"),
            call("w3", 3, CHILD, "openai." + MODEL, root="orphan"),
        )
        self.log(NESTED, CHILD, call("w4", 1, NESTED, root="a-second"))
        report = cost.estimate(self.home, MAIN, show_ids=True, by_turn=True)
        first, second = report["turns"]
        self.assertEqual([first["index"], second["index"]], [1, 2])
        self.assertEqual(first["main_usd"], 0.24)
        self.assertEqual(first["workers_usd"], 0.12)
        self.assertEqual(first["workers_usd_if_regional"], 0.132)
        self.assertEqual(second["main_usd_if_regional"], 0.132)
        self.assertEqual(second["workers_usd"], 0.24)
        self.assertTrue(second["partial"])
        self.assertEqual(report["last_turn_usd"], first["usd"])
        self.assertEqual(report["unattributed_usd"], 0.12)
        self.assertEqual(report["unattributed_usd_if_regional"], 0.132)
        self.assertEqual(report["unattributed_priced_calls"], 1)
        for suffix, key in (("", "estimated_standard_usd"), ("_if_regional", "usd_if_regional")):
            charges = sum(row["usd" + suffix] for row in report["turns"])
            self.assertAlmostEqual(charges + report["unattributed_usd" + suffix], report[key])
        self.assertNotIn("models", report)
        self.assertNotIn("recorded_ids", report)
        self.assertNotIn("turns", cost.estimate(self.home, MAIN))

    def test_by_turn_partial_unknown_and_legacy(self):
        self.log(
            MAIN,
            None,
            call("a", 1, model="unknown-model", turn="x"),
            call("b", 2, turn="y"),
            call("c", 3, turn="z"),
        )
        self.log(CHILD, MAIN, call("d", 1, CHILD, "unknown-model", root="y"))
        report = cost.estimate(self.home, MAIN, by_turn=True)
        first, second, third = report["turns"]
        self.assertIsNone(first["usd"])
        self.assertIsNone(first["main_usd"])
        self.assertEqual(first["unpriced_calls"], 1)
        self.assertEqual(second["usd"], 0.12)
        self.assertIsNone(second["workers_usd"])
        self.assertTrue(second["partial"])
        self.assertEqual(third["workers_usd"], 0)
        self.assertFalse(third["partial"])
        self.assertNotIn("usd_if_regional", third)
        self.assertEqual(report["unattributed_usd"], 0)
        self.log(MAIN, None, event("turn_context", model=MODEL), legacy(1))
        report = cost.estimate(self.home, MAIN, by_turn=True)
        self.assertEqual(report["turns"], [])
        self.assertEqual(report["unattributed_usd"], report["estimated_standard_usd"])
        self.assertEqual(report["unattributed_unpriced_calls"], 1)

    def test_by_turn_cli_omits_identifiers(self):
        self.log(
            MAIN,
            None,
            call("private-id", 1, model="private-model", turn="private-turn"),
            call("b", 2, turn="another-turn"),
        )
        output = subprocess.check_output(
            [sys.executable, "-IB", str(RUNTIME / "cost.py"), "--by-turn"],
            env=dict(
                HOME=str(self.home),
                CODEX_HOME=str(self.home),
                CODEX_THREAD_ID=MAIN,
                PATH=os.defpath,
            ),
            text=True,
        )
        self.assertEqual(len(json.loads(output)["turns"]), 2)
        for private in (MAIN, "private-", "another-turn", MODEL, "models", "recorded_ids"):
            self.assertNotIn(private, output)

    def test_turn_excludes_workers_without_a_verified_root(self):
        self.log(MAIN, None, call("a", 1))
        self.log(
            CHILD,
            MAIN,
            call("b", 1, CHILD),  # Local turn ID happens to match the owner's.
            call("c", 2, CHILD, root="unrecognized"),
            call("d", 3, CHILD, root=["turn"]),
        )
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["estimated_standard_usd"], 0.48)
        self.assertEqual(r["last_turn_usd"], 0.12)
        self.assertTrue(r["last_turn_partial"])
        self.assertEqual(r["last_turn_worker_calls"], 0)
        self.assertIn("turn subtotal", cost.notice(r))
        self.assertEqual(r["warnings"], [])  # Whole-session attribution is intact.

    def test_turn_pending_missing_and_legacy_ids(self):
        self.log(MAIN, None, call("a", 1, turn="old"))
        self.log(CHILD, MAIN, call("b", 1, CHILD, root="pending"))
        pending = cost.estimate(self.home, MAIN, "pending")
        self.assertIsNone(pending["last_turn_usd"])
        self.assertIn("latest turn pending", cost.notice(pending))
        self.log(MAIN, None, call("a", 1), call("b", 2, turn=None))
        self.assertIsNone(cost.estimate(self.home, MAIN)["last_turn_usd"])
        self.log(MAIN, None, event("turn_context", model=MODEL, turn_id="legacy"), legacy(1))
        self.assertIsNone(cost.estimate(self.home, MAIN, "legacy")["last_turn_usd"])

    def test_turn_ambiguous_rates_and_unpriced_calls(self):
        self.log(
            MAIN,
            None,
            call("a", 1, turn="old"),
            call("b", 2, model="openai." + MODEL, turn="new"),
            call("c", 3, model="unsupported", turn="new"),
        )
        self.log(CHILD, MAIN, call("d", 1, CHILD, "us.openai." + MODEL, root="new"))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["last_turn_usd"], 0.252)
        self.assertEqual(r["last_turn_usd_if_regional"], 0.264)
        self.assertEqual(r["last_turn_unpriced_calls"], 1)
        self.assertTrue(r["last_turn_partial"])
        self.assertIn("turn subtotal ≈ $0.25 global / $0.26 regional", cost.notice(r))
        old = cost.estimate(self.home, MAIN, "old")
        self.assertNotIn("last_turn_usd_if_regional", old)
        self.assertFalse(old["last_turn_partial"])
        self.log(MAIN, None, call("e", 1), call("f", 2, model="unsupported", turn="last"))
        r = cost.estimate(self.home, MAIN)
        self.assertIsNone(r["last_turn_usd"])
        self.assertIn("turn unpriced", cost.notice(r))

    def test_unpriced(self):
        self.log(MAIN, None, call("a", 1), call("b", 2, model="unpriced-model"))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["estimated_standard_usd"], 0.12)
        self.assertIn("partial", cost.notice(r))
        self.assertNotIn("unpriced-model", cost.notice(r))

    def test_bedrock_session_reprices_earlier_turns(self):
        sol = "gpt-6.2-sol"
        cost.RATES[sol] = [dict(FIXED, short=[2, 0.1, 2.5, 5, 10])]
        entries = [
            call(str(n), n, model="openai." + (sol if n <= 7 else MODEL)) for n in range(1, 14)
        ]
        self.log(MAIN, None, *entries[:11])
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["estimated_standard_usd"], 0.69)
        self.assertEqual(r["models"][sol]["calls"], 7)
        self.assertEqual(r["models"][MODEL]["calls"], 4)
        self.log(MAIN, None, *entries[:11], event("compacted"), *entries[11:])
        result = cost.estimate(self.home, MAIN)
        self.assertEqual(result["estimated_standard_usd"], 0.93)
        self.assertEqual(result["warnings"], [])
        self.assertIn("$0.93", cost.notice(result))

    def test_bedrock_exact_overrides_and_unknowns(self):
        alias = "openai." + MODEL
        self.assertEqual(cost.rate_key("bedrock/" + alias), MODEL)
        self.assertEqual(cost.rate_key("openai/" + MODEL), MODEL)
        self.assertEqual(cost.rate_key(MODEL + "-2026-12-01"), MODEL)
        for slug in ("other." + MODEL, alias + "-custom", "openai.gpt-unknown"):
            self.assertNotIn(cost.rate_key(slug), cost.RATES)
        cost.RATES[alias] = [FIXED]
        self.assertEqual(cost.rate_key(alias), alias)

    def test_all_verified_bedrock_ids(self):
        # Independent fixtures in AWS input/read/write/output order. Each fixture
        # exercises the full calculator, not just resolve() or the installed keys.
        fixtures = {
            "gpt-6.3-astra": (8, 0.4, 10, 40),
            "gpt-6.2-astra": (8, 0.4, 10, 40),
            "gpt-6.2-sol": (2, 0.1, 2.5, 10),
            "gpt-6.1-sol": (2, 0.1, 2.5, 10),
            "gpt-6.1-terra": (1, 0.05, 1.25, 5),
            "gpt-6-astra": (10, 1, 12.5, 50),
            "gpt-6-sol": (2, 0.2, 2.5, 10),
            "gpt-6-luna": (0.1, 0.01, 0.125, 0.5),
            "gpt-5.6-terra": (2, 0.2, 2.5, 12),
            "gpt-5.6-sol": (4, 0.4, 5, 20),
            "gpt-5.6-luna": (0.2, 0.02, 0.25, 1.2),
        }
        original = cost.load_prices(RUNTIME / "prices.json")
        self.assertTrue(set(fixtures) <= set(original["models"]))
        self.assertEqual(set(fixtures), set(original["bedrock"]))
        with (
            patch.dict(cost.RATES, original["models"], clear=True),
            patch.dict(cost.BOOK, bedrock_route="auto"),
        ):
            for slug, (a, b, c, d) in fixtures.items():
                for prefix, factor in [
                    ("openai.", 1),
                    ("global.openai.", 1),
                    ("us.openai.", 1.1),
                    ("bedrock/us.openai.", 1.1),
                    ("bedrock/global.openai.", 1),
                    ("bedrock_mantle/openai.", 1.1),
                    ("litellm/bedrock/us.openai.", 1.1),
                ]:
                    raw = prefix + slug
                    with self.subTest(raw=raw):
                        self.assertEqual(cost.rate_key(raw), slug)
                        for i in (272000, 272001):
                            x = call("x", 1, model=raw)
                            x["payload"]["usage"] = dict(
                                input_tokens=i,
                                cached_input_tokens=40000,
                                cache_write_input_tokens=10000,
                                output_tokens=7000,
                                total_tokens=i + 7000,
                            )
                            x["payload"]["thread_token_usage"]["total_tokens"] = i + 7000
                            self.log(MAIN, None, x)
                            r = cost.estimate(self.home, MAIN)
                            expected = (
                                (a * (i - 50000) + b * 40000 + c * 10000) * (2 if i > 272000 else 1)
                                + 7000 * d * (1.5 if i > 272000 else 1)
                            ) / 1e6
                            self.assertAlmostEqual(r["estimated_standard_usd"], expected * factor)
                            self.assertEqual(r["warnings"], [])
                            if prefix == "openai.":
                                self.assertAlmostEqual(r["usd_if_regional"], expected * 1.1)
                            else:
                                self.assertNotIn("usd_if_regional", r)
                            self.assertNotIn("usd_if_all_writes_12h", r)

    def test_catalog_formats(self):
        for outer, field in (("data", "id"), ("models", "slug")):
            ids = [MODEL, "openai." + MODEL, "bedrock/us.openai." + MODEL, "acme/" + MODEL, MODEL]
            with patch.dict(cost.BOOK, bedrock_route="auto"):
                r = cost.check_catalog({outer: [{field: key} for key in ids] + [{}, None]})
            self.assertEqual(r["available"], [MODEL, "bedrock/us.openai." + MODEL])
            self.assertEqual(r["ambiguous_route"], ["openai." + MODEL])
            self.assertEqual(r["unpriced"], ["acme/" + MODEL])
            self.assertEqual(r["invalid"], 2)
        with self.assertRaises(ValueError):
            cost.check_catalog({"error": "403"})

    def test_alias_diagnostics_are_opt_in(self):
        self.log(MAIN, None, call("a", 1, model="@demo/team-sol"))
        with patch.dict(cost.ALIASES, {"@demo/team-sol": "global.openai." + MODEL}):
            plain = cost.estimate(self.home, MAIN)
            self.assertNotIn("@demo", json.dumps(plain))
            details = cost.estimate(self.home, MAIN, show_ids=True)
            self.assertEqual(
                details["recorded_ids"]["@demo/team-sol"], dict(price_key=MODEL, route="global")
            )
            self.assertEqual(plain["estimated_standard_usd"], details["estimated_standard_usd"])

    def test_router_boundaries(self):
        for name in [
            "private/" + MODEL,
            "other/bedrock/" + MODEL,
            "eu.openai." + MODEL,
            MODEL + "-latest",
            MODEL + "-2026-99-32",
            "us.openai." + MODEL + "-trial",
        ]:
            self.assertNotIn(cost.rate_key(name), cost.RATES)
        for name in ["openai/responses/" + MODEL, "openrouter/openai/" + MODEL, "litellm/" + MODEL]:
            self.assertEqual(cost.rate_key(name), MODEL)
        name = "private/" + MODEL
        with patch.dict(cost.ALIASES, {name: MODEL}):
            self.assertEqual(cost.rate_key(name), MODEL)
        with patch.dict(cost.RATES, {name: [FIXED]}):
            self.assertEqual(cost.rate_key(name), name)

    def test_route_preference(self):
        self.log(
            MAIN,
            None,
            call("a", 1, model="openai." + MODEL),
            call("b", 2, model="global.openai." + MODEL),
        )
        with patch.dict(cost.BOOK, bedrock_route="regional"):
            r = cost.estimate(self.home, MAIN)
            self.assertEqual(r["main_usd"], 0.252)
            self.assertNotIn("usd_if_regional", r)
        with patch.dict(cost.BOOK, bedrock_route="auto"):
            r = cost.estimate(self.home, MAIN)
            self.assertEqual(r["main_usd"], 0.24)
            self.assertEqual(r["usd_if_regional"], 0.252)

    def test_reused_response_id(self):
        self.log(MAIN, None, call("shared", 1), call("shared", 2), call("shared", 2))
        self.log(CHILD, MAIN, call("shared", 1), call("shared", 1, CHILD))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["priced_calls"], 3)
        self.assertEqual(r["estimated_standard_usd"], 0.36)

    def test_no_id_duplicate(self):
        self.log(MAIN, None, call(None, 1), call(None, 1), call(None, 2))
        self.assertEqual(cost.estimate(self.home, MAIN)["main_usd"], 0.24)

    def test_legacy_reset_does_not_rebill(self):
        ctx = event("turn_context", model=MODEL)
        self.log(MAIN, None, ctx, legacy(1), event("compacted"), legacy(0), legacy(1))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["main_usd"], 0.24)
        self.assertTrue(r["warnings"])

    def test_malformed_record_isolated(self):
        bad = call("a", 1)
        bad["payload"]["usage"] = dict(USAGE, input_tokens=None)
        malformed = call("b", 2)
        malformed["payload"]["thread_token_usage"]["total_tokens"] = "invalid"
        malformed["payload"]["response_id"] = []
        self.log(
            MAIN, None, bad, malformed, call("c", 3), dict(type="token_usage_record", payload=[])
        )
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["main_usd"], 0.24)
        self.assertIn("partial", cost.notice(r))

    def test_all_unknown_is_not_zero(self):
        self.log(MAIN, None, call("unknown", 1, model="unpriced-sku"))
        r = cost.estimate(self.home, MAIN)
        self.assertIsNone(r["estimated_standard_usd"])
        self.assertIsNone(r["main_usd"])
        self.assertNotIn("$0.00", cost.notice(r))
        self.assertEqual(r["unpriced_calls"], 1)

    def test_unknown_worker_does_not_look_free(self):
        self.log(MAIN, None, call("a", 1))
        self.log(CHILD, MAIN, call("child", 1, CHILD, "unknown-model"))
        r = cost.estimate(self.home, MAIN)
        self.assertIsNone(r["linked_workers_usd"])
        self.assertIn("partial", cost.notice(r))

    def test_corrupt_prices_rejected(self):
        f = self.home / "test-prices.json"
        for data in ['{"models":1,"models":2}', '{"unit":"USD"}']:
            f.write_text(data)
            with self.assertRaises((ValueError, KeyError)):
                cost.load_prices(f)
        for key, value in [
            ("bedrock_route", "foo"),
            ("aliases", {"my-name": "missing"}),
            ("review_after_days", 0),
        ]:
            book = dict(cost.BOOK, **{key: value})
            f.write_text(json.dumps(book))
            with self.assertRaises(ValueError):
                cost.load_prices(f)

    def test_both_cache_write_rates_and_mixed_versions(self):
        entry = call("first", 1)
        entry["payload"]["usage"] = dict(
            USAGE, cached_input_tokens=5000, cache_write_input_tokens=1000
        )
        self.log(MAIN, None, entry)
        result = cost.estimate(self.home, MAIN)
        self.assertEqual(result["estimated_standard_usd"], 0.084)
        self.assertEqual(result["usd_if_all_writes_12h"], 0.094)
        cost.RATES[MODEL] = [dict(FIXED, **{"from": "2026-12-21"})]
        entry["timestamp"] = "2026-12-20T10:00:00Z"
        self.log(MAIN, None, entry, call("second", 2))
        result = cost.estimate(self.home, MAIN)
        self.assertTrue(result["warnings"])
        self.assertEqual(result["estimated_standard_usd"], 0.12)

    def test_route_split_sums_and_cache_is_main_only(self):
        entry = call("a", 1, model="openai." + MODEL)
        entry["payload"]["usage"] = dict(
            USAGE, cached_input_tokens=7500, cache_write_input_tokens=1000
        )
        self.log(MAIN, None, entry)
        self.log(CHILD, MAIN, call("b", 1, CHILD))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["last_main_cache_hit_pct"], 75)
        self.assertAlmostEqual(sum(r["components_usd"].values()), r["estimated_standard_usd"])
        self.assertAlmostEqual(sum(r["components_usd_if_regional"].values()), r["usd_if_regional"])
        self.assertEqual(r["components_usd"]["cache_read"], 0.003)
        self.assertEqual(r["components_usd"]["fresh_input"], 0.092)
        self.assertEqual(r["components_usd"]["output"], 0.08)

    def test_display_rounding(self):
        for value, expected in [
            (0.285, "$0.29"),
            (0.28499, "$0.28"),
            (0.005, "$0.00500"),
            (0.000001, "<$0.00001"),
            (1234.125, "$1,234.13"),
        ]:
            self.assertEqual(cost.money(value), expected)

    def test_boundaries(self):
        self.assertAlmostEqual(
            cost.price(cost.rates_for(MODEL, 272000, ""), 272000, 0, 0, 0), 2.176
        )
        self.assertAlmostEqual(
            cost.price(cost.rates_for(MODEL, 300000, ""), 300000, 100000, 100000, 100000), 9.68
        )
        cost.RATES[MODEL] = [FIXED, dict(FIXED, **{"from": "2027-01-01", "short": [1, 2, 3, 4, 5]})]
        self.assertEqual(cost.rates_for(MODEL, 1, "2026-12-31")[0], 8)
        self.assertEqual(cost.rates_for(MODEL, 1, "2027-01-01")[0], 1)
        self.assertIsNone(cost.rates_for(MODEL, 1, ""))

    def test_packaged_rates(self):
        book = cost.load_prices(RUNTIME / "prices.json")
        for slug, versions in book["models"].items():
            self.assertTrue(slug)
            with patch.dict(cost.RATES, {slug: versions}):
                for v in versions:
                    day = v["from"] or "0001-01-01"
                    self.assertEqual(cost.rates_for(slug, v["above"], day), v["short"])
                    self.assertEqual(cost.rates_for(slug, v["above"] + 1, day), v["long"])
                    self.assertTrue(v["source"].strip())

    def test_contradictory_gateway_names(self):
        for raw in [
            "bedrock/gpt-6.2-astra",
            "bedrock_mantle/gpt-6.2-astra",
            "bedrock_mantle/global.openai.gpt-6.2-astra",
            "openai/global.openai.gpt-6.2-astra",
            "openrouter/bedrock/" + MODEL,
            "openai/openai/" + MODEL,
            "openai/private/" + MODEL,
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(cost.check_catalog({"data": [{"id": raw}]})["unpriced"], [raw])

    def test_verified_public_wrappers(self):
        for prefix in (
            "",
            "openai/",
            "openrouter/openai/",
            "vercel/openai/",
            "openai/responses/",
            "litellm/",
            "litellm/openai/",
        ):
            with self.subTest(prefix=prefix):
                self.assertEqual(cost.resolve(prefix + MODEL), (MODEL, None))
        self.assertEqual(cost.resolve("litellm/bedrock/us.openai." + MODEL), (MODEL, "regional"))

    def test_documented_private_deployments(self):
        aliases = {
            "@prod/sol": MODEL,
            "catalog.schema.sol": "global.openai." + MODEL,
            "team-astra-us": "us.openai." + MODEL,
        }
        f = self.home / "prices.json"
        f.write_text(json.dumps(dict(cost.load_prices(RUNTIME / "prices.json"), aliases=aliases)))
        aliases = cost.load_prices(f)["aliases"]
        with patch.dict(cost.ALIASES, aliases, clear=True):
            for n, (key, route) in enumerate(zip(aliases, [None, "global", "regional"]), 1):
                self.assertEqual(cost.resolve(key), (MODEL, route))
                self.log(MAIN, None, call(str(n), 1, model=key))
                r = cost.estimate(self.home, MAIN)
                self.assertAlmostEqual(r["main_usd"], 0.132 if route == "regional" else 0.12)
        for target in ["private/nope", "openai." + MODEL, "team-sol"]:
            f.write_text(
                json.dumps(
                    dict(cost.load_prices(RUNTIME / "prices.json"), aliases={"team-sol": target})
                )
            )
            with self.assertRaises(ValueError):
                cost.load_prices(f)

    def test_ownerless_history_is_not_billed_twice(self):
        duplicate = call("a", 1)
        del duplicate["payload"]["thread_id"]
        self.log(MAIN, None, call("a", 1))
        self.log(CHILD, MAIN, duplicate, call("b", 1, CHILD))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["priced_calls"], 2)
        self.assertEqual(r["estimated_standard_usd"], 0.24)
        self.assertTrue(r["warnings"])

    def test_write_lifetime_and_bedrock_route_vary_independently(self):
        entry = call("a", 1)
        entry["payload"]["usage"] = dict(USAGE, cache_write_input_tokens=10000)
        self.log(MAIN, None, entry, call("b", 2, model="openai." + MODEL))
        r = cost.estimate(self.home, MAIN)
        self.assertEqual(r["estimated_standard_usd"], 0.26)
        self.assertEqual(r["usd_if_regional"], 0.272)
        self.assertEqual(r["usd_if_all_writes_12h"], 0.36)
        self.assertEqual(r["usd_if_regional_and_public_writes_12h"], 0.372)


if __name__ == "__main__":
    unittest.main()
