"""Search source clauses and screen whole clauses for a fixed verse slot."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unicodedata


HERE = Path(__file__).resolve().parent
CORPUS = HERE.parent / "corpus"
sys.path.insert(0, str(HERE.parent / "form"))
from check import BOOKS, alternatives, layouts, shortlist

BOUNDARY = re.compile(r"[，,。．.!！？?；;：:\r\n]+")
ANNOTATION = re.compile(r"[（(【〔\[〈《「『]")
SCHEMA = """
CREATE TABLE meta(value TEXT NOT NULL);
CREATE TABLE works (
    id INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, dynasty TEXT NOT NULL, genre TEXT NOT NULL,
    author TEXT NOT NULL, title TEXT NOT NULL, paragraphs TEXT NOT NULL, context TEXT NOT NULL,
    sources TEXT NOT NULL, marked INTEGER NOT NULL
);
CREATE TABLE lines (
    id INTEGER PRIMARY KEY, work INTEGER NOT NULL REFERENCES works(id), paragraph INTEGER NOT NULL,
    start INTEGER NOT NULL, end INTEGER NOT NULL, text TEXT NOT NULL, han_count INTEGER NOT NULL,
    eligible INTEGER NOT NULL
);
CREATE VIRTUAL TABLE line_fts USING fts5(text, content='lines', content_rowid='id',
                                        tokenize='trigram case_sensitive 1');
