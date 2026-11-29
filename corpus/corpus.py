"""Verified, resumable import and lookup for the Wenxin public corpus."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

HERE = Path(__file__).resolve().parent
COMMIT = "b8594f81a89752241442f2ce267d6f66f96704ee"
UPSTREAM = f"https://raw.githubusercontent.com/chinese-poetry/chinese-poetry/{COMMIT}/"
TYPES = {"poet.tang": ("唐", "诗"), "poet.song": ("宋", "诗"), "ci.song": ("宋", "词")}
VARIANT = re.compile(r"一作|又作|又本|或作|别本|別本|异文|異文|异作|異作|一本(?:作|云|曰|無|无|有|同)")
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS shards (
    id INTEGER PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    git_blob_sha TEXT NOT NULL,
    byte_count INTEGER NOT NULL,
    upstream_url TEXT NOT NULL,
    dynasty TEXT NOT NULL,
    genre TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'missing',
    row_count INTEGER,
    sha256 TEXT,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS works (
    fingerprint TEXT PRIMARY KEY,
    dynasty TEXT NOT NULL,
    genre TEXT NOT NULL,
    title TEXT NOT NULL,
    author TEXT NOT NULL,
    context_json TEXT NOT NULL,
    paragraphs_json TEXT NOT NULL,
    body TEXT NOT NULL,
    variant_markers_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS works_citation ON works(dynasty, genre, author, title);
CREATE TABLE IF NOT EXISTS occurrences (
    id INTEGER PRIMARY KEY,
    shard_id INTEGER NOT NULL REFERENCES shards(id),
    source_index INTEGER NOT NULL,
    fingerprint TEXT NOT NULL REFERENCES works(fingerprint),
    extra_json TEXT NOT NULL,
    UNIQUE(shard_id, source_index)
);
CREATE INDEX IF NOT EXISTS occurrences_fingerprint ON occurrences(fingerprint, id);
CREATE VIEW IF NOT EXISTS records AS
SELECT o.id, s.path AS source_path, o.source_index, w.dynasty, w.genre,
       w.title, w.author, w.paragraphs_json, w.fingerprint, s.git_blob_sha,
       s.upstream_url, w.variant_markers_json, w.context_json
FROM works AS w
JOIN occurrences AS o ON o.id = (
    SELECT min(p.id) FROM occurrences AS p WHERE p.fingerprint = w.fingerprint
)
JOIN shards AS s ON s.id = o.shard_id;
CREATE VIEW IF NOT EXISTS variant_candidates AS
SELECT dynasty, genre, author, title, count(*) AS distinct_texts
FROM works WHERE genre = '诗' AND title <> '' AND author <> ''
GROUP BY dynasty, genre, author, title HAVING count(*) > 1;
"""


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def manifest(path):
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if len({item["path"] for item in rows}) != len(rows):
        raise ValueError("duplicate source paths in manifest")
    for index, item in enumerate(sorted(rows, key=lambda row: row["path"]), 1):
        path = item["path"]
        kind, offset, extension = path.rsplit("/", 1)[-1].rsplit(".", 2)
        if kind not in TYPES or not offset.isascii() or not offset.isdigit() or extension != "json":
            raise ValueError(f"unexpected source path: {path}")
        if not re.fullmatch(r"[0-9a-f]{40}", item["sha"]) or item["size"] < 0:
            raise ValueError(f"invalid manifest entry: {path}")
        yield (index, path, item["sha"], item["size"], UPSTREAM + quote(path), *TYPES[kind])


def verified(raw, sha, size):
    data = raw[:-1] if len(raw) == size + 1 and raw.endswith(b"\n") else raw
    if len(data) != size or hashlib.sha1(f"blob {size}\0".encode("ascii") + data).hexdigest() != sha:
        raise ValueError("Git blob SHA or byte count mismatch")
    return data


