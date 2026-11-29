import copy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from notion_import import Importer, ImportErrorDetail, UncertainWrite, body_chunks, main, plain


SOURCE = str(UUID(int=1))
REF_SOURCE = str(UUID(int=2))
REF_PAGE = str(UUID(int=3))
CONFIG = {
    "targets": {"atomic": {"data_source_id": SOURCE, "title": "Name", "stable_id": "Notes",
                            "fields": {"statement": {"property": "Statement", "type": "rich_text"}},
                            "relations": {"skills": {"property": "Skills", "target": "ref"}}}},
    "references": {"ref": {"data_source_id": REF_SOURCE, "pages": {"SKL-30": {"page_id": REF_PAGE}}}},
}
RECORD = {"id": "WENXIN-01", "target": "atomic", "title": "示例标题", "body": "正文" * 35_000,
          "fields": {"statement": "要点"}, "relations": {"skills": ["SKL-30"]}, "batch": "example"}


class Fake:
    def __init__(self):
        self.rows = {
            REF_PAGE: {"id": REF_PAGE, "properties": {}, "parent": {"data_source_id": REF_SOURCE}},
        }
        self.blocks = {}
        self.writes = []
        self.failure = None

    def request(self, method, path, payload=None, *, mutation=False):
        if mutation:
            self.writes.append((method, path))
        uri = urlsplit(path)
        parts = uri.path.strip("/").split("/")
        cursor = parse_qs(uri.query).get("start_cursor", ["0"])[0]
        if method == "GET" and parts[0] == "data_sources":
            return {"properties": {
                "Name": {"type": "title"},
                "Notes": {"type": "rich_text"},
                "Statement": {"type": "rich_text"},
                "Skills": {"type": "relation", "relation": {"data_source_id": REF_SOURCE}},
            }}
        if method == "POST" and parts[0] == "data_sources":
            cond = payload["filter"].copy()
            name = cond.pop("property")
            kind, query = next(iter(cond.items()))
            matches = [copy.deepcopy(row) for row in self.rows.values()
                       if row["parent"]["data_source_id"] == parts[1]
                       and plain(row["properties"][name][kind]) == query["equals"]]
            return self.page(matches, payload.get("start_cursor", "0"))
        if method == "POST" and parts == ["pages"]:
            if self.failure == "create_missing":
                self.failure = None
                raise UncertainWrite("lost create before commit")
            page_id = str(UUID(int=len(self.rows) + 8))
            props = self.props(payload["properties"])
            props["Skills"] = {"type": "relation", "relation": []}
            page = {"id": page_id, "parent": payload["parent"], "properties": props}
            self.rows[page_id] = page
            self.blocks[page_id] = []
            if self.failure == "create_committed":
                self.failure = None
                raise UncertainWrite("lost create response")
            return copy.deepcopy(page)
        if parts[0] == "pages":
            if method == "PATCH":
                self.rows[parts[1]]["properties"].update(self.props(payload["properties"]))
            return copy.deepcopy(self.rows[parts[1]])
        if parts[0] == "blocks":
            if method == "PATCH":
                if self.failure == "append_rejected":
                    self.failure = None
                    raise ImportErrorDetail("invalid append")
                if self.failure == "append_missing":
                    self.failure = None
                    raise UncertainWrite("lost append before commit")
                self.blocks[parts[1]].extend(payload["children"])
                if self.failure == "append_committed":
                    self.failure = None
                    raise UncertainWrite("lost append response")
            return self.page(copy.deepcopy(self.blocks[parts[1]]), cursor)
        raise AssertionError((method, path, payload))

    @staticmethod
    def props(payload):
        return {name: {"type": next(iter(prop)), **prop} for name, prop in payload.items()}

    @staticmethod
    def page(items, cursor):
        pos = int(cursor)
        end = pos + 11
        more = len(items) > end
        return {"results": items[pos:end], "has_more": more,
                "next_cursor": str(end) if more else None}


