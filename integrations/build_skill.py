"""Refresh the project skill's self-contained public reference bundle."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents" / "skills" / "compose-wenxin"
FILES = {
    "poetics/route-index.jsonl": "route-index.jsonl",
    "poetics/pair-originals.jsonl": "pair-originals.jsonl",
    "poetics/close-pairs.jsonl": "close-pairs.jsonl",
    "poetics/route_gate.py": "route_gate.py",
    "round4/studies/route-index-r4.jsonl": "route-index-r4.jsonl",
    "round4/studies/close-pairs-r4.jsonl": "close-pairs-r4.jsonl",

    "research/anthologies.sqlite3": "anthologies.sqlite3",
    "research/README.md": "research.md",
    "research/results/manifest.json": "research-manifest.json",
    "research/results/query_comparison.json": "questions.json",
    "research/results/characters.tsv": "characters.tsv",
    "research/results/dictionary_frequency.tsv": "dictionary-frequency.tsv",
    "research/results/cooccurrence.tsv": "cooccurrence.tsv",
    "research/results/positions.tsv": "positions.tsv",
    "research/results/denominators.tsv": "denominators.tsv",
    "poetics/classics.jsonl": "selected-texts.jsonl",
    "poetics/technique-cards.jsonl": "technique-cards.jsonl",
    "poetics/six-books.jsonl": "six-books.jsonl",
    "poetics/topics.md": "topics.md",
    "poetics/comparative.md": "comparative.md",
    "poetics/comparative.jsonl": "comparative.jsonl",
    "poetics/theory.jsonl": "theory.jsonl",
    "form/check.py": "form/check.py",
    "form/lint.py": "form/lint.py",
    "form/patterns.json": "form/patterns.json",
    "form/rhyme.tsv": "form/rhyme.tsv",
    "form/README.md": "form-guide.md",
    "form/UPSTREAM-MIT.txt": "form/UPSTREAM-MIT.txt",
}


READINGS_SOURCE = "ci-studies/readings-verified.json"
CI_SOURCE = "ci-studies/records.jsonl"
READINGS_TARGET = "ci-readings.jsonl"


def ci_readings():
    readings = json.loads((ROOT / READINGS_SOURCE).read_text(encoding="utf-8-sig"))
    identifiers = {reading["id"] for reading in readings}
    if len(readings) != 28 or len(identifiers) != len(readings):
        raise ValueError("Expected 28 distinct verified Song ci readings")
    records = {}
    with (ROOT / CI_SOURCE).open(encoding="utf-8-sig") as source:
        for line in source:
            record = json.loads(line)
            if record["id"] in identifiers:
                if record["id"] in records:
                    raise ValueError(f"Duplicate ci record: {record['id']}")
                records[record["id"]] = record
    output = []
    for reading in readings:
        identifier = reading["id"]
        record = records.get(identifier)
        fields = ("author", "rhythmic", "source")
        if (record is None or any(record[key] != reading[key] for key in fields)
                or not record["incipit"].startswith(reading["incipit"])
                or len(record["paragraphs"]) != reading["paragraphs_in_source"]):
            raise ValueError(f"Ci reading does not match source: {identifier}")
        output.append(json.dumps(
            {**reading, **record, "reading_incipit": reading["incipit"]}, ensure_ascii=False
        ))
    return ("\n".join(output) + "\n").encode("utf-8")


def fingerprint(path):
    raw = path.read_bytes()
    if path.suffix.lower() != ".sqlite3":
        raw = raw.replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def expected_files(readings):
    entries = [
        {"source": source, "file": target, "sha256": fingerprint(ROOT / source)}
        for source, target in sorted(FILES.items())
    ]
    entries.append({
        "source": [READINGS_SOURCE, CI_SOURCE],
        "file": READINGS_TARGET,
        "sha256": hashlib.sha256(readings).hexdigest(),
    })
    study = json.loads((ROOT / "research/results/manifest.json").read_text(encoding="utf-8-sig"))
    database = ROOT / "research/anthologies.sqlite3"
    connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT id, source_path, source_index, dynasty, genre, title, author, "
            "paragraphs_json FROM records ORDER BY id"
        )
        stream_digest = hashlib.sha256()
        count = 0
        for row in rows:
            stream_digest.update((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            count += 1
    finally:
        connection.close()
    if count != study["scanned_rows"] or stream_digest.hexdigest() != study["stream_sha256"]:
        raise ValueError("语料与研究产物不一致，请先重跑 research/run_study.py")
    return {"anthology_records": count, "files": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只检查已构建资料是否与源文件一致")
    args = parser.parse_args()
    references = SKILL / "references"
    manifest_path = references / "bundle.json"
    try:
        readings = ci_readings()
        manifest = expected_files(readings)
        if args.check:
            current = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest != current:
                raise ValueError("资料清单与源文件不一致")
            for entry in manifest["files"]:
                if fingerprint(references / entry["file"]) != entry["sha256"]:
                    raise ValueError(f"资料内容已变化：{entry['file']}")
        else:
            for entry in manifest["files"]:
                destination = references / entry["file"]
                destination.parent.mkdir(parents=True, exist_ok=True)
                if entry["file"] == READINGS_TARGET:
                    destination.write_bytes(readings)
                else:
                    shutil.copyfile(ROOT / entry["source"], destination)
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(f"{manifest['anthology_records']} 条选本记录，{len(manifest['files'])} 个资料文件")


if __name__ == "__main__":
    main()