def fetch(args, rows):
    args.cache.mkdir(parents=True, exist_ok=True)

    def download(row):
        _, path, sha, size, url, *_ = row
        destination = args.cache / path.rsplit("/", 1)[-1]
        for folder in [args.cache, *args.input]:
            candidate = folder / destination.name
            if candidate.is_file():
                try:
                    verified(candidate.read_bytes(), sha, size)
                    return "cached", path, None
                except (OSError, ValueError):
                    pass
        try:
            request = Request(url, headers={"User-Agent": "wenxin-corpus/1"})
            with urlopen(request, timeout=30) as response:
                data = verified(response.read(size + 2), sha, size)
            temporary = destination.with_name(f"{destination.name}.{uuid4().hex}.tmp")
            try:
                temporary.write_bytes(data)
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
            return "fetched", path, None
        except (OSError, ValueError, URLError) as error:
            return "failed", path, str(error)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(download, rows))
    print(compact({"complete": sum(status != "failed" for status, _, _ in results),
                   "planned": len(rows),
                   "failures": [{"path": path, "error": error}
                                for status, path, error in results if status == "failed"]}))
    return int(any(status == "failed" for status, _, _ in results))


def insert_records(database, row, data, detail):
    shard_id, path, _, _, _, dynasty, genre = row
    records = json.loads(data)
    if not isinstance(records, list):
        raise ValueError("expected a source array")
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"invalid source record {index}")
        author = record.get("author")
        title_field = "rhythmic" if genre == "词" else "title"
        title = record.get(title_field)
        paragraphs = record.get("paragraphs")
        if not isinstance(author, str) or not isinstance(title, str) or not isinstance(paragraphs, list):
            raise ValueError(f"invalid core fields at source index {index}")
        if not all(isinstance(line, str) for line in paragraphs) or index >= 100_000:
            raise ValueError(f"invalid paragraphs or record index {index}")
        context = {key: record[key] for key in ("prologue", "preface") if key in record}
        fingerprint = hashlib.sha256(compact(
            [dynasty, genre, title, author, context, paragraphs]
        ).encode("utf-8")).hexdigest()
        body = "\n".join(paragraphs)
        matches = list(dict.fromkeys(VARIANT.findall("\n".join([title, body, compact(context)]))))
        database.execute("INSERT INTO works VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING", (
            fingerprint, dynasty, genre, title, author, compact(context),
            compact(paragraphs), body, compact(matches),
        ))
        extras = {key: value for key, value in record.items()
                  if key not in {"author", title_field, "paragraphs", *context}}
        database.execute("INSERT INTO occurrences VALUES (?,?,?,?,?)", (
            shard_id * 100_000 + index, shard_id, index, fingerprint, compact(extras),
        ))
    database.execute(
        "UPDATE shards SET status = 'loaded', row_count = ?, sha256 = ?, detail = ? WHERE path = ?",
        (len(records), hashlib.sha256(data).hexdigest(), detail, path),
    )


def build(args, rows):
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(args.db, timeout=60)) as database:
        database.executescript(SCHEMA)
        with database:
            database.execute("BEGIN IMMEDIATE")
            database.executemany("""INSERT INTO shards
                (id, path, git_blob_sha, byte_count, upstream_url, dynasty, genre)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(path) DO NOTHING""", rows)
            registered = database.execute("""SELECT id, path, git_blob_sha, byte_count,
                upstream_url, dynasty, genre FROM shards ORDER BY id""").fetchall()
            if registered != rows:
                raise ValueError("incompatible manifest; select a fresh database")
        for row in rows:
            shard_id, path, sha, size, *_ = row
            with database:
                database.execute("BEGIN IMMEDIATE")
                if database.execute("SELECT status FROM shards WHERE id = ?",
                                    (shard_id,)).fetchone()[0] == "loaded":
                    continue
                problems = []
                for folder in [args.cache, *args.input]:
                    candidate = folder / path.rsplit("/", 1)[-1]
                    if not candidate.is_file():
                        continue
                    try:
                        raw = candidate.read_bytes()
                        data = verified(raw, sha, size)
                    except (OSError, ValueError) as error:
                        problems.append(f"{candidate.name}: {error}")
                        continue
                    database.execute("SAVEPOINT import_shard")
                    try:
                        detail = "verified; removed one transport LF" if data != raw else "verified"
                        insert_records(database, row, data, detail)
                    except (ValueError, sqlite3.IntegrityError) as error:
                        database.execute("ROLLBACK TO import_shard")
                        problems.append(f"{candidate.name}: {error}")
                    else:
                        break
                    finally:
                        database.execute("RELEASE import_shard")
                else:
                    database.execute("UPDATE shards SET status = ?, detail = ? WHERE id = ?",
                                     ("invalid" if problems else "missing",
                                      " | ".join(problems) or "no local copy", shard_id))
    return report(args)


