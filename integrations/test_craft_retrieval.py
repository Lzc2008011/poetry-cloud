"""Exercise the portable search and confirm the new readings point to source text."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ENTRY = Path(__file__).resolve().parents[1] / ".agents/skills/compose-wenxin/scripts/find.py"


def find(*args):
    output = subprocess.check_output(
        [sys.executable, "-X", "utf8", "-B", str(ENTRY), *args], encoding="utf-8"
    )
    return json.loads(output)


class CraftRetrieval(unittest.TestCase):
    def test_routes_and_original_queries(self):
        self.assertEqual(find("route", "落叶仿葬花吟")[0]["id"], "P11")
        self.assertEqual(find("route", "连问推进")[0]["id"], "P07")
        self.assertIn("wx-compare-08", [row["id"] for row in find("route", "声音断了 谁接着说")])
        self.assertEqual(find("route", "量子纠缠"), [])
        self.assertEqual(find("work", "山中相送罷")[0]["work_id"], "WX-tang-145")
        self.assertEqual(len(find("work", "送別", "--author", "王維", "--collection", "anthology")), 2)
        self.assertFalse(find("work", "P11a", "--collection", "anthology"))

    def test_paired_source_quotes(self):
        pairs = find("study", "--limit", "12")
        self.assertEqual(len(pairs), 12)
        ids = set()
        for pair in pairs:
            self.assertEqual(len(pair["works"]), 2)
            for item in pair["works"]:
                ident = item["work_id"]
                self.assertNotIn(ident, ids)
                ids.add(ident)
                source, = find("work", ident)
                self.assertTrue(source["url"].startswith("https://"))
                self.assertIn("".join(item["quote"].split()), "".join("".join(source["paragraphs"]).split()))

    def test_each_route_opens_an_entry(self):
        index = ENTRY.parents[1] / "references/route-index.jsonl"
        rows = [json.loads(line) for line in index.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len({row["id"] for row in rows}), 41)
        for row in rows:
            for command in row["open"].split(" / "):
                action, key = command.split(" ", 1)
                self.assertTrue(find(action, key), row["id"])


if __name__ == "__main__":
    unittest.main()
