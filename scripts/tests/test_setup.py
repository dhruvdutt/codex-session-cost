"""Offline installation and upgrade regressions using only temporary Codex homes."""

import argparse
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

MAIN = str(uuid.uuid4())
RUNTIME = Path(__file__).resolve().parents[1]
HERE = RUNTIME.parent if RUNTIME.name == "scripts" else RUNTIME
SPEC = importlib.util.spec_from_file_location("cost_setup", RUNTIME / "setup.py")
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class SetupTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.home = Path(fixture.name).resolve() / "Codex's home $USER"
        self.home.mkdir()
        self.file = self.home / "hooks.json"
        self.dest = self.home / "skills/session-cost"
        self.env = dict(
            HOME=str(self.home), CODEX_HOME=str(self.home), PATH=os.environ.get("PATH", "")
        )

    def run_setup(self, *args, installed=False, expect_error=False):
        path = (self.dest if installed else RUNTIME) / "setup.py"
        result = subprocess.run(
            [sys.executable, "-IB", str(path), *args], env=self.env, capture_output=True, text=True
        )
        if expect_error:
            self.assertNotEqual(result.returncode, 0)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def read_groups(self):
        return json.loads(self.file.read_text())["hooks"].get("Stop", [])

    def test_preserves_and_removes_grouped_hook(self):
        self.run_setup("--banner")
        ours = self.read_groups()[0]["hooks"][0]
        self.assertEqual(
            shlex.split(ours["command"])[3:], [str(self.dest / "cost.py"), "--hook", "--banner"]
        )
        ours["enabled"] = False
        other = dict(type="command", command="echo unrelated")
        similar = dict(
            type="command", statusMessage=setup.LABEL, command="echo other-session-cost/cost.py"
        )
        config = {
            "hooks": {
                "Stop": [{"hooks": [other, ours, similar]}, {"hooks": [ours]}],
                "SessionStart": [{"hooks": [other]}],
            }
        }
        self.file.write_text(json.dumps(config))
        self.run_setup("--upgrade")
        self.assertEqual(self.read_groups(), [{"hooks": [other, ours, similar]}])
        before = self.file.read_bytes()
        self.run_setup("--upgrade")
        self.assertEqual(before, self.file.read_bytes())
        self.run_setup(installed=True)
        handler = self.read_groups()[0]["hooks"][1]
        self.assertFalse(handler["enabled"])
        self.assertNotIn("--banner", shlex.split(handler["command"]))
        self.run_setup("--remove", installed=True)
        self.assertEqual(self.read_groups(), [{"hooks": [other, similar]}])
        self.assertEqual(
            json.loads(self.file.read_text())["hooks"]["SessionStart"],
            config["hooks"]["SessionStart"],
        )
        self.assertTrue((self.dest / "cost.py").is_file())

    def test_price_upgrade(self):
        self.run_setup("--banner")
        hook = self.file.read_bytes()
        prices = self.dest / "prices.json"
        original = json.loads(prices.read_text())
        old = json.loads(prices.read_text())
        old["checked"] = "2025-01-01"
        old["review_after_days"] = 37
        old["note"] = "retain local metadata"
        slug, missing = list(old["models"])[:2]
        old["models"][slug][0]["short"][0] = 7.25
        old["models"].pop(missing)
        old.pop("bedrock", None)
        prices.write_text(json.dumps(old))
        before = prices.read_bytes()
        self.run_setup(expect_error=True)
        self.assertEqual(prices.read_bytes(), before)
        self.run_setup("--upgrade")
        self.assertEqual(self.file.read_bytes(), hook)
        self.assertEqual(
            next(self.home.glob("previous-session-cost-*/session-cost/prices.json")).read_bytes(),
            before,
        )
        merged = json.loads(prices.read_text())
        self.assertEqual(merged["models"][slug], old["models"][slug])
        self.assertEqual(merged["models"][missing], original["models"][missing])
        self.assertEqual(merged.get("bedrock"), original.get("bedrock"))
        for key in ("note", "checked", "review_after_days"):
            self.assertEqual(merged[key], old[key])
        self.run_setup("--upgrade")
        self.assertEqual(len(list(self.home.glob("previous-session-cost-*"))), 1)

    def test_merge_history(self):
        old = {
            "models": {"public": [1, 2]},
            "bedrock": {"public": [3, 4]},
            "checked": "2025-01-01",
            "order": [],
            "unit": "u",
        }
        new = {
            "models": {"public": [8], "extra": [5]},
            "bedrock": {"public": [6], "extra": [7]},
            "checked": "2026-01-01",
            "order": [],
            "unit": "u",
            "new_key": True,
        }
        merged = json.loads(setup.merged_prices(setup.encode(old), setup.encode(new)))
        self.assertEqual(merged["models"], {"public": [1, 2], "extra": [5]})
        self.assertEqual(merged["bedrock"], {"public": [3, 4], "extra": [7]})
        self.assertTrue(merged["new_key"])
        self.assertEqual(merged["checked"], "2025-01-01")

    def test_merge_extends_exact_history_but_keeps_custom_prices(self):
        common = {"order": [], "unit": "u"}
        old = dict(common, checked="2025-01-01")
        new = dict(common, checked="2026-01-01")
        first = {"from": None, "rate": 2}
        revised = {"from": "2025-05-01", "rate": 3}
        latest = {"from": "2026-01-01", "rate": 4}
        override = dict(first, rate=1)
        for key in ("models", "bedrock"):
            old[key] = {
                "public": [first],
                "custom": [override],
                "mixed": [first, override],
                "newer": [first, revised, latest],
                "undated": [first],
            }
            new[key] = {
                "public": [first, revised, latest],
                "custom": [first, revised],
                "mixed": [first, revised, latest],
                "newer": [first, revised],
                "undated": [first, override],
            }
        raw = setup.merged_prices(setup.encode(old), setup.encode(new))
        merged = json.loads(raw)
        for key in ("models", "bedrock"):
            self.assertEqual(merged[key]["public"], [first, revised, latest])
            for name in ("custom", "mixed", "newer", "undated"):
                self.assertEqual(merged[key][name], old[key][name])
        self.assertEqual(merged["checked"], "2025-01-01")
        self.assertEqual(setup.merged_prices(raw, setup.encode(new)), raw)

    def test_invalid_price_blocks_upgrade(self):
        self.run_setup()
        prices = self.dest / "prices.json"
        data = json.loads(prices.read_text())
        next(iter(data["models"].values()))[0]["short"] = [-1] * 5
        prices.write_text(json.dumps(data))
        original = prices.read_bytes()
        settings = self.file.read_bytes()
        self.run_setup("--upgrade", expect_error=True)
        self.assertEqual(prices.read_bytes(), original)
        self.assertEqual(self.file.read_bytes(), settings)
        self.assertFalse(list(self.home.glob("previous-session-cost-*")))

    def test_bad_hooks_and_symlinks(self):
        self.file.write_text('{"hooks":{},"hooks":{}}')
        self.run_setup(expect_error=True)
        self.assertFalse(self.dest.exists())
        other = self.home / "other.json"
        self.file.rename(other)
        self.file.symlink_to(other)
        self.run_setup(expect_error=True)
        self.assertFalse(self.dest.exists())
        self.assertEqual(other.read_text(), '{"hooks":{},"hooks":{}}')

    def test_hook_write_failure_rolls_back_install(self):
        self.run_setup()
        marker = self.dest / "README.md"
        marker.write_text("previous version")
        self.file.rename(self.home / "saved.json")
        args = argparse.Namespace(
            upgrade=True, remove=False, banner=True, cli_only=False, uninstall=False
        )
        with patch.object(setup.os, "replace", side_effect=PermissionError("mock write failed")):
            with self.assertRaises(PermissionError):
                setup.install(self.home, HERE, args)
        self.assertEqual(marker.read_text(), "previous version")
        self.assertFalse(self.file.exists())

    def test_cli_only_skips_hook_file(self):
        # Neither rewriting nor requiring a valid hook file is acceptable.
        self.file.write_text("deliberately invalid JSON")
        self.run_setup("--cli-only")
        self.assertTrue((self.dest / "footer.py").is_file())
        for name in ("LICENSE", ".github/docs/NOTICE", ".github/docs/TROUBLESHOOTING.md", ".github/docs/GATEWAYS.md"):
            self.assertEqual((self.dest / name).read_bytes(), (HERE / name).read_bytes())
        (self.dest / "README.md").write_text("old copy")
        self.run_setup("--upgrade", "--cli-only")
        self.assertEqual(self.file.read_text(), "deliberately invalid JSON")
        self.assertEqual((self.dest / "README.md").read_bytes(), (HERE / "README.md").read_bytes())

    def test_plain_upgrade_keeps_manual_mode(self):
        self.run_setup("--cli-only")
        self.assertFalse(self.file.exists())
        (self.dest / "README.md").write_text("old copy")
        self.run_setup("--upgrade")
        self.assertFalse(self.file.exists())
        self.run_setup(installed=True)
        self.assertEqual(len(self.read_groups()), 1)
        self.run_setup("--remove", installed=True)
        settings = self.file.read_bytes()
        self.run_setup("--upgrade")
        self.assertEqual(self.file.read_bytes(), settings)

    def test_uninstall_preserves_other_configuration(self):
        unrelated = dict(type="command", command="echo unchanged")
        settings = {"hooks": {"Stop": [{"hooks": [unrelated]}]}}
        self.file.write_text(json.dumps(settings))
        config = self.home / "config.toml"
        config.write_text("[mcp_servers.another]\n")
        self.run_setup()
        prices = self.dest / "prices.json"
        before = prices.read_bytes()
        self.run_setup("--uninstall", installed=True)
        self.assertFalse(self.dest.exists())
        self.assertEqual(json.loads(self.file.read_text()), settings)
        self.assertEqual(config.read_text(), "[mcp_servers.another]\n")
        restored = next(self.home.glob("previous-session-cost-*/session-cost/prices.json"))
        self.assertEqual(restored.read_bytes(), before)
        self.run_setup("--uninstall")
        self.assertEqual(json.loads(self.file.read_text()), settings)
        self.assertEqual(len(list(self.home.glob("previous-session-cost-*"))), 1)

    def test_protects_source_checkout(self):
        self.run_setup()
        settings = self.file.read_bytes()
        (self.dest / ".git").mkdir()
        marker = self.dest / "README.md"
        marker.write_text("local source edits")
        self.run_setup("--uninstall", expect_error=True)
        self.run_setup("--upgrade", expect_error=True)
        self.assertEqual(marker.read_text(), "local source edits")
        self.assertEqual(self.file.read_bytes(), settings)
        self.assertFalse(list(self.home.glob("previous-session-cost-*")))

    def test_uninstall_rolls_back_hook_error(self):
        self.run_setup()
        settings = self.file.read_bytes()
        args = argparse.Namespace(
            upgrade=False, remove=True, banner=False, cli_only=False, uninstall=True
        )
        with patch.object(setup.os, "replace", side_effect=PermissionError("mock write failed")):
            with self.assertRaises(PermissionError):
                setup.install(self.home, HERE, args)
        self.assertEqual(self.file.read_bytes(), settings)
        self.assertTrue((self.dest / "prices.json").is_file())

    def test_conflicting_options_do_nothing(self):
        for args in (
            ("--upgrade", "--uninstall"),
            ("--cli-only", "--remove"),
            ("--cli-only", "--banner"),
            ("--uninst",),
        ):
            self.run_setup(*args, expect_error=True)
        self.assertFalse(self.file.exists())
        self.assertFalse(self.dest.exists())


class HookTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.home = Path(fixture.name).resolve()
        self.env = dict(
            PATH=os.environ.get("PATH", ""), CODEX_HOME=str(self.home), HOME=str(self.home)
        )

    def fixture_file(self):
        folder = self.home / "sessions"
        folder.mkdir()
        path = folder / ("rollout-2026-12-21T13-30-10-" + MAIN + ".jsonl")
        usage = dict(input_tokens=10000, output_tokens=1000, total_tokens=11000)
        payload = dict(
            thread_id=MAIN, turn_id="turn", response_id="mock", model="gpt-6.2-astra", usage=usage
        )
        path.write_text(
            json.dumps(
                dict(type="token_usage_record", payload=payload, timestamp="2026-12-21T00:00:00Z")
            )
            + "\n"
        )
        return path

    def test_upgrade_and_missing_data(self):
        old = self.home / "skills/session-cost"
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("older manual version")
        (old / "cost.py").write_text("# old")
        subprocess.run(
            [sys.executable, "-IB", str(RUNTIME / "setup.py")],
            env=self.env,
            check=True,
            capture_output=True,
        )
        self.assertEqual(
            next(self.home.glob("previous-session-cost-*/session-cost/SKILL.md")).read_text(),
            "older manual version",
        )
        result = json.loads(
            subprocess.check_output(
                [sys.executable, "-IB", str(old / "cost.py"), "--hook"],
                env=self.env,
                input=json.dumps(dict(hook_event_name="Stop", session_id=MAIN)),
                text=True,
            )
        )
        self.assertIn("unavailable", result["systemMessage"])

    def test_private_ids_absent_from_summary_and_stop(self):
        path = self.fixture_file()
        path.write_text(path.read_text().replace("gpt-6.2-astra", "@demo/team-route"))
        env = dict(self.env, CODEX_THREAD_ID=MAIN)
        base = [sys.executable, "-IB", str(RUNTIME / "cost.py")]
        summary = subprocess.check_output(base + ["--summary"], env=env, text=True)
        self.assertNotIn("@demo", summary)
        self.assertIsNone(json.loads(summary)["estimated_standard_usd"])
        explicit = subprocess.check_output(base + ["--show-ids"], env=env, text=True)
        self.assertIn("@demo/team-route", json.loads(explicit)["recorded_ids"])
        request = json.dumps(
            dict(hook_event_name="Stop", session_id=MAIN, turn_id="turn", transcript_path=str(path))
        )
        response = subprocess.check_output(base + ["--hook"], env=env, text=True, input=request)
        self.assertNotIn("@demo", response)
        self.assertNotIn("$0.00", response)

    def test_setup_hook_remove(self):
        setup = [sys.executable, "-IB", str(RUNTIME / "setup.py")]
        cfg = self.home / "hooks.json"
        other = {"hooks": [{"type": "command", "command": "echo existing"}]}
        cfg.write_text(json.dumps({"hooks": {"Stop": [other]}}))

        def install(*args):
            subprocess.run(setup + list(args), env=self.env, capture_output=True, check=True)
            return json.loads(cfg.read_text())["hooks"]["Stop"]

        self.assertEqual(len(install()), 2)
        self.assertEqual(install()[0], other)
        path = self.fixture_file()
        hook = [sys.executable, "-IB", str(self.home / "skills/session-cost/cost.py"), "--hook"]

        def run(name):
            data = dict(
                hook_event_name=name,
                turn_id="turn",
                session_id=MAIN,
                transcript_path=str(path),
                last_assistant_message="PRIVATE",
            )
            return json.loads(
                subprocess.check_output(hook, input=json.dumps(data), env=self.env, text=True)
            )

        response = run("Stop")
        self.assertEqual(list(response), ["systemMessage"])
        self.assertNotIn("PRIVATE", response["systemMessage"])
        self.assertIn("Session", response["systemMessage"])
        self.assertEqual(run("SubagentStop"), {})
        self.assertEqual(install("--remove"), [other])


if __name__ == "__main__":
    unittest.main()
