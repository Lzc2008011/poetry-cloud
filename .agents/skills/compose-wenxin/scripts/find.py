"""Find original lines, full works and writing evidence in the offline bundle."""

import argparse
from contextlib import closing
from itertools import islice
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from retrieval import rank_routes


DATA = Path(__file__).resolve().parents[1] / "references"
CLAUSE_BREAK = re.compile(r"[。！？；，、：……,.!?;:\n]+")
ROW_FIELDS = ("id", "source_path", "source_index", "period", "genre", "title", "author", "paragraphs")
PROJECT_COMMANDS = {
    "corpus": Path("corpus/corpus.py"),
    "concordance": Path("concordance/index.py"),
}
CORPUS_SOURCES = {
    "全唐诗/唐诗三百首.json":
        "https://github.com/chinese-poetry/chinese-poetry/blob/master/%E5%85%A8%E5%94%90%E8%AF%97/%E5%94%90%E8%AF%97%E4%B8%89%E7%99%BE%E9%A6%96.json",
    "宋词/宋词三百首.json":
        "https://github.com/chinese-poetry/chinese-poetry/blob/master/%E5%AE%8B%E8%AF%8D/%E5%AE%8B%E8%AF%8D%E4%B8%89%E7%99%BE%E9%A6%96.json",
}


def read_json(filename):
    return json.loads((DATA / filename).read_text(encoding="utf-8-sig"))


def read_jsonl(filename):
    with (DATA / filename).open(encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def anthology_works():
    uri = (DATA / "anthologies.sqlite3").as_uri() + "?mode=ro"
    sql = ("SELECT id, source_path, source_index, dynasty, genre, title, author, "
           "paragraphs_json FROM records ORDER BY id")
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        for row in connection.execute(sql):
            item = dict(zip(ROW_FIELDS, row))
            item["id"] = f"anthology:{item['id']}"
            item["paragraphs"] = json.loads(item["paragraphs"])
            item["source"] = item["source_path"]
            if item["source_path"] in CORPUS_SOURCES:
                item["source_url"] = CORPUS_SOURCES[item["source_path"]]
            source = item["source_path"]
            if source == "全唐诗/唐诗三百首.json":
                item["work_id"] = f"WX-tang-{item['source_index'] + 1:03}"
            elif source == "宋词/宋词三百首.json":
                item["work_id"] = f"WX-song-{item['source_index'] + 1:03}"
            item["version"] = "chinese-poetry 选本录文"
            yield item


def selected_works():
    for item in read_jsonl("selected-texts.jsonl"):
        yield {
            "id": item["id"],
            "period": item["period"],
            "genre": item["genre"],
            "title": item["title"],
            "author": item["author"],
            "paragraphs": item["text"].splitlines(),
            "source": item["sources"][0]["url"],
            "version": item["version"],
            "scope": item["scope"],
            "variants": item["variants"],
        }


def works(args):
    collections = {
        "anthology": anthology_works,
        "selected": selected_works,
        "paired": lambda: read_jsonl("pair-originals.jsonl"),
    }
    names = collections if args.collection == "all" else (args.collection,)
    for name in names:
        for item in collections[name]():
            if not args.author or args.author in (item["author"], item.get("source_author")):
                yield item


def lines(args):
    for item in works(args):
        position = 0
        for paragraph_index, paragraph in enumerate(item["paragraphs"], 1):
            for raw in CLAUSE_BREAK.split(paragraph):
                clause = raw.strip()
                if not clause:
                    continue
                position += 1
                if args.query not in clause or (args.length is not None and len(clause) != args.length):
                    continue
                evidence = {key: value for key, value in item.items() if key != "paragraphs"}
                yield {
                    "line": clause, **evidence, "position": position,
                    "paragraph_index": paragraph_index, "context": paragraph,
                }


def matches(items, query, fields):
    for item in items:
        values = [item.get(field, "") for field in fields]
        if any(query in entry for value in values for entry in (value if isinstance(value, list) else [value])):
            yield item


def find_works(args):
    candidates = works(args)
    if re.fullmatch(r"P[0-9]{2}[ab]", args.query, re.I):
        return (item for item in candidates if item["id"].casefold() == args.query.casefold())
    if args.query.startswith(("anthology:", "wx-text-", "WX-tang-", "WX-song-")):
        return (item for item in candidates if args.query in (item["id"], item.get("work_id")))
    return (item for item in candidates
            if any(args.query in item.get(field, "") for field in ("title", "author", "source_title", "source_author"))
            or (item["paragraphs"] and item["paragraphs"][0].startswith(args.query)))


def limit_results(results, limit):
    return list(islice(results, limit))


def find_comparisons(query):
    fields = ("id", "title", "question", "comparison", "counterexample", "revision", "boundary")
    for item in read_jsonl("comparative.jsonl"):
        if (not query or any(matches((item,), query, fields))
                or any(matches(item["works"], query, ("id", "author", "title", "quotes", "reading")))):
            yield item


def run_project_command(action, arguments):
    parser = argparse.ArgumentParser(prog=f"find.py {action}", add_help=False)
    parser.add_argument("--project", type=Path)
    options, forwarded = parser.parse_known_args(arguments)
    entry = PROJECT_COMMANDS[action]
    if options.project is not None:
        script = options.project.resolve() / entry
    else:
        script = next((root / entry for root in Path(__file__).resolve().parents
                       if (root / entry).is_file()), None)
    if script is None or not script.is_file():
        parser.error(f"找不到 {entry.as_posix()}。请用 --project 指定完整文心项目的根目录。")
    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(script), *forwarded]).returncode


