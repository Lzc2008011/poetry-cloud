"""Idempotent import into existing Notion data sources, using the standard library."""

import argparse
from contextlib import closing
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen
from uuid import UUID


class ImportErrorDetail(Exception):
    """Import cannot safely proceed for this record."""


class UncertainWrite(ImportErrorDetail):
    """A mutation may already have committed."""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def uuid(value):
    return str(UUID(value))


def rich(value):
    return [{"type": "text", "text": {"content": value[i:i + 900]}}
            for i in range(0, len(value), 900)]


def plain(parts, *, allow_auto_links=False):
    if any(
        p.get("type") != "text"
        or not valid_link(p, allow_auto_links)
        or any(value for key, value in p.get("annotations", {}).items()
               if key != "color")
        or p.get("annotations", {}).get("color", "default") != "default"
        for p in parts
    ):
        raise ImportErrorDetail("unexpected formatting or link")
    return "".join(p.get("plain_text", p.get("text", {}).get("content", "")) for p in parts)


def valid_link(part, allow_auto_links):
    content = part.get("text", {})
    link = part.get("href") or (content.get("link") or {}).get("url")
    if not link:
        return True
    return (allow_auto_links and link.startswith(("https://", "http://"))
            and unquote(link) == unquote(content.get("content", "")))


def body_chunks(body):
    return [body[i:i + 900] for i in range(0, len(body), 900)]


def paragraph(chunk):
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich(chunk)}}


class Notion:
    def __init__(self, token, timeout=30, interval=0.4):
        self.token = token
        self.timeout = timeout
        self.interval = interval
        self.last = 0

    def request(self, method, path, payload=None, *, mutation=False):
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": "2025-09-03",
            "Content-Type": "application/json",
        }
        encoded = None if payload is None else canonical(payload).encode("utf-8")
        if encoded is not None and len(encoded) > 480_000:
            raise ImportErrorDetail("request exceeds importer payload limit")
        request = Request("https://api.notion.com/v1" + path, encoded, headers, method=method)
        for attempt in range(5):
            time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    return json.load(response)
            except HTTPError as error:
                if error.code == 429:
                    delay = error.headers.get("Retry-After", "")
                    time.sleep(float(delay) if delay.isdecimal() else 2 ** attempt)
                    continue
                if error.code == 408 or error.code >= 500:
                    if mutation:
                        raise UncertainWrite(f"HTTP {error.code} after mutation") from error
                    time.sleep(2 ** attempt)
                    continue
                details = error.read(8192)
                try:
                    details = json.loads(details).get("message", "")
                except (ValueError, AttributeError):
                    details = ""
                raise ImportErrorDetail(f"{method} {path}: HTTP {error.code} {details}") from error
            except (URLError, OSError, ValueError) as error:
                if mutation:
                    raise UncertainWrite("response lost after mutation") from error
                time.sleep(2 ** attempt)
        raise ImportErrorDetail(f"request retry limit reached: {method} {path}")


def pages(api, path, method="GET", payload=None):
    cursor = None
    seen = set()
    while True:
        query = {"page_size": 100}
        if cursor is not None:
            query["start_cursor"] = cursor
        if method == "GET":
            suffix = "&".join(f"{key}={quote(str(value), safe='')}" for key, value in query.items())
            data = api.request(method, path + "?" + suffix)
        else:
            data = api.request(method, path, {**(payload or {}), **query})
        if data.get("request_status", {}).get("type") == "incomplete":
            raise ImportErrorDetail(f"incomplete paginated response: {path}")
        yield from data["results"]
        if not data["has_more"]:
            return
        cursor = data["next_cursor"]
        if not cursor or cursor in seen:
            raise ImportErrorDetail(f"invalid pagination cursor: {path}")
        seen.add(cursor)


SUPPORTED = {"rich_text", "number", "checkbox", "url", "email", "phone_number", "select", "multi_select", "date"}