"""


def read_db(path):
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def coverage(db, manifest_path):
    data = manifest_path.read_bytes()
    manifest = {item["path"]: item for item in json.loads(data)}
    rows = db.execute("""
        SELECT s.path, s.git_blob_sha, s.byte_count, s.status, s.row_count, s.sha256,
               count(o.id) AS actual, max(o.source_index) AS last, min(o.source_index) AS first
        FROM shards AS s LEFT JOIN occurrences AS o ON s.id=o.shard_id
        GROUP BY s.id ORDER BY s.path
    """)
    loaded = []
    for row in rows:
        expected = manifest.get(row["path"])
        if not expected or (row["git_blob_sha"], row["byte_count"]) != (expected["sha"], expected["size"]):
            raise ValueError(f"Shard manifest mismatch: {row['path']}")
        if row["status"] == "loaded":
            if (row["actual"] != row["row_count"] or not row["sha256"] or
                    (row["actual"] and (row["first"] != 0 or row["last"] != row["actual"] - 1))):
                raise ValueError(f"Incomplete shard: {row['path']}")
            loaded.append({"path": row["path"], "blob": row["git_blob_sha"],
                           "sha256": row["sha256"], "records": row["actual"]})
        elif row["actual"]:
            raise ValueError(f"Occurrences attached to unloaded shard: {row['path']}")
    loaded_paths = {row["path"] for row in loaded}
    return {"manifest_sha256": hashlib.sha256(data).hexdigest(), "planned_shards": len(manifest),
            "loaded_shards": len(loaded), "source_records": sum(item["records"] for item in loaded),
            "missing_paths": sorted(manifest.keys() - loaded_paths), "loaded": loaded}


def han(char):
    return char == "〇" or unicodedata.name(char, "").startswith(
        ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")
    )


def clauses(paragraph):
    start = 0
    for boundary in [*BOUNDARY.finditer(paragraph), None]:
        end = boundary.start() if boundary else len(paragraph)
        original = paragraph[start:end]
        text = "".join(char for char in original if not char.isspace())
        if text:
            count = sum(map(han, text))
            if count:
                yield start, end, text, count, int(count == len(text) and "〇" not in text)
        if boundary:
            start = boundary.end()


def build(args):
    args.db.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".build-", dir=args.db.parent) as temp:
        snapshot = Path(temp) / "index.sqlite3"
        with closing(read_db(args.corpus)) as corpus, closing(sqlite3.connect(snapshot)) as index:
            corpus.execute("BEGIN")
            report = coverage(corpus, args.manifest)
            index.executescript(SCHEMA)
            raw_sources = corpus.execute("""
                SELECT o.fingerprint, s.path, s.git_blob_sha, s.upstream_url, o.source_index
                FROM occurrences AS o JOIN shards AS s ON o.shard_id=s.id
                ORDER BY o.fingerprint, s.path, o.source_index
            """)
            locations = next(raw_sources, None)
            works = corpus.execute("SELECT * FROM works ORDER BY fingerprint")
            for number, work in enumerate(works, 1):
                sources = []
                while locations and locations["fingerprint"] == work["fingerprint"]:
                    sources.append({"path": locations["path"], "blob": locations["git_blob_sha"],
                                    "url": locations["upstream_url"], "index": locations["source_index"]})
                    locations = next(raw_sources, None)
                if not sources:
                    raise ValueError(f"No source for {work['fingerprint']}")
                marked = bool(json.loads(work["variant_markers_json"]))
                index.execute("INSERT INTO works VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (number, work["fingerprint"], work["dynasty"], work["genre"],
                               work["author"], work["title"], work["paragraphs_json"], work["context_json"],
                               json.dumps(sources, ensure_ascii=False), int(marked)))
                index.executemany(
                    "INSERT INTO lines(work, paragraph, start, end, text, han_count, eligible) VALUES (?,?,?,?,?,?,?)",
                    ((number, p, start, end, text, count, int(pure and not ANNOTATION.search(value)))
                     for p, value in enumerate(json.loads(work["paragraphs_json"]))
                     for start, end, text, count, pure in clauses(value)),
                )
            if locations:
                raise ValueError("Orphan source occurrence")
            index.executescript("""
                CREATE INDEX lines_count ON lines(eligible, han_count, id);
                CREATE INDEX lines_work ON lines(work);
                CREATE INDEX works_author ON works(author, id);
                CREATE INDEX works_genre ON works(genre, id);
                CREATE INDEX works_dynasty ON works(dynasty, id);
                INSERT INTO line_fts(line_fts) VALUES('rebuild');
                INSERT INTO line_fts(line_fts, rank) VALUES('integrity-check', 1);
            """)
            report["works"] = index.execute("SELECT count(*) FROM works").fetchone()[0]
            report["lines"], report["candidate_lines"] = index.execute(
                "SELECT count(*), coalesce(sum(eligible), 0) FROM lines").fetchone()
            index.execute("INSERT INTO meta VALUES (?)", (json.dumps(report, ensure_ascii=False),))
            index.commit()
        snapshot.replace(args.db)
    return report


def found_rows(db, args, lengths=(), eligible=False):
    query = args.query
    filters = []
    values = []
    join = ""
    if query:
        if len(query) >= 3:
            join = "JOIN line_fts ON line_fts.rowid=l.id"
            filters.append("line_fts MATCH ?")
            values.append('"' + query.replace('"', '""') + '"')
        filters.append("l.text = ?" if args.exact else "instr(l.text, ?) > 0")
        values.append(query)
    for name in ("author", "genre", "dynasty"):
        value = getattr(args, name)
        if value:
            filters.append(f"w.{name} = ?")
            values.append(value)
    if lengths:
        filters.append("l.han_count IN (" + ",".join("?" for _ in lengths) + ")")
        values.extend(lengths)
    if eligible:
        filters.append("l.eligible = 1 AND w.marked = 0 AND trim(w.author) <> '' AND trim(w.title) <> ''")
    where = "WHERE " + " AND ".join(filters) if filters else ""
    return db.execute(f"""
        SELECT l.*, w.fingerprint, w.dynasty, w.genre, w.author, w.title,
               w.paragraphs, w.context, w.sources, w.marked
        FROM lines AS l JOIN works AS w ON w.id=l.work {join} {where}
        ORDER BY l.id
    """, values)


def result(row, query=None, radius=0):
    paragraphs = json.loads(row["paragraphs"])
    p = row["paragraph"]
    original = paragraphs[p][row["start"]:row["end"]]
    sources = json.loads(row["sources"])
    data = {"line": row["text"], "line_original": original, "han_count": row["han_count"],
            "author": row["author"], "title": row["title"], "genre": row["genre"],
            "dynasty": row["dynasty"], "source": sources[0]["url"], "sources": sources,
            "work_fingerprint": row["fingerprint"], "paragraph_index": p,
            "original_span": [row["start"], row["end"]], "original_paragraph": paragraphs[p],
            "context_start_index": max(0, p - radius),
            "context_paragraphs": paragraphs[max(0, p - radius):p + radius + 1],
            "source_context": json.loads(row["context"]), "source_marked": bool(row["marked"]),
            "unit": "complete_clause" if row["eligible"] else "unverified_clause"}
    if query:
        start = row["text"].index(query)
        data["match"] = {"text": query, "span_in_line": [start, start + len(query)],
                         "kind": "whole_clause" if query == row["text"] and row["eligible"] else "fragment"}
    return data


def slot(db, args):
    book, variants = layouts(args.form)
    variant = args.variant or (args.form if args.form in variants else None)
    # Validate the fixed layout before reading the index, even if it has no matching text.
    output = shortlist(args.form, variant, args.number, [], args.rhyme)
    if args.rhyme and not any(reading.group == args.rhyme for readings in BOOKS[book].values()
                              for reading in readings):
        raise ValueError(f"韵书没有此韵部：{args.rhyme}")
    lengths = sorted({len(pattern) for pattern in alternatives(variants[variant]["patterns"][args.number - 1])})
    scanned = 0
    for row in found_rows(db, args, lengths, eligible=True):
        scanned += 1
        reduced = {"line": row["text"], "author": row["author"], "title": row["title"],
                   "source": json.loads(row["sources"])[0]["url"]}
        selection = shortlist(args.form, variant, args.number, [reduced], args.rhyme)["results"]
        if selection:
            data = result(row, args.query, args.context)
            data.update(status=selection[0]["status"], review=selection[0]["review"])
            output["results"].append(data)
        if len(output["results"]) >= args.limit:
            break
    output.update(rhyme=args.rhyme, scanned=scanned, limit=args.limit)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=HERE / "concordance.sqlite3")
    parser.add_argument("--corpus", type=Path, default=CORPUS / "wenxin.sqlite3")
    parser.add_argument("--manifest", type=Path, default=CORPUS / "public-shards.json")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build")
    status = commands.add_parser("status")
    status.add_argument("--check-current", action="store_true")
    search = commands.add_parser("search")
    search.add_argument("--chars", type=int)
    selection = commands.add_parser("slot")
    selection.add_argument("form")
    selection.add_argument("number", type=int)
    selection.add_argument("--variant")
    selection.add_argument("--rhyme")
    for command in (search, selection):
        command.add_argument("--query")
        command.add_argument("--exact", action="store_true")
        command.add_argument("--author")
        command.add_argument("--genre", choices=("诗", "词"))
        command.add_argument("--dynasty")
        command.add_argument("--context", type=int, default=1)
        command.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    try:
        if args.command == "build":
            output = build(args)
        else:
            with closing(read_db(args.db)) as db:
                if args.command == "status":
                    output = json.loads(db.execute("SELECT value FROM meta").fetchone()[0])
                    if args.check_current:
                        with closing(read_db(args.corpus)) as corpus:
                            current = coverage(corpus, args.manifest)
                        output["matches_current"] = all(output[key] == value for key, value in current.items())
                else:
                    if args.query is not None and not args.query.strip():
                        raise ValueError("关键词不能为空。")
                    if args.limit < 1 or args.context < 0 or (args.exact and not args.query):
                        raise ValueError("limit 须为正数，context 须为非负数；exact 须与 query 同用。")
                    if args.command == "slot":
                        output = slot(db, args)
                    else:
                        if args.chars is not None and args.chars < 1:
                            raise ValueError("字数须为正数。")
                        from itertools import islice
                        lengths = (args.chars,) if args.chars else ()
                        rows = islice(found_rows(db, args, lengths), args.limit)
                        output = {"search_mode": ("trigram" if len(args.query) >= 3 else "short-instr")
                                  if args.query else "filters",
                                  "results": [result(row, args.query, args.context) for row in rows]}
                output["snapshot"] = {key: value for key, value in json.loads(
                    db.execute("SELECT value FROM meta").fetchone()[0]).items()
                    if key in ("manifest_sha256", "loaded_shards", "planned_shards", "source_records", "works", "lines")}
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return int(output.get("matches_current") is False)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