def main():
    if len(sys.argv) > 1 and sys.argv[1] in PROJECT_COMMANDS:
        return run_project_command(sys.argv[1], sys.argv[2:])
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="项目入口：find.py {corpus,concordance} [--project 路径] 子命令及选项",
    )
    parser.add_argument("action", choices=["line", "work", "card", "book", "problem", "comparative", "ci", "route", "study"])
    parser.add_argument("query", nargs="?", default="", help="原句片段、篇目或记录 ID、技法关键词、诗学书名或专题名称")
    parser.add_argument("--collection", choices=["all", "anthology", "selected", "paired"], default="all")
    parser.add_argument("--author", help="按录文中的作者名精确筛选")
    parser.add_argument("--length", type=int, help="按返回分句的字符数筛选")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--rank", choices=["question", "literal", "both"], default="question")
    args = parser.parse_args()
    if args.limit < 1 or (args.length is not None and args.length < 1):
        parser.error("limit 和 length 须为正整数")
    if args.action not in ("comparative", "ci", "study") and not args.query.strip():
        parser.error("请输入查询内容")
    if args.length is not None and args.action != "line":
        parser.error("length 只适用于 line")
    if args.author and args.action not in ("line", "work", "ci"):
        parser.error("author 只适用于 line、work 或 ci")
    try:
        if args.action == "line":
            result = limit_results(lines(args), args.limit)
        elif args.action == "route":
            result = rank_routes(args.query, read_jsonl("route-index.jsonl"))[:args.limit]
        elif args.action == "study":
            studies = (pair for pair in read_jsonl("close-pairs.jsonl")
                       if not args.query or pair["id"].casefold() == args.query.casefold())
            result = limit_results(studies, args.limit)
        elif args.action == "work":
            result = limit_results(find_works(args), args.limit)
        elif args.action == "card":
            fields = ("id", "title", "question", "topic", "tags", "evidence", "operations")
            result = limit_results(matches(read_jsonl("technique-cards.jsonl"), args.query, fields), args.limit)
        elif args.action == "book":
            fields = ("id", "title", "book", "author", "location", "work", "quotation", "reading")
            result = limit_results(matches(read_jsonl("six-books.jsonl"), args.query, fields), args.limit)
        elif args.action == "comparative":
            result = limit_results(find_comparisons(args.query), args.limit)
        elif args.action == "ci":
            readings = (item for item in read_jsonl("ci-readings.jsonl")
                        if not args.author or args.author == item["author"])
            fields = ("id", "author", "rhythmic", "incipit", "paragraphs", "reading")
            result = limit_results(matches(readings, args.query, fields), args.limit)
        else:
            rankings = read_json("questions.json")
            if args.query not in rankings:
                parser.error("专题可选 " + "、".join(rankings))
            ranking = rankings[args.query]
            if args.rank == "both":
                result = {method: items[:args.limit] for method, items in ranking.items()}
            else:
                result = ranking[{"question": "问题", "literal": "字面"}[args.rank]][:args.limit]
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