def property_payload(kind, value):
    if kind == "rich_text":
        if not isinstance(value, str) or len(value) > 90_000:
            raise ImportErrorDetail("invalid rich_text field")
        value = rich(value)
    elif kind == "select":
        if not isinstance(value, str) or not value:
            raise ImportErrorDetail("select requires a nonempty option name")
        value = {"name": value}
    elif kind == "multi_select":
        if (not isinstance(value, list) or len(value) > 100
                or any(not isinstance(item, str) or not item for item in value)
                or len(set(value)) != len(value)):
            raise ImportErrorDetail("multi_select requires up to 100 distinct option names")
        value = [{"name": item} for item in value]
    elif kind == "number":
        if type(value) not in (int, float) and value is not None:
            raise ImportErrorDetail("number requires a number or null")
        if isinstance(value, float) and not math.isfinite(value):
            raise ImportErrorDetail("number must be finite")
    elif kind == "checkbox":
        if type(value) is not bool:
            raise ImportErrorDetail("checkbox requires a boolean")
    elif kind == "date":
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ImportErrorDetail("date requires YYYY-MM-DD")
        from datetime import date
        date.fromisoformat(value)
        value = {"start": value}
    elif value is not None and (not isinstance(value, str) or len(value) > 2000):
        raise ImportErrorDetail(f"{kind} requires a string of up to 2000 characters or null")
    return {kind: value}


def property_value(prop, kind):
    if prop["type"] != kind:
        raise ImportErrorDetail(f"property has type {prop['type']}, expected {kind}")
    value = prop[kind]
    if kind in {"rich_text", "title"}:
        return plain(value)
    if kind == "select":
        return value["name"] if value else None
    if kind == "multi_select":
        return sorted(item["name"] for item in value)
    if kind == "date":
        return value["start"] if value and not value.get("end") else None
    return value


