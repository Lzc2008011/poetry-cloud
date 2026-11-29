"""Prepare pinned verse corpora for Notion without making network requests."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from build_volumes import BOOKS, ROOT, digest


DEFAULT_INPUTS = [ROOT / name / "records.jsonl" for name in ("ci-studies", "other-periods")]
DEFAULT_OUTPUT = ROOT.parent / "work" / "expanded"


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{path}:{number}: expected a JSON object")
                yield row


def write_atomic(path, text):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    temporary.replace(path)


def width(text):
    return len(text.encode("utf-16-le")) // 2


def canonical_index(existing_paths):
    fingerprints = read_json(ROOT / "inheritance" / "verse-fingerprints.json")
    known = {}
    for entry in fingerprints:
        known.setdefault(entry["digest"], {
            "id": entry["source"], "kind": "inherited", "url": entry["source"].split(" #")[0],
        })

    receipts = read_json(ROOT / "manifests" / "notion-receipts.json")
    receipts = {row["id"]: row["url"] for row in receipts["units"] if row.get("verified")}
    for book, (_, _, blob) in BOOKS.items():
        raw = (ROOT / "research" / f"{book}_sample.json").read_bytes()
        if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != blob:
            raise ValueError(f"{book}: selected edition does not match pinned blob")
        for number, record in enumerate(json.loads(raw), 1):
            volume_id = f"WX-{book}-v{(number - 1) // 12 + 1:02}"
            if volume_id in receipts:
                signature = digest("".join(record["paragraphs"]))
                known.setdefault(signature, {
                    "id": f"WX-{book}-{number:03}", "kind": "anthology",
                    "unit_id": volume_id, "url": receipts[volume_id],
                })

    for path in existing_paths:
        for unit in read_jsonl(path):
            for record in unit["records"]:
                if record["mode"] == "full":
                    reference = {
                        "id": record["id"], "kind": "existing",
                        "unit_id": unit["id"], "source": record["source"],
                    }
                    if unit.get("url"):
                        reference["url"] = unit["url"]
                    known.setdefault(record["fingerprint"], reference)
    return known


def normalize(row, dataset):
    result = dict(row)
    result["source"] = row.get("source") or row.get("source_url") or row.get("url")
    result["source_path"] = row.get("source_path") or row.get("path")
    result["source_index"] = row.get("source_index", row.get("index"))
    result["source_commit"] = row.get("source_commit") or row.get("commit")
    result["source_blob"] = row.get("source_blob") or row.get("blob")
    result["collection"] = row.get("collection") or row.get("book") or row.get("corpus")
    if dataset == "ci-studies":
        result["collection"] = result["collection"] or "全宋词·七词人"
    result["author"] = row.get("author") or "佚名"
    for field in ("id", "author", "title", "collection", "source", "source_path", "source_commit", "source_blob"):
        if not isinstance(result.get(field), str) or not result[field].strip():
            raise ValueError(f"{row.get('id', '<missing id>')}: expected nonempty {field}")
    index = result["source_index"]
    if type(index) is not int or index < 0:
        raise ValueError(f"{row['id']}: expected nonnegative integer source_index")
    paragraphs = result.get("paragraphs")
    if not isinstance(paragraphs, list) or not all(isinstance(p, str) for p in paragraphs):
        raise ValueError(f"{row['id']}: expected paragraphs as a list of strings")
    if not "".join(paragraphs).strip():
        raise ValueError(f"{row['id']}: empty text")
    return result


def split_piece(header, body, limit):
    block = f"{header}\n{body}"
    if width(block) <= limit:
        return [block]

    content_limit = limit - width(f"{header}\n正文续页 000000/000000\n")
    if content_limit < 1:
        raise ValueError("record heading exceeds page limit")
    result = []
    rest = body
    while rest:
        end = min(len(rest), content_limit)
        while width(rest[:end]) > content_limit:
            end -= 1
        if end == 0:
            raise ValueError("record heading leaves no room for the next character")
        if end < len(rest):
            boundary = rest.rfind("\n", 0, end)
            if boundary >= end // 2:
                end = boundary + 1
        result.append(rest[:end])
        rest = rest[end:]
    return [
        f"{header}\n正文续页 {number:06}/{len(result):06}\n{part}"
        for number, part in enumerate(result, 1)
    ]


def register_record(record, source, known, limit):
    origin = {key: record[key] for key in (
        "id", "title", "author", "source", "source_path", "source_index", "source_commit", "source_blob",
    )}
    signature = digest("".join(record["paragraphs"]))
    header = (
        f"### {record['id']}　{record['author']}《{record['title']}》\n"
        f"原处：{record['source_path']} [{record['source_index']}]（0 基）"
    )
    prior = known.get(signature)
    origin["fingerprint"] = signature
    if prior:
        origin.update(mode="index", canonical=prior)
        label = prior["id"]
        if prior.get("url"):
            label = f"[{label}]({prior['url']})"
        body = f"同正文见 {label}。起句：{record['paragraphs'][0]}"
        # A source-specific title and preface remain locatable even when the verse is shared.
    else:
        origin["mode"] = "full"
        body = "\n".join("> " + paragraph for paragraph in record["paragraphs"])
    preface = record.get("prologue")
    if preface:
        body = f"题序：{preface}\n{body}"
    source["mode_counts"][origin["mode"]] += 1
    return origin, split_piece(header, body, limit)


def build_units(paths, existing_paths, count_limit, char_limit, caps):
    known = canonical_index(existing_paths)
    groups = defaultdict(list)
    sources = {}
    seen = {}
    present_caps = set()
    for path in paths:
        for raw in read_jsonl(path):
            record = normalize(raw, path.parent.name)
            record_id = record["id"]
            if record_id in seen:
                if seen[record_id] != record:
                    raise ValueError(f"conflicting rows share id {record_id}")
                continue
            seen[record_id] = record
            key = (record["collection"], record["source_commit"])
            source_id = "WX-SRC-" + sha(json_text(key))[:16]
            source = sources.setdefault(key, {
                "id": source_id, "title": record["collection"],
                "commit": record["source_commit"], "files": {}, "input_count": 0,
                "mode_counts": Counter(), "omitted_count": 0, "unit_ids": [],
            })
            origin = {field: record[field] for field in ("source", "source_path", "source_blob")}
            old_origin = source["files"].setdefault(record["source_path"], origin)
            if old_origin != origin:
                raise ValueError(f"conflicting pins: {record['collection']} / {record['source_path']}")
            source["input_count"] += 1
            groups[key, record["author"]].append(record)
            if record["collection"] in caps:
                present_caps.add(record["collection"])
    if missing := set(caps) - present_caps:
        raise ValueError(f"unknown capped collections: {sorted(missing)}")
    if not seen:
        raise ValueError("no source records")

    units = []
    for (key, author), records in sorted(groups.items()):
        source = sources[key]
        records.sort(key=lambda row: (row["source_path"], row["source_index"], row["id"]))
        if cap := caps.get(key[0]):
            source["omitted_count"] += max(0, len(records) - cap)
            records = records[:cap]
        group_id = sha(json_text((source["id"], author)))[:16]
        pending = []
        pending_width = 0
        volume = 0

        def flush():
            nonlocal pending_width, volume
            if not pending:
                return
            volume += 1
            unit_id = f"WX-X-{group_id}-{volume:04}"
            content = "\n\n".join(part for _, part in pending)
            units.append({
                "id": unit_id, "source_id": source["id"], "collection": key[0], "author": author,
                "title": f"{key[0]}｜{author}｜{volume:04}", "volume": volume,
                "count": len(pending), "hash": sha(content), "content": content,
                "chars_utf16": width(content), "records": [meta for meta, _ in pending],
            })
            source["unit_ids"].append(unit_id)
            for meta, _ in pending:
                if meta["mode"] == "full":
                    known.setdefault(meta["fingerprint"], {
                        "id": meta["id"], "kind": "batch", "unit_id": unit_id, "source": meta["source"],
                    })
            pending.clear()
            pending_width = 0

        for record in records:
            # Make earlier copies in a pending volume visible before constructing their cross-reference.
            signature = digest("".join(record["paragraphs"]))
            if signature not in known and any(meta["fingerprint"] == signature for meta, _ in pending):
                flush()
            meta, pieces = register_record(record, source, known, char_limit)
            if len(pieces) > 1:
                flush()
            for number, piece in enumerate(pieces, 1):
                piece_width = width(piece)
                if pending and (len(pending) >= count_limit or pending_width + 2 + piece_width > char_limit):
                    flush()
                piece_meta = meta
                if len(pieces) > 1:
                    piece_meta = {**meta, "part": number, "parts": len(pieces)}
                pending_width += piece_width + (2 if pending else 0)
                pending.append((piece_meta, piece))
                if len(pieces) > 1:
                    flush()
        flush()

    registry = list(sources.values())
    for source in registry:
        source["files"] = sorted(source["files"].values(), key=lambda row: row["source_path"])
        source["summary"] = f"{source['input_count']} 条原始记录，{len(source['unit_ids'])} 卷"
    registry.sort(key=lambda source: source["id"])
    summary = {
        "input_records": len(seen), "full_records": sum(s["mode_counts"]["full"] for s in registry),
        "index_records": sum(s["mode_counts"]["index"] for s in registry),
        "omitted_records": sum(s["omitted_count"] for s in registry),
        "sources": len(registry), "units": len(units),
    }
    rules = {
        "volume_max_records": count_limit, "volume_max_utf16": char_limit,
        "author_caps": caps, "cap_order": "source_path (lexical), source_index (ascending), id (lexical)",
        "dedup": "inheritance-compatible SHA-256 of letter characters in order; no script conversion",
    }
    identity = sha(json_text({"units": [(u["id"], u["hash"], u["records"]) for u in units],
                              "sources": registry, "rules": rules}))
    return units, {"batch_id": f"WX-XB-{identity[:16]}", "hash": identity,
                   "batch_hash": identity, "summary": summary, "sources": registry, "rules": rules}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, action="append", help="Repeat for each records.jsonl; defaults to both corpora.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--existing-units", type=Path, action="append", default=[],
                        help="Published or otherwise retained expanded units used as duplicate targets.")
    parser.add_argument("--size", type=int, default=25)
    parser.add_argument("--chars", type=int, default=9000)
    parser.add_argument("--author-cap", action="append", default=[], metavar="COLLECTION=COUNT")
    args = parser.parse_args()
    try:
        caps = {}
        for spec in args.author_cap:
            collection, cap = spec.rsplit("=", 1)
            if not collection.strip() or int(cap) <= 0 or collection in caps:
                raise ValueError(f"invalid or repeated --author-cap: {spec}")
            caps[collection] = int(cap)
        if args.size < 1 or args.chars < 1024:
            raise ValueError("--size must be positive and --chars must be at least 1024")
        units, registry = build_units(args.input or DEFAULT_INPUTS, args.existing_units, args.size, args.chars, caps)
        args.output.mkdir(parents=True, exist_ok=True)
        write_atomic(args.output / "units.jsonl", "".join(json_text(unit) + "\n" for unit in units))
        write_atomic(args.output / "sources.json", json.dumps(registry, ensure_ascii=False, indent=2) + "\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(registry["batch_id"], json_text(registry["summary"]))


if __name__ == "__main__":
    main()
