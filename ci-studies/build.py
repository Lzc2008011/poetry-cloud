"""Extract and validate the seven-author Song ci corpus from pinned source blobs."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import re
from statistics import median


HERE = Path(__file__).resolve().parent
AUTHORS = ("秦观", "姜夔", "晏几道", "辛弃疾", "苏轼", "李清照", "周邦彦")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U000323af]")


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def load_source(directory, source):
    path = directory / Path(source["path"]).name
    data = path.read_bytes()
    if git_blob(data) == source["blob"]:
        return json.loads(data), False
    if data.endswith(b"\n") and git_blob(data[:-1]) == source["blob"]:
        return json.loads(data[:-1]), True
    raise ValueError(f"Git blob mismatch: {path}")


def write_json(name, payload):
    (HERE / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=HERE.parents[1] / "work" / "ci-transport")
    args = parser.parse_args()
    with (HERE / "readings.tsv").open(encoding="utf-8", newline="") as handle:
        readings = list(csv.DictReader(handle, delimiter="\t"))
    sources = json.loads((HERE / "source-blobs.json").read_text(encoding="utf-8"))
    records = {}
    by_author = defaultdict(list)
    verified = []
    for source in sources:
        rows, stripped = load_source(args.sources, source)
        shard = Path(source["path"]).stem.rsplit(".", 1)[-1]
        verified.append({**source, "rows": len(rows), "transport_final_lf_removed": stripped})
        for index, row in enumerate(rows):
            if row["author"] not in AUTHORS:
                continue
            record_id = f"WX-ci-{shard}-{index}"
            if record_id in records:
                raise ValueError(f"Repeated row ID: {record_id}")
            record = {
                "id": record_id, **row,
                "incipit": re.split(r"[，。？！、；：]", row["paragraphs"][0], maxsplit=1)[0],
                "source": {**source, "index": index},
            }
            records[record_id] = record
            by_author[row["author"]].append(record)

    checked_readings = []
    ids = set()
    for reading in readings:
        key = reading["id"]
        record = records[key]
        if key in ids or record["author"] != reading["author"] or record["rhythmic"] != reading["rhythmic"]:
            raise ValueError(f"Reading ID, author or tune mismatch: {key}")
        if not record["paragraphs"][0].startswith(reading["incipit"]):
            raise ValueError(f"Reading incipit mismatch: {key}")
        markers = [int(value) for value in reading["breaks"].split(",") if value.isdecimal()]
        if any(not 0 < marker < len(record["paragraphs"]) for marker in markers):
            raise ValueError(f"Reading breakpoint out of range: {key}")
        ids.add(key)
        checked_readings.append({**reading, "source": record["source"],
                                 "paragraphs_in_source": len(record["paragraphs"]),
                                 "numeric_markers_in_range": markers})

    author_stats = {}
    for author in AUTHORS:
        rows = by_author[author]
        texts = ["".join(HAN.findall("".join(row["paragraphs"]))) for row in rows]
        lengths = [len(text) for text in texts]
        tunes = Counter(row["rhythmic"] for row in rows)
        exact = {(row["rhythmic"], tuple(row["paragraphs"])) for row in rows}
        author_stats[author] = {
            "records": len(rows),
            "unique_exact_tune_and_paragraphs": len(exact),
            "unique_han_only_texts": len(set(texts)),
            "distinct_source_tune_labels": len(tunes),
            "han_characters_total": sum(lengths),
            "han_characters_per_record": {"min": min(lengths), "median": median(lengths), "max": max(lengths)},
            "top_tune_labels": tunes.most_common(10),
            "top_han_characters": Counter("".join(texts)).most_common(20),
            "readings": sum(reading["author"] == author for reading in readings),
        }

    with (HERE / "records.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for record in records.values():
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_json("stats.json", {
        "source_files_verified": len(verified), "source_rows": sum(item["rows"] for item in verified),
        "selected_rows": len(records), "readings_verified": len(checked_readings),
        "authors": author_stats, "sources": verified,
    })
    write_json("readings-verified.json", checked_readings)


if __name__ == "__main__":
    main()