class Importer:
    def __init__(self, api, config, manifest, journal, recover, batch):
        self.api = api
        self.targets = config["targets"]
        self.references = config.get("references", {})
        self.records = {}
        self.batch = batch
        self.journal = journal
        self.recover = recover
        self.schemas = {}
        self.cache = {}
        for record in manifest["records"]:
            key = record["id"]
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,240}", key):
                raise ImportErrorDetail(f"invalid stable ID: {key!r}")
            if key in self.records:
                raise ImportErrorDetail(f"duplicate manifest ID: {key}")
            self.records[key] = record
        for key, record in self.records.items():
            self.validate(key, record)
        if len({uuid(t["data_source_id"]) for t in self.targets.values()}) != len(self.targets):
            raise ImportErrorDetail("each logical target must use a distinct data source")
        if not recover <= set(self.records):
            raise ImportErrorDetail("recovery ID is absent from the manifest")

    def target(self, record):
        return self.targets[record["target"]]

    def source(self, target):
        return uuid(target["data_source_id"])

    def validate(self, key, record):
        allowed = {"id", "target", "title", "body", "fields", "relations", "batch"}
        if set(record) - allowed:
            raise ImportErrorDetail(f"{key}: unknown record keys")
        title = record["title"]
        if not isinstance(title, str) or not title.strip() or len(title) > 900:
            raise ImportErrorDetail(f"{key}: title must contain 1–900 characters")
        if not isinstance(record["body"], str):
            raise ImportErrorDetail(f"{key}: body must be a string")
        target = self.target(record)
        checksum = target.get("checksum")
        if target.get("batch") and (not isinstance(record.get("batch"), str)
                                    or not 1 <= len(record["batch"]) <= 900):
            raise ImportErrorDetail(f"{key}: batch must contain 1–900 characters")
        mapping = [target["title"], target["stable_id"]]
        if checksum:
            mapping.append(checksum)
        if target.get("batch"):
            mapping.append(target["batch"])
        mapping += [item["property"] for item in target.get("fields", {}).values()]
        mapping += [item["property"] for item in target.get("relations", {}).values()]
        if len(mapping) != len(set(mapping)):
            raise ImportErrorDetail(f"{key}: target maps multiple fields to one property")
        for field, value in record.get("fields", {}).items():
            kind = target["fields"][field]["type"]
            if kind not in SUPPORTED:
                raise ImportErrorDetail(f"{key}: unsupported field type {kind!r}")
            property_payload(kind, value)
        for field, ids in record.get("relations", {}).items():
            related_target = target["relations"][field]["target"]
            if (not isinstance(ids, list) or len(ids) > 100
                    or any(not isinstance(value, str) for value in ids)
                    or len(ids) != len(set(ids))):
                raise ImportErrorDetail(f"{key}: relation must have up to 100 unique IDs")
            for related_id in ids:
                if related_id in self.records and self.records[related_id]["target"] != related_target:
                    raise ImportErrorDetail(f"{key}: relation {field} points to the wrong target")

    def verify_schema(self):
        for name, target in self.targets.items():
            source = self.source(target)
            schema = self.api.request("GET", f"/data_sources/{source}")["properties"]
            self.schemas[name] = schema
            expected = {target["title"]: "title", target["stable_id"]: "rich_text"}
            if target.get("checksum"):
                expected[target["checksum"]] = "rich_text"
            if target.get("batch"):
                expected[target["batch"]] = "rich_text"
            expected.update({item["property"]: item["type"]
                             for item in target.get("fields", {}).values()})
            expected.update({item["property"]: "relation"
                             for item in target.get("relations", {}).values()})
            for prop, kind in expected.items():
                if schema.get(prop, {}).get("type") != kind:
                    raise ImportErrorDetail(f"{name}: expected property {prop!r} of type {kind!r}")
            for item in target.get("relations", {}).values():
                related = schema[item["property"]]["relation"].get("data_source_id")
                reference = self.targets.get(item["target"]) or self.references[item["target"]]
                if related is None or uuid(related) != self.source(reference):
                    raise ImportErrorDetail(f"{name}: incorrect relation target for {item['property']!r}")
        for record in self.records.values():
            target = self.target(record)
            schema = self.schemas[record["target"]]
            for field, value in record.get("fields", {}).items():
                item = target["fields"][field]
                kind = item["type"]
                if kind in {"select", "multi_select"}:
                    available = {x["name"] for x in schema[item["property"]][kind]["options"]}
                    requested = {value} if kind == "select" else set(value)
                    if not requested <= available:
                        raise ImportErrorDetail(f"{record['id']}: undefined options {requested - available}")

    def lookup(self, target, key):
        source = self.source(target)
        matching = list(pages(self.api, f"/data_sources/{source}/query", "POST", {
            "filter": {"property": target["stable_id"], "rich_text": {"equals": key}}
        }))
        if len(matching) > 1:
            raise ImportErrorDetail(f"duplicate stable IDs in Notion: {key}")
        return matching[0] if matching else None

    def check_title(self, target, title):
        source = self.source(target)
        matches = pages(self.api, f"/data_sources/{source}/query", "POST", {
            "filter": {"property": target["title"], "title": {"equals": title}}
        })
        if any(matches):
            raise ImportErrorDetail("an existing page has the same title and a different stable ID")

    def previous(self, target, key):
        row = self.journal.execute(
            "SELECT page_id FROM verified WHERE source=? AND stable_id=?", (self.source(target), key)
        ).fetchone()
        return row[0] if row else None

    def relation_ids(self, page, name):
        prop = page["properties"][name]
        direct = prop["relation"]
        if prop.get("has_more"):
            direct = self.property_items(page, prop, "relation")
        return sorted(uuid(value["id"]) for value in direct)

    def property_items(self, page, prop, kind):
        path = f"/pages/{page['id']}/properties/{quote(prop['id'], safe='%')}"
        return [item[kind] for item in pages(self.api, path)]

    def desired_relations(self, record):
        target = self.target(record)
        expected = {}
        for field, ids in record.get("relations", {}).items():
            mapping = target["relations"][field]
            target_name = mapping["target"]
            resolved = []
            for stable_id in ids:
                cache_key = (target_name, stable_id)
                if cache_key not in self.cache:
                    match = self.related_page(target_name, stable_id)
                    if not match:
                        raise ImportErrorDetail(f"relation target unavailable: {stable_id}")
                    self.cache[cache_key] = match["id"]
                resolved.append(uuid(self.cache[cache_key]))
            expected[mapping["property"]] = sorted(resolved)
        return expected

    def preflight_relations(self, record, selected):
        for field, ids in record.get("relations", {}).items():
            target_name = self.target(record)["relations"][field]["target"]
            for stable_id in ids:
                cache_key = (target_name, stable_id)
                if stable_id in selected or cache_key in self.cache:
                    continue
                match = self.related_page(target_name, stable_id)
                if not match:
                    raise ImportErrorDetail(f"relation target unavailable: {stable_id}")
                self.cache[cache_key] = match["id"]

    def related_page(self, target_name, stable_id):
        if target_name in self.targets:
            return self.lookup(self.targets[target_name], stable_id)
        reference = self.references[target_name]
        target = reference["pages"].get(stable_id)
        if target is None:
            return None
        page = self.api.request("GET", f"/pages/{uuid(target['page_id'])}")
        parent = page.get("parent", {}).get("data_source_id")
        if (page.get("archived") or page.get("in_trash") or not parent
                or uuid(parent) != self.source(reference)):
            raise ImportErrorDetail(f"pinned relation target moved or archived: {stable_id}")
        identity = target.get("identity")
        if identity and property_value(page["properties"][identity["property"]],
                                       identity["type"]) != identity["equals"]:
            raise ImportErrorDetail(f"pinned relation target identity changed: {stable_id}")
        return page

    def properties(self, key, record):
        target = self.target(record)
        payload = {
            target["title"]: {"title": rich(record["title"])},
            target["stable_id"]: {"rich_text": rich(key)},
        }
        if target.get("checksum"):
            payload[target["checksum"]] = {"rich_text": rich(digest(record))}
        if target.get("batch"):
            payload[target["batch"]] = {"rich_text": rich(record["batch"])}
        for name, value in record.get("fields", {}).items():
            mapping = target["fields"][name]
            payload[mapping["property"]] = property_payload(mapping["type"], value)
        return payload

    def verify_properties(self, key, record, page):
        target = self.target(record)
        if page.get("archived") or page.get("in_trash"):
            raise ImportErrorDetail("page is archived")
        parent = page.get("parent", {}).get("data_source_id")
        if not parent or uuid(parent) != self.source(target):
            raise ImportErrorDetail("page parent differs from the expected data source")
        actual = page["properties"]
        expected = self.properties(key, record)
        for name, field in expected.items():
            kind = next(iter(field))
            normalized = property_value({"type": kind, **field}, kind)
            remote = actual[name]
            if (kind in {"title", "rich_text"} and remote["type"] == kind
                    and (len(field[kind]) >= 25 or len(remote[kind]) >= 25)):
                remote = {**remote, kind: self.property_items(page, remote, kind)}
            if property_value(remote, kind) != normalized:
                raise ImportErrorDetail(f"conflict in {name!r}; existing page was preserved")

    def claim(self, key, record):
        target = self.target(record)
        source = self.source(target)
        existing = self.lookup(target, key)
        previous = self.previous(target, key)
        if existing:
            if previous and uuid(previous) != uuid(existing["id"]):
                raise ImportErrorDetail("stable ID now points to a different page")
            self.verify_properties(key, record, existing)
            self.journal.execute("DELETE FROM pending WHERE source=? AND stable_id=?", (source, key))
            self.journal.commit()
            return existing["id"]
        if previous:
            raise ImportErrorDetail("previously verified page is missing or its stable ID changed")
        self.check_title(target, record["title"])
        pending = self.journal.execute(
            "SELECT checksum FROM pending WHERE source=? AND stable_id=?", (source, key)
        ).fetchone()
        if pending and (key not in self.recover or pending[0] != digest(record)):
            raise ImportErrorDetail("previous create outcome unresolved; do not retry without verifying absence")
        self.journal.execute("INSERT OR REPLACE INTO pending VALUES (?, ?, ?)",
                             (source, key, digest(record)))
        self.journal.commit()
        try:
            created = self.api.request("POST", "/pages", {
                "parent": {"type": "data_source_id", "data_source_id": source},
                "properties": self.properties(key, record),
            }, mutation=True)
        except UncertainWrite:
            raise
        except ImportErrorDetail:
            self.journal.execute("DELETE FROM pending WHERE source=? AND stable_id=?", (source, key))
            self.journal.commit()
            raise
        verified = self.lookup(target, key)
        if not verified or uuid(created["id"]) != uuid(verified["id"]):
            raise UncertainWrite("created page not yet visible by stable ID")
        self.verify_properties(key, record, verified)
        self.journal.execute("DELETE FROM pending WHERE source=? AND stable_id=?", (source, key))
        self.journal.commit()
        return verified["id"]

    def check_body(self, page_id, expected):
        actual = []
        for block in pages(self.api, f"/blocks/{page_id}/children"):
            if (block["type"] != "paragraph" or block.get("has_children")
                    or block["paragraph"].get("color", "default") != "default"):
                raise ImportErrorDetail("body differs; existing blocks were preserved")
            actual.append(plain(block["paragraph"]["rich_text"], allow_auto_links=True))
        if len(actual) > len(expected) or actual != expected[:len(actual)]:
            raise ImportErrorDetail("body differs; existing blocks were preserved")
        return len(actual)

    def complete(self, key, record, page_id, mode):
        page = self.api.request("GET", f"/pages/{page_id}")
        self.verify_properties(key, record, page)
        expected_body = body_chunks(record["body"])
        expected_relations = self.desired_relations(record)
        start = self.check_body(page_id, expected_body)
        checkpoint = self.journal.execute(
            "SELECT block_count, checksum FROM append_pending WHERE page_id=?", (page_id,)
        ).fetchone()
        if checkpoint and (checkpoint[1] != digest(record) or start < checkpoint[0]):
            if (mode != "apply" or key not in self.recover or checkpoint[1] != digest(record)):
                raise ImportErrorDetail("previous body append unresolved; verify visible blocks before retry")
        missing = {}
        for name, desired in expected_relations.items():
            actual = self.relation_ids(page, name)
            if actual == desired:
                continue
            if actual:
                raise ImportErrorDetail(f"relation conflict in {name!r}; existing relation was preserved")
            missing[name] = {"relation": [{"id": item} for item in desired]}
        if mode == "plan":
            if start == len(expected_body) and not missing:
                return "verified"
        if self.previous(self.target(record), key) and (start < len(expected_body) or missing):
            raise ImportErrorDetail("content removed from a previously verified page")
        if mode == "plan":
            return "would-repair"
        if mode == "apply":
            if missing:
                self.api.request("PATCH", f"/pages/{page_id}", {"properties": missing}, mutation=True)
            for index in range(start, len(expected_body), 75):
                self.append(page_id, expected_body, index, digest(record))
        page = self.api.request("GET", f"/pages/{page_id}")
        self.verify_properties(key, record, page)
        if self.check_body(page_id, expected_body) != len(expected_body):
            raise ImportErrorDetail("body incomplete")
        for name, desired in expected_relations.items():
            if self.relation_ids(page, name) != desired:
                raise ImportErrorDetail(f"relation {name!r} differs")
        if mode in {"apply", "verify"}:
            self.journal.execute("DELETE FROM append_pending WHERE page_id=?", (page_id,))
            self.journal.execute("INSERT OR REPLACE INTO verified VALUES (?, ?, ?)",
                                 (self.source(self.target(record)), key, page_id))
            self.journal.commit()
        return "verified"

    def append(self, page_id, expected_body, index, checksum):
        path = f"/blocks/{page_id}/children"
        children = [paragraph(chunk) for chunk in expected_body[index:index + 75]]
        expected_count = index + len(children)
        self.journal.execute("INSERT OR REPLACE INTO append_pending VALUES (?, ?, ?)",
                             (page_id, expected_count, checksum))
        self.journal.commit()
        try:
            self.api.request("PATCH", path, {"children": children}, mutation=True)
        except UncertainWrite:
            raise
        except ImportErrorDetail:
            self.journal.execute("DELETE FROM append_pending WHERE page_id=?", (page_id,))
            self.journal.commit()
            raise
        if self.check_body(page_id, expected_body) != expected_count:
            raise UncertainWrite("body write is not yet visible as the expected prefix")

    def run(self, mode):
        self.verify_schema()
        selected = {key: record for key, record in self.records.items()
                    if self.batch is None or record.get("batch") == self.batch}
        if not selected:
            raise ImportErrorDetail("no manifest records match this batch")
        statuses = {}
        for key, record in selected.items():
            try:
                self.preflight_relations(record, selected)
                if mode == "apply":
                    page_id = self.claim(key, record)
                else:
                    page = self.lookup(self.target(record), key)
                    previous = self.previous(self.target(record), key)
                    if previous and (not page or uuid(previous) != uuid(page["id"])):
                        raise ImportErrorDetail("previously verified page missing or stable ID changed")
                    if not page:
                        if mode == "verify":
                            raise ImportErrorDetail("page missing")
                        source = self.source(self.target(record))
                        unresolved = self.journal.execute(
                            "SELECT 1 FROM pending WHERE source=? AND stable_id=?", (source, key)
                        ).fetchone()
                        if unresolved:
                            raise ImportErrorDetail("previous create outcome unresolved")
                        self.check_title(self.target(record), record["title"])
                        statuses[key] = {"status": "would-create"}
                        continue
                    page_id = page["id"]
                self.cache[(record["target"], key)] = page_id
                statuses[key] = {"status": "pending", "page_id": page_id}
            except ImportErrorDetail as error:
                statuses[key] = {"status": "error", "message": str(error)}
        for key, record in selected.items():
            result = statuses[key]
            if result["status"] != "pending":
                continue
            try:
                result["status"] = self.complete(key, record, result["page_id"], mode)
            except ImportErrorDetail as error:
                result.update(status="error", message=str(error))
        return statuses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "apply", "verify"])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--batch")
    parser.add_argument("--adapter", metavar="MODULE:FACTORY")
    parser.add_argument("--retry-confirmed-absent", action="append", default=[], metavar="ID",
                        help="retry a write after confirming the page or expected body suffix is absent")
    args = parser.parse_args()
    if args.retry_confirmed_absent and args.mode != "apply":
        parser.error("--retry-confirmed-absent requires apply")
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
        if args.adapter:
            module, function = args.adapter.split(":", 1)
            api = getattr(importlib.import_module(module), function)(config)
        else:
            token = os.getenv("NOTION_TOKEN")
            if not token:
                raise ImportErrorDetail("set NOTION_TOKEN or provide --adapter")
            api = Notion(token)
        with closing(sqlite3.connect(str(args.journal) + ".lock", timeout=0)) as lock, \
                closing(sqlite3.connect(args.journal)) as journal:
            lock.execute("BEGIN EXCLUSIVE")
            journal.execute("CREATE TABLE IF NOT EXISTS pending ("
                            "source TEXT, stable_id TEXT, checksum TEXT, PRIMARY KEY(source, stable_id))")
            journal.execute("CREATE TABLE IF NOT EXISTS verified ("
                            "source TEXT, stable_id TEXT, page_id TEXT, PRIMARY KEY(source, stable_id))")
            journal.execute("CREATE TABLE IF NOT EXISTS append_pending ("
                            "page_id TEXT PRIMARY KEY, block_count INTEGER, checksum TEXT)")
            journal.commit()
            importer = Importer(api, config, manifest, journal, set(args.retry_confirmed_absent), args.batch)
            result = importer.run(args.mode)
        print(canonical({"mode": args.mode, "records": result}))
        return int(any(item["status"] == "error" for item in result.values()))
    except (ImportErrorDetail, OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, ImportError) as error:
        print(canonical({"mode": args.mode, "error": str(error)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.modules.setdefault("notion_import", sys.modules[__name__])
    sys.exit(main())
