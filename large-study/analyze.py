"""Count lexical cues in a stable, read-only snapshot of the Wenxin corpus."""

import argparse
import csv
import hashlib
import heapq
import itertools
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BREAK = re.compile(r"[，。！？；：、,.!?;:\s]+")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U000323af]")
SOUND_ACTION = {
    "literal": ["声", "聲", "响", "響"],
    "groups": {
        "声源": ["鐘", "钟", "鼓", "啼", "鳴", "鸣", "滴", "蟬", "蝉", "雨", "笛"],
        "变化动作": ["入", "過", "过", "落", "起", "斷", "断", "度", "驚", "惊"],
        "空间线索": ["山", "城", "江", "窗", "門", "门", "隔", "遠", "远", "外"],
    },
    "tension": [["声源", "变化动作"]],
    "discount": [],
}
ANCHORS = {
    ("王維", "鹿柴"), ("王維", "輞川集 鹿柴"),
    ("王維", "鳥鳴澗"), ("王維", "皇甫嶽雲溪雜題五首 鳥鳴澗"),
    ("崔護", "題都城南莊"),
    ("杜甫", "月夜"), ("錢起", "省試湘靈鼓瑟"),
    ("張繼", "楓橋夜泊"), ("杜甫", "春望"),
}


def snapshot_hash(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def dump_json(path, item):
    path.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def dump_tsv(path, header, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target, delimiter="\t", lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def union_pairs(labels):
    return itertools.combinations(sorted(labels), 2)


def rank_work(clauses, matches, spec):
    groups = spec["groups"]
    positions = defaultdict(list)
    terms = defaultdict(set)
    literal = 0
    discounts = set()
    literal_terms = spec["literal"]
    discount_terms = spec["discount"]
    for index, words in matches:
        literal += sum(words[word] for word in literal_terms & words.keys())
        discounts.update(discount_terms & words.keys())
        for label, cues in groups.items():
            if hits := cues & words.keys():
                positions[label].append(index)
                terms[label].update(hits)

    best_gaps = {}
    for left, right in spec["tension"]:
        if left in positions and right in positions:
            best_gaps[f"{left}/{right}"] = min(
                abs(a - b) for a in positions[left] for b in positions[right]
            )
    evidence = sum(1 + 0.35 * min(2, max(map(len, hits)) - 1) for hits in terms.values())
    proximity = sum(1.4 if gap == 0 else 0.8 if gap == 1 else 0.2
                    for gap in best_gaps.values())
    score = (evidence + proximity - 0.6 * min(2, len(discounts))) / math.sqrt(1 + 0.16 * len(clauses))
    return {
        "字面词次数": literal,
        "线索分": round(score, 6) if best_gaps else None,
        "命中线索": {label: sorted(hits) for label, hits in terms.items()},
        "线索最短句距": best_gaps,
        "降权词": sorted(discounts),
    }


def keep_top(heap, score, row_id, limit):
    entry = (score, -row_id)
    if len(heap) < limit:
        heapq.heappush(heap, entry)
    elif entry > heap[0]:
        heapq.heapreplace(heap, entry)


def source(row):
    record_id, fingerprint, dynasty, genre, author, title, path, idx, blob, url, passages = row
    return {"来源记录ID": record_id, "去重指纹": fingerprint, "时代": dynasty, "体裁": genre,
            "作者": author, "题": title, "原始分片": path, "分片内下标": idx, "Git blob": blob,
            "来源": url, "原文": json.loads(passages)}


def analyze(database, out, config_path, limit):
    out.mkdir(parents=True, exist_ok=True)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    prompts = {**config["prompts"], "声响与动作（探索）": SOUND_ACTION}
    dictionary = {term: label for label, terms in config["image_dictionary"].items() for term in terms}
    terms = set(dictionary)
    for spec in prompts.values():
        spec["literal"] = set(spec["literal"])
        spec["discount"] = set(spec["discount"])
        terms.update(spec["literal"])
        terms.update(spec["discount"])
        for label, words in spec["groups"].items():
            spec["groups"][label] = set(words)
            terms.update(words)
    # A lookahead preserves overlapping tokens of different lengths and within a length.
    patterns = []
    for length in sorted(set(map(len, terms))):
        words = sorted(word for word in terms if len(word) == length)
        patterns.append(re.compile("(?=(" + "|".join(map(re.escape, words)) + "))"))
    minimum = config["minimum_work_frequency"]
    pair_minimum = config["minimum_pair_support"]
    totals = defaultdict(Counter)
    images = defaultdict(Counter)
    pairs = defaultdict(Counter)
    ranks = defaultdict(list)
    prompt_totals = defaultdict(Counter)
    anchors = {}
    digest = hashlib.sha256()

    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        conn.execute("BEGIN")
        shards = list(conn.execute("""SELECT dynasty, genre, path, status, git_blob_sha, row_count
                                    FROM shards ORDER BY path"""))
        source_sql = """SELECT id,fingerprint,dynasty,genre,author,title,source_path,
                               source_index,git_blob_sha,upstream_url,paragraphs_json FROM records"""
        id_sql = """SELECT o.id,w.fingerprint,w.dynasty,w.genre,w.author,w.title,s.path,
                           o.source_index,s.git_blob_sha,s.upstream_url,w.paragraphs_json
                    FROM occurrences AS o JOIN works AS w ON w.fingerprint=o.fingerprint
                    JOIN shards AS s ON s.id=o.shard_id WHERE o.id=?"""
        for row in conn.execute(source_sql + " ORDER BY fingerprint"):
            record_id, fingerprint, dynasty, genre, author, title, *_, raw = row
            digest.update((fingerprint + "\n").encode("ascii"))
            clauses = [part for passage in json.loads(raw) for part in BREAK.split(passage) if HAN.search(part)]
            groups = [("全库", "", "", ""), ("时代", dynasty, "", ""), ("体裁", "", genre, ""),
                      ("时代×体裁", dynasty, genre, ""), ("作者×时代×体裁", dynasty, genre, author)]
            totals_delta = {"去重记录": 1, "有效作品": bool(clauses), "句": len(clauses)}
            if not clauses:
                for group in groups:
                    totals[group].update(totals_delta)
                continue

            work_images = Counter()
            clause_images = Counter()
            same_clause = Counter()
            matches = []
            for index, clause in enumerate(clauses):
                words = Counter(match[1] for pattern in patterns for match in pattern.finditer(clause))
                labels = Counter()
                for word, count in words.items():
                    if word in dictionary:
                        labels[dictionary[word]] += count
                work_images.update(labels)
                clause_images.update(labels.keys())
                same_clause.update(union_pairs(labels))
                if words:
                    matches.append((index, words))

            work_pairs = list(union_pairs(work_images))
            for group in groups:
                totals[group].update(totals_delta)
                for label, count in work_images.items():
                    images[group][label, "词项"] += count
                    images[group][label, "作品"] += 1
                    images[group][label, "句"] += clause_images[label]
                for a, b in work_pairs:
                    pairs[group][a, b, "篇"] += 1
                for (a, b), count in same_clause.items():
                    pairs[group][a, b, "句"] += count

            if (author, title) in ANCHORS:
                anchors[record_id] = source(row)
            for name, spec in prompts.items():
                rating = rank_work(clauses, matches, spec)
                for metric in ["字面词次数", "线索分"]:
                    score = rating[metric]
                    if score is not None and (score > 0 or metric == "线索分"):
                        prompt_totals[name][metric] += 1
                        keep_top(ranks[name, metric], score, record_id, limit)

        shortlist = {}
        for (name, metric), heap in sorted(ranks.items()):
            ranked = []
            for score, neg_id in sorted(heap, reverse=True):
                row = conn.execute(id_sql, (-neg_id,)).fetchone()
                metadata = source(row)
                clauses = [part for passage in metadata["原文"] for part in BREAK.split(passage)
                           if HAN.search(part)]
                matches = [(index, Counter(match[1] for pattern in patterns for match in pattern.finditer(clause)))
                           for index, clause in enumerate(clauses)]
                ranked.append({**metadata, **rank_work(clauses, matches, prompts[name])})
            shortlist.setdefault(name, {})[metric] = ranked

    coverage = defaultdict(Counter)
    for dynasty, genre, _, status, _, row_count in shards:
        coverage[dynasty, genre][status] += 1
        coverage[dynasty, genre]["原始条目"] += row_count or 0
    dump_json(out / "manifest.json", {
        "分析口径版本": 1,
        "配置SHA256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "分析脚本SHA256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "分片状态SHA256": snapshot_hash(shards),
        "去重指纹流SHA256": digest.hexdigest(),
        "全库分母": totals["全库", "", "", ""],
        "分片覆盖": [{"时代": era, "体裁": genre, **counts}
                   for (era, genre), counts in sorted(coverage.items())],
        "作品低频阈值": minimum,
        "窗口低支持阈值": pair_minimum,
        "各榜单列出": limit,
        "排名命中作品数": prompt_totals,
    })
    headers = ["分层", "时代", "体裁", "作者"]
    dump_tsv(out / "denominators.tsv", headers + ["去重记录", "有效作品", "句"],
             ((*group, *(counts[key] for key in ("去重记录", "有效作品", "句")))
              for group, counts in sorted(totals.items())))
    dump_tsv(out / "images.tsv", headers + ["词项", "词形命中次数", "命中作品", "命中句数", "作品占比", "低频"],
             ((*group, label, hits[label, "词项"], hits[label, "作品"], hits[label, "句"],
               round(hits[label, "作品"] / totals[group]["有效作品"], 8) if totals[group]["有效作品"] else "",
               int(hits[label, "作品"] < minimum))
              for group in sorted(totals) for hits in (images[group],)
              for label in config["image_dictionary"]))
    dump_tsv(out / "pairs.tsv", headers + ["词项甲", "词项乙", "共现篇数", "共现句数", "共现篇低支持", "共现句低支持"],
             ((*group, a, b, hits[a, b, "篇"], hits[a, b, "句"],
               int(hits[a, b, "篇"] < pair_minimum), int(hits[a, b, "句"] < pair_minimum))
              for group, hits in sorted(pairs.items())
              for a, b in union_pairs(config["image_dictionary"]) if hits[a, b, "篇"]))
    dump_json(out / "rankings.json", shortlist)
    dump_json(out / "reading-anchors.json", list(anchors.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "corpus" / "wenxin.sqlite3")
    parser.add_argument("--output", type=Path, default=ROOT / "large-study" / "results")
    parser.add_argument("--config", type=Path, default=ROOT / "research" / "study.json")
    parser.add_argument("--limit", type=int, default=15)
    options = parser.parse_args()
    if options.limit < 1:
        parser.error("--limit must be positive")
    analyze(options.database, options.output, options.config, options.limit)
