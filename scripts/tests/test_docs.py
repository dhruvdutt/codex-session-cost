"""Check the examples that users copy from the public guides."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent if RUNTIME.name == "scripts" else RUNTIME
sys.path[:0] = [str(ROOT), str(RUNTIME)]
import cost  # noqa: E402
import setup  # noqa: E402


class DocsTests(unittest.TestCase):
    def test_local_links_exist(self):
        for doc in [*ROOT.glob("*.md"), *(ROOT / ".github").rglob("*.md")]:
            for url in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                if url.startswith("https://"):
                    continue
                path, _, anchor = url.partition("#")
                target = (doc.parent / path).resolve() if path else doc
                with self.subTest(doc=doc.name, url=url):
                    self.assertTrue(target.is_file())
                    if doc.relative_to(ROOT).as_posix() in setup.FILES:
                        self.assertIn(target.relative_to(ROOT).as_posix(), setup.FILES)
                    if anchor:
                        headings = re.findall(
                            r"^#+ (.*)$", target.read_text(encoding="utf-8"), re.M
                        )
                        self.assertIn(anchor, [h.lower().replace(" ", "-") for h in headings])

    def test_readme_install_prompt_and_offline_images(self):
        doc = (ROOT / "README.md").read_text(encoding="utf-8")
        prompts = re.findall(r"```text\n(.*?)\n```", doc, re.S)
        self.assertEqual(len(prompts), 1)
        for word in ("INSTALL.md", "/statusline", "update"):
            self.assertIn(word, prompts[0])
        repo = "https://github.com/dhruvdutt/codex-session-cost"
        self.assertIn(repo, prompts[0].splitlines())
        self.assertIn(repo, (ROOT / ".github/docs/INSTALL.md").read_text(encoding="utf-8"))
        for link in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", doc):
            self.assertIn(link, setup.FILES)
            self.assertTrue(link.startswith(".github/docs/assets/"))

    def test_custom_examples(self):
        guide = (ROOT / ".github/docs/GATEWAYS.md").read_text(encoding="utf-8")
        snippets = re.findall(r"```json\n(.*?)\n```", guide, re.S)
        self.assertGreaterEqual(len(snippets), 2)
        book = cost.load_prices(RUNTIME / "prices.json")
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "prices.json"
            for snippet in snippets:
                for section, entries in json.loads(snippet).items():
                    book[section].update(entries)
                f.write_text(json.dumps(book), encoding="utf-8")
                cost.load_prices(f)

    def test_catalog_sample(self):
        doc = (ROOT / ".github/docs/GATEWAYS.md").read_text(encoding="utf-8")
        data = doc.split("<<'JSON'\n", 1)[1].split("\nJSON", 1)[0]
        result = subprocess.run(
            [sys.executable, "-IB", str(RUNTIME / "cost.py"), "--check-catalog"],
            input=data,
            text=True,
            capture_output=True,
            check=True,
        )
        values = json.loads(result.stdout)
        self.assertEqual(values["available"], ["openai/gpt-6.2-sol"])
        self.assertEqual(values["unpriced"], ["team-sol"])
        self.assertEqual(values["ambiguous_route"], ["openai.gpt-6.2-sol"])


if __name__ == "__main__":
    unittest.main()