def report(args):
    with closing(readable(args.db)) as database:
        database.execute("BEGIN")
        stats = [dict(row) for row in database.execute("""
            WITH work_counts AS (
                SELECT dynasty, genre, count(*) AS unique_texts,
                       sum(variant_markers_json <> '[]') AS marked_texts
                FROM works GROUP BY dynasty, genre
            )
            SELECT s.dynasty, s.genre, count(*) AS planned_shards,
               sum(s.status = 'loaded') AS loaded_shards,
               sum(s.status = 'missing') AS missing_shards,
               sum(s.status = 'invalid') AS invalid_shards,
               coalesce(sum(s.row_count), 0) AS source_records,
               coalesce(w.unique_texts, 0) AS unique_texts,
               coalesce(sum(s.row_count), 0) - coalesce(w.unique_texts, 0) AS duplicate_occurrences,
               coalesce(w.marked_texts, 0) AS marked_texts
            FROM shards AS s LEFT JOIN work_counts AS w USING (dynasty, genre)
            GROUP BY s.dynasty, s.genre ORDER BY s.id
        """)]
        missing = [dict(row) for row in database.execute("""
            SELECT path, git_blob_sha, upstream_url, status, detail FROM shards
            WHERE status <> 'loaded' ORDER BY id
        """)]
        result = {"upstream_commit": COMMIT, "groups": stats, "missing_or_invalid": missing,
                  "same_title_poem_groups": database.execute(
                      "SELECT count(*) FROM variant_candidates").fetchone()[0]}
        if args.report:
            args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(compact({"upstream_commit": COMMIT, "groups": stats,
                       "missing_or_invalid": len(missing),
                       "same_title_poem_groups": result["same_title_poem_groups"]}))
    return int(args.require_complete and bool(missing))


def readable(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def query(args):
    where, values = [], []
    for column, value in (("w.author", args.author), ("w.title", args.title),
                          ("w.body", args.text), ("w.dynasty", args.dynasty), ("w.genre", args.genre)):
        if value:
            where.append(f"instr({column}, ?) > 0")
            values.append(value)
    if args.fingerprint:
        where.append("w.fingerprint = ?")
        values.append(args.fingerprint)
    if args.marked:
        where.append("w.variant_markers_json <> '[]'")
    sql = """SELECT r.* FROM records AS r JOIN works AS w USING (fingerprint)"""
    sql += " WHERE " + " AND ".join(where) if where else ""
    sql += " ORDER BY r.id LIMIT ?"
    with closing(readable(args.db)) as database:
        database.execute("BEGIN")
        for row in database.execute(sql, [*values, args.limit]):
            result = dict(row)
            for field in ("paragraphs", "variant_markers", "context"):
                result[field] = json.loads(result.pop(field + "_json"))
            result["occurrences"] = [dict(source) for source in database.execute("""
                SELECT s.path, o.source_index, s.git_blob_sha, s.upstream_url, o.extra_json
                FROM occurrences AS o JOIN shards AS s ON s.id = o.shard_id
                WHERE o.fingerprint = ? ORDER BY o.id
            """, (row["fingerprint"],))]
            for source in result["occurrences"]:
                source["extra"] = json.loads(source.pop("extra_json"))
            print(compact(result))
    return 0


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=HERE / "wenxin.sqlite3")
    parser.add_argument("--manifest", type=Path, default=HERE / "public-shards.json")
    parser.add_argument("--cache", type=Path, default=HERE / "cache")
    parser.add_argument("--input", type=Path, action="append", default=[])
    sub = parser.add_subparsers(dest="command", required=True)
    fetch_parser = sub.add_parser("fetch")
    fetch_parser.add_argument("--jobs", type=int, default=6)
    for command in ("build", "status"):
        item = sub.add_parser(command)
        item.add_argument("--report", type=Path)
        item.add_argument("--require-complete", action="store_true")
    lookup = sub.add_parser("query")
    for field in ("author", "title", "text", "dynasty", "genre"):
        lookup.add_argument("--" + field)
    lookup.add_argument("--fingerprint")
    lookup.add_argument("--marked", action="store_true")
    lookup.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    if args.command == "query":
        if args.limit < 1:
            parser.error("--limit must be positive")
        return query(args)
    if args.command == "status":
        return report(args)
    rows = list(manifest(args.manifest))
    if args.command == "fetch":
        if args.jobs < 1:
            parser.error("--jobs must be positive")
        return fetch(args, rows)
    return build(args, rows)


if __name__ == "__main__":
    raise SystemExit(main())