class ImporterTest(unittest.TestCase):
    def setUp(self):
        self.api = Fake()
        self.journal = sqlite3.connect(":memory:")
        self.addCleanup(self.journal.close)
        self.journal.executescript("""
            CREATE TABLE pending(source TEXT, stable_id TEXT, checksum TEXT, PRIMARY KEY(source, stable_id));
            CREATE TABLE verified(source TEXT, stable_id TEXT, page_id TEXT, PRIMARY KEY(source, stable_id));
            CREATE TABLE append_pending(page_id TEXT PRIMARY KEY, block_count INTEGER, checksum TEXT);
        """)

    def run_import(self, mode="apply", record=None, recover=False, batch="example"):
        record = copy.deepcopy(record or RECORD)
        importer = Importer(self.api, CONFIG, {"records": [record]}, self.journal,
                            {record["id"]} if recover else set(), batch)
        return importer.run(mode)[record["id"]]

    def test_plan_apply_verify_and_rerun(self):
        self.assertEqual(self.run_import("plan")["status"], "would-create")
        self.assertFalse(self.api.writes)
        result = self.run_import()
        self.assertEqual(result["status"], "verified")
        self.assertEqual(len(self.api.blocks[result["page_id"]]), len(body_chunks(RECORD["body"])))
        writes = len(self.api.writes)
        self.assertEqual(self.run_import("verify")["status"], "verified")
        self.assertEqual(self.run_import()["status"], "verified")
        self.assertEqual(len(self.api.writes), writes)

    def test_create_response_lost_then_resume(self):
        self.api.failure = "create_committed"
        self.assertEqual(self.run_import()["status"], "error")
        self.assertEqual(self.run_import()["status"], "verified")
        self.assertEqual(self.api.writes.count(("POST", "/pages")), 1)

    def test_append_response_lost_then_resume(self):
        self.api.failure = "append_committed"
        self.assertEqual(self.run_import()["status"], "error")
        result = self.run_import()
        self.assertEqual(result["status"], "verified")
        self.assertEqual(len(self.api.blocks[result["page_id"]]), len(body_chunks(RECORD["body"])))

    def test_missing_create_stays_pending_without_confirmation(self):
        self.api.failure = "create_missing"
        self.assertEqual(self.run_import()["status"], "error")
        self.assertIn("unresolved", self.run_import()["message"])
        self.assertEqual(self.api.writes.count(("POST", "/pages")), 1)
        self.assertEqual(self.run_import(recover=True)["status"], "verified")

    def test_missing_append_stays_pending_without_confirmation(self):
        self.api.failure = "append_missing"
        self.assertEqual(self.run_import()["status"], "error")
        writes = len(self.api.writes)
        self.assertIn("unresolved", self.run_import()["message"])
        self.assertEqual(len(self.api.writes), writes)
        self.assertEqual(self.run_import(recover=True)["status"], "verified")

    def test_definite_append_rejection_can_resume(self):
        self.api.failure = "append_rejected"
        self.assertEqual(self.run_import()["status"], "error")
        self.assertEqual(self.run_import()["status"], "verified")

    def test_conflicting_body_and_removed_relation_are_preserved(self):
        result = self.run_import()
        page_id = result["page_id"]
        original = self.api.blocks[page_id][0]
        self.api.blocks[page_id][0] = {"type": "heading_1"}
        writes = len(self.api.writes)
        self.assertIn("body differs", self.run_import()["message"])
        self.api.blocks[page_id][0] = original
        self.api.rows[page_id]["properties"]["Skills"]["relation"] = []
        self.assertIn("removed", self.run_import()["message"])
        self.assertEqual(len(self.api.writes), writes)

    def test_title_collision_preserves_existing_page(self):
        self.assertEqual(self.run_import()["status"], "verified")
        writes = len(self.api.writes)
        changed = {**RECORD, "id": "WENXIN-02"}
        self.assertIn("same title", self.run_import(record=changed)["message"])
        self.assertEqual(len(self.api.writes), writes)

    def test_pinned_relation_wrong_source(self):
        self.api.rows[REF_PAGE]["parent"]["data_source_id"] = str(UUID(int=100))
        self.assertIn("moved or archived", self.run_import()["message"])
        self.assertFalse(self.api.writes)

    def test_notions_auto_link_preserves_unicode_source_but_wrong_href_conflicts(self):
        original = "https://example.com/文"
        encoded = "https://example.com/%E6%96%87"
        record = {**RECORD, "body": original}
        result = self.run_import(record=record)
        text = self.api.blocks[result["page_id"]][0]["paragraph"]["rich_text"][0]
        text["href"] = encoded
        self.assertEqual(self.run_import("verify", record)["status"], "verified")
        text["href"] = "https://example.com/other"
        self.assertEqual(self.run_import("verify", record)["status"], "error")

    def test_checkpoint_persists_across_cli_invocations(self):
        self.api.failure = "append_committed"
        with TemporaryDirectory() as folder:
            config = Path(folder) / "config.json"
            manifest = Path(folder) / "manifest.json"
            journal = Path(folder) / "journal.sqlite"
            config.write_text(json.dumps(CONFIG), encoding="utf-8")
            manifest.write_text(json.dumps({"records": [RECORD]}), encoding="utf-8")
            args = ["notion_import.py", "apply", "--config", str(config), "--manifest",
                    str(manifest), "--journal", str(journal), "--adapter", "my_adapter:factory"]
            options = type("Adapter", (), {"factory": staticmethod(lambda config: self.api)})
            with patch.object(sys, "argv", args), patch("notion_import.importlib.import_module",
                                                       return_value=options):
                with redirect_stdout(StringIO()) as first:
                    self.assertEqual(main(), 1)
                with redirect_stdout(StringIO()) as second:
                    self.assertEqual(main(), 0)
            self.assertEqual(json.loads(first.getvalue())["records"][RECORD["id"]]["status"], "error")
            self.assertEqual(json.loads(second.getvalue())["records"][RECORD["id"]]["status"], "verified")


if __name__ == "__main__":
    unittest.main()
