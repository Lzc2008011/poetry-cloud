"""Validate comparative quotations against the pinned local source texts."""

import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
SAMPLES = {
    "tang": (366, "c9522d59b11bf3cd600fffba694fd3d3b4714982"),
    "song": (280, "7f5bfd0efbb601655b3475468c01ebe91d45c344"),
}


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def anthology():
    works = {}
    for book, (count, expected_hash) in SAMPLES.items():
        raw = (HERE.parent / "research" / f"{book}_sample.json").read_bytes()
        digest = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        require(digest == expected_hash, f"Unexpected source version: {book}")
        records = json.loads(raw)
        require(len(records) == count, f"Unexpected source count: {book}")
        for ordinal, record in enumerate(records, 1):
            works[f"WX-{book}-{ordinal:03}"] = record
    return works


def verify():
    source = anthology()
    theory = {record["id"]: record["text"] for record in rows(HERE / "theory.jsonl")}
    cards = rows(HERE / "comparative.jsonl")
    require(len(cards) == 10, "Expected ten sets")
    require(len({card["id"] for card in cards}) == 10, "Duplicate set ID")
    seen = set()
    verse_count = theory_count = 0
    for card in cards:
        for field in ("title", "question", "comparison", "counterexample", "revision", "boundary"):
            require(bool(card[field].strip()), f"Missing {field}: {card['id']}")
        require(len(card["works"]) == 3, f"Expected three works: {card['id']}")
        for work in card["works"]:
            ident = work["id"]
            require(ident not in seen, f"Repeated work: {ident}")
            seen.add(ident)
            record = source[ident]
            require(work["author"] == record["author"], f"Author mismatch: {ident}")
            require(work["title"] == (record.get("title") or record["rhythmic"]), f"Title mismatch: {ident}")
            require(bool(work["reading"].strip()), f"Missing reading: {ident}")
            require(len(work["quotes"]) >= 2, f"Expected contextual quotations: {ident}")
            for quote in work["quotes"]:
                require(quote in record["paragraphs"], f"Quotation mismatch: {ident}: {quote}")
                verse_count += 1
        if "reference" in card:
            ref = card["reference"]
            require(ref["quote"] == theory[ref["id"]], f"Theory quotation mismatch: {ref['id']}")
            theory_count += 1
        if "parallel" in card:
            quotations = {q for work in card["works"] for q in work["quotes"]}
            require(set(card["parallel"]["quotes"]) <= quotations, f"Parallel quote mismatch: {card['id']}")
    print(f"{len(cards)} sets, {len(seen)} works, {verse_count} anthology quotations, {theory_count} theory quotations verified")


if __name__ == "__main__":
    verify()
