"""Build the anthology subset of the project's records schema for replication."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path


SOURCES = (
    ("tang_sample.json", "全唐诗/唐诗三百首.json", "唐", "诗",
     "c9522d59b11bf3cd600fffba694fd3d3b4714982"),
    ("song_sample.json", "宋词/宋词三百首.json", "宋", "词",
     "7f5bfd0efbb601655b3475468c01ebe91d45c344"),
)


def build(database):
    with sqlite3.connect(database) as connection:
        connection.execute("""CREATE TABLE records (
            id INTEGER PRIMARY KEY, source_path TEXT NOT NULL, source_index INTEGER NOT NULL,
            dynasty TEXT NOT NULL, genre TEXT NOT NULL, title TEXT NOT NULL, author TEXT NOT NULL,
            paragraphs_json TEXT NOT NULL, UNIQUE (source_path, source_index))""")
        for filename, source, dynasty, genre, blob_sha in SOURCES:
            raw = Path(__file__).with_name(filename).read_bytes()
            expected = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
            if expected != blob_sha:
                raise ValueError(f"Git blob checksum differs for {filename}: {expected}")
            works = json.loads(raw)
            connection.executemany(
                """INSERT INTO records (source_path, source_index, dynasty, genre, title, author,
                    paragraphs_json) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    (source, index, dynasty, genre, work.get("title") or work["rhythmic"],
                     work["author"], json.dumps(work["paragraphs"], ensure_ascii=False))
                    for index, work in enumerate(works)
                ),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    if args.database.exists():
        parser.error("choose a new database path")
    build(args.database)
