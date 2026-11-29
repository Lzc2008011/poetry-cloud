"""Offline literal search over the pinned Yuanqu source records."""

import argparse
import hashlib
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("需要非负整数")
    return number


def nonempty(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("查询词不能为空")
    return value


def load_source():
    source = json.loads((ROOT / "source.json").read_text(encoding="utf-8"))
    data = (ROOT / "yuanqu.json").read_bytes()
    if len(data) != source["bytes"] or hashlib.sha256(data).hexdigest() != source["sha256"]:
        raise ValueError("yuanqu.json 与 source.json 所记载的底本版本不一致")
    return source, json.loads(data)


def query(records, args):
    hits = []
    for index, record in enumerate(records):
        if args.index is not None and index != args.index:
            continue
        if args.author is not None and args.author not in record["author"]:
            continue
        if any(value not in record["title"] for value in args.title):
            continue
        paragraphs = [
            i for i, paragraph in enumerate(record["paragraphs"])
            if args.text is not None and args.text in paragraph
        ]
        if args.text is not None and not paragraphs:
            continue
        hits.append((index, paragraphs))
    return hits


def record_at(records, index):
    return {"source_index": index, **records[index]}


def make_hit(records, index, paragraphs, context):
    return {
        "record": record_at(records, index),
        "matched_paragraph_indices": paragraphs,
        "before": [
            record_at(records, i)
            for i in range(max(0, index - context), index)
        ],
        "after": [
            record_at(records, i)
            for i in range(index + 1, min(len(records), index + context + 1))
        ],
    }


def print_record(record, role, matched=()):
    print(f'[{role} #{record["source_index"]}] {record["author"]}｜{record["title"]}')
    for i, paragraph in enumerate(record["paragraphs"]):
        marker = "*" if i in matched else " "
        print(f"  {marker} [{i}] {paragraph}")


def print_result(result):
    source = result["source"]
    print(f'底本 {source["repository"]}@{source["commit"]}｜{source["source_path"]}')
    print(f'Git blob {source["blob_sha1"]}｜SHA-256 {source["sha256"]}')
    print(f'命中 {result["total"]} 条｜显示 {len(result["hits"])} 条｜偏移 {result["offset"]}')
    for hit in result["hits"]:
        print()
        for record in hit["before"]:
            print_record(record, "源邻条")
        print_record(hit["record"], "命中", hit["matched_paragraph_indices"])
        for record in hit["after"]:
            print_record(record, "源邻条")


def main(argv=None):
    parser = argparse.ArgumentParser(description="在固定版本的元曲底本中离线查找原始记录。")
    parser.add_argument("--author", type=nonempty, help="作者源字段的字面片段")
    parser.add_argument(
        "--title", "--tune", "--play", dest="title", action="append", default=[],
        type=nonempty, help="源题名的字面片段，可重复，适用于题名、曲牌和剧名",
    )
    parser.add_argument("--text", type=nonempty, help="单个源段内的正文片段，保留字形与标点")
    parser.add_argument("--index", type=nonnegative, help="从 0 开始的原始数组下标")
    parser.add_argument("--context", type=nonnegative, default=1, help="前后各显示几条源邻条，默认 1")
    parser.add_argument("--limit", type=nonnegative, default=5, help="最多显示几条命中，0 表示仅统计")
    parser.add_argument("--offset", type=nonnegative, default=0, help="跳过前几条命中")
    parser.add_argument("--json", action="store_true", help="输出 UTF-8 JSON 文本")
    args = parser.parse_args(argv)
    if not (args.author or args.title or args.text or args.index is not None):
        parser.error("请至少提供一种检索条件")
    try:
        source, records = load_source()
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    if args.index is not None and args.index >= len(records):
        parser.error(f"源下标超出有效范围 0–{len(records) - 1}")

    matches = query(records, args)
    result = {
        "source": source,
        "total": len(matches),
        "offset": args.offset,
        "hits": [
            make_hit(records, index, paragraphs, args.context)
            for index, paragraphs in matches[args.offset:args.offset + args.limit]
        ],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_result(result)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
