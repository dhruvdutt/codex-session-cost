"""Exercise real stdio protocol using two completely isolated synthetic chats."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path


class TestFooter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.logs = self.root / "sessions"
        self.logs.mkdir()
        dest = self.root / "skills/session-cost"
        dest.mkdir(parents=True)
        self.dest = dest
        root = Path(__file__).resolve().parents[1]
        runtime = root / "scripts" if (root / "scripts").is_dir() else root
        for file in ("cost.py", "footer.py", "prices.json"):
            shutil.copyfile(runtime / file, dest / file)
        # The installer preserves the user's route. Test both potential rates on
        # a private copy so a regional or global default never changes this test.
        path = dest / "prices.json"
        book = json.loads(path.read_text(encoding="utf-8"))
        book["bedrock_route"] = "auto"
        path.write_text(json.dumps(book), encoding="utf-8")
        self.p = subprocess.Popen(
            [sys.executable, "-ISBu", str(dest / "footer.py"), "--show-cache", "--show-turn"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=dict(PATH=os.environ["PATH"], HOME=str(self.root)),
        )
        self.addCleanup(self.close)
        self.request("initialize", {})

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=4)
        self.p.stdout.close()

    def request(self, method, params):
        print(
            json.dumps(dict(jsonrpc="2.0", method=method, id=12, params=params)),
            file=self.p.stdin,
            flush=True,
        )
        return json.loads(self.p.stdout.readline())

    def snapshot(self, state):
        params = dict(
            uri="ui://session-cost/footer", _meta={"com.openai/codex-statusline-state": state}
        )
        result = self.request("resources/read", params)["result"]["contents"]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["mimeType"], "application/json")
        self.assertEqual(result[0]["uri"], params["uri"])
        return json.loads(result[0]["text"])["children"]

    def log(self, tid, n, model, cached=None, turn=None):
        file = self.logs / ("rollout-2026-12-21T12-00-00-" + tid + ".jsonl")
        u = dict(input_tokens=10000, output_tokens=1000, total_tokens=11000)
        if cached is not None:
            u["cached_input_tokens"] = cached
        payload = dict(
            model=model,
            thread_id=tid,
            turn_id=turn,
            response_id=str(n),
            thread_token_usage=dict(total_tokens=n * 11000),
            usage=u,
        )
        with file.open("a") as out:
            print(
                json.dumps(
                    dict(
                        type="token_usage_record", payload=payload, timestamp="2026-12-21T01:00:00Z"
                    )
                ),
                file=out,
            )

    def render(self, tid, n=1, items=None):
        thread = dict(
            id=tid,
            name="Checkout review",
            workspace=dict(cwd="/demo/project"),
            agent=dict(state="ready"),
            model=dict(display_name="GPT-6.2", reasoning_level="high"),
            usage=dict(total=dict(output_tokens=n * 1000), context=dict(used_percentage=37)),
        )
        params = dict(
            uri="ui://session-cost/footer",
            _meta={
                "com.openai/codex-statusline-state": dict(
                    thread=thread,
                    config=dict(
                        statusline_items=items
                        if items is not None
                        else ["model-with-reasoning", "context-remaining"]
                    ),
                )
            },
        )
        data = self.request("resources/read", params)["result"]["contents"][0]
        self.assertEqual(data["mimeType"], "application/json")
        return data["text"]

    def await_label(self, tid, expected, n=1):
        for _ in range(50):
            text = self.render(tid, n)
            if expected in text:
                return text
            time.sleep(0.02)
        self.fail(text)

    def test_configured_items_in_order(self):
        x = str(uuid.uuid4())
        self.log(x, 1, "global.openai.gpt-6.2-sol")
        self.await_label(x, "$0.03")
        tree = json.loads(
            self.render(
                x,
                items=[
                    "thread-name",
                    "git-branch",
                    "current-dir",
                    "model-with-reasoning",
                    "context-used",
                    "estimated-thread-cost",
                ],
            )
        )
        parts = tree["children"]
        self.assertEqual(
            [p["children"][0] for p in parts if p["type"] == "text"],
            ["Checkout review", "·", "/demo/project", "·", "GPT-6.2 high", "·", "37% context used"],
        )
        self.assertEqual(parts[-2]["type"], "spacer")
        self.assertEqual(parts[-1]["type"], "badge")
        self.assertIn("$0.03", parts[-1]["children"][0])
        self.assertEqual(len(json.loads(self.render(x, items=[]))["children"]), 1)

    def test_cache_ratio_uses_latest_request(self):
        tid = str(uuid.uuid4())
        self.log(tid, 1, "gpt-6.2-sol", cached=1000)
        self.log(tid, 2, "gpt-6.2-sol", cached=9500)
        self.await_label(tid, "cache 95%", 2)

    def test_turn_does_not_repeat_session_total(self):
        tid = str(uuid.uuid4())
        self.log(tid, 1, "gpt-6.2-astra", turn="first")
        self.log(tid, 2, "gpt-6.2-sol", turn="second")
        self.await_label(tid, "≈$0.15 · turn ≈$0.03", 2)

    def test_protocol(self):
        tool = self.request("tools/list", {})["result"]["tools"][0]
        self.assertEqual(tool["title"], "Session cost")
        self.assertEqual(
            tool["_meta"]["openai/ui"]["entrypoints"],
            [dict(type="statusline", resourceUri="ui://session-cost/footer")],
        )
        self.assertIn("error", self.request("tools/call", {"name": "statusline"}))
        self.assertIn("error", self.request("resources/read", dict(uri="file:///tmp/x")))
        self.assertIn("Cost pending", self.render("../not-a-thread"))

    def test_private_by_default(self):
        thread = dict(
            name="private-title",
            workspace=dict(cwd="/private-workdir"),
            model=dict(display_name="GPT-6.3", reasoning_level="high"),
        )
        parts = self.snapshot(dict(thread=thread, account={"secret": "private-key"}))
        self.assertEqual([part["type"] for part in parts], ["text", "spacer", "badge"])
        self.assertEqual(parts[0]["children"], ["GPT-6.3 high"])
        self.assertNotIn("private", json.dumps(parts))
        parts = self.snapshot(dict(thread=thread, config={"statusline_items": []}))
        self.assertEqual([part["type"] for part in parts], ["badge"])

    def test_unknown_and_malformed_fields(self):
        for state in (
            None,
            {"thread": True},
            {
                "account": {"rate_limits": 17},
                "thread": {
                    "permissions": ["private"],
                    "model": 42,
                    "workspace": 7,
                    "usage": {"context": True, "cost": False},
                },
                "config": {"statusline_items": [{}, "unknown", "thread-name"]},
            },
        ):
            parts = self.snapshot(state)
            self.assertEqual(parts[-1]["type"], "badge")
            self.assertIn("Cost pending", parts[-1]["children"][0])
            self.assertNotIn("private", json.dumps(parts))
        self.assertEqual(self.request("resources/read", [])["error"]["code"], -32602)
        self.assertEqual(self.request("ping", {})["result"], {})

    def test_wire_sanitizes_labels_and_rejects_structured_id(self):
        parts = self.snapshot(
            dict(
                thread=dict(model=dict(display_name="GPT\nmodel\x1b")),
                config=dict(statusline_items=["model"]),
            )
        )
        self.assertEqual(parts[0]["children"], ["GPT model"])
        print(
            json.dumps(dict(jsonrpc="2.0", method="ping", id={"key": "secret-value"})),
            file=self.p.stdin,
            flush=True,
        )
        reply = json.loads(self.p.stdout.readline())
        self.assertEqual(reply["error"]["code"], -32600)
        self.assertIsNone(reply["id"])
        self.assertNotIn("secret-value", json.dumps(reply))

    def test_refuses_redirected_calculator(self):
        outside = self.root / "cost.py"
        outside.write_text("raise SystemExit('unexpected import')", encoding="utf-8")
        elsewhere = self.root / "redirect"
        elsewhere.mkdir()
        shutil.copyfile(self.dest / "footer.py", elsewhere / "footer.py")
        shutil.copyfile(self.dest / "prices.json", elsewhere / "prices.json")
        (elsewhere / "cost.py").symlink_to(outside)
        p = subprocess.run(
            [sys.executable, "-ISBu", str(elsewhere / "footer.py")],
            capture_output=True,
            text=True,
            input="",
            cwd=self.root,
            timeout=4,
        )
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Check the local session-cost installation", p.stderr)
        self.assertNotIn("unexpected import", p.stderr)

    def test_switch_and_refresh(self):
        x, y = str(uuid.uuid4()), str(uuid.uuid4())
        self.log(x, 1, "us.openai.gpt-6.2-astra")
        self.log(y, 1, "global.openai.gpt-6.2-sol")
        self.assertIn("63% context left", self.await_label(x, "$0.13"))
        self.assertNotIn("$0.13", self.render(y))
        self.await_label(y, "$0.03")
        self.log(y, 2, "global.openai.gpt-6.2-sol")
        self.await_label(y, "$0.06", 2)
        self.assertNotIn("$0.06", self.render(x))
        self.await_label(x, "$0.13")

    def test_ambiguous(self):
        tid = str(uuid.uuid4())
        self.log(tid, 1, "openai.gpt-6.2-astra")
        self.await_label(tid, "$0.12 global / $0.13 regional")


if __name__ == "__main__":
    unittest.main()
