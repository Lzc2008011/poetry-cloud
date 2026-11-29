"""Stream a read-only SQLite corpus into reproducible statistics and search rankings."""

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


HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U000323af]+")
BREAK = re.compile(r"[。！？；，、：？！……,.!?;:]+")


def han(text):
    return "".join(HAN.findall(text))


def write_tsv(directory, filename, header, rows):
    with (directory / filename).open("w", newline="", encoding="utf-8-sig") as target:
        writer = csv.writer(target, delimiter="\t")
        writer.writerow(header)
        writer.writerows(rows)


def split_clauses(paragraphs):
    return [clean for paragraph in paragraphs for clause in BREAK.split(paragraph)
            if (clean := han(clause))]


def add_top(heap, limit, ranking, item):
    entry = (ranking, item["来源记录ID"], item)
    if len(heap) < limit:
        heapq.heappush(heap, entry)
    elif entry[:2] > heap[0][:2]:
        heapq.heapreplace(heap, entry)


def score_prompt(clauses, spec, idf):
    matches = {
        label: {term for term in words if any(term in clause for clause in clauses)}
        for label, words in spec["groups"].items()
    }
    active = {label: terms for label, terms in matches.items() if terms}
    discounts = [word for word in spec["discount"] if any(word in clause for clause in clauses)]
    literal = sum(clause.count(word) for word in spec["literal"] for clause in clauses)
    if len(active) < 2:
        return literal, 0, active, discounts
    interaction = sum(a in active and b in active for a, b in spec["tension"])
    # Multiple synonym matches within one group do not multiply its score.
    evidence = sum(max(idf[term] for term in terms) for terms in active.values())
    relevance = (evidence + 1.4 * interaction - 1.5 * len(discounts)) / math.sqrt(
        1 + 0.15 * len(clauses)
    )
    return literal, relevance, active, discounts


def analyze(args):
    config = json.loads(args.config.read_text(encoding="utf-8"))
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    dictionary = config["image_dictionary"]
    windows = sorted(set(config["character_windows"]))
    prompts = config["prompts"]

    # Match each term independently. For example, 孤灯 can also register as 灯.
    by_initial = defaultdict(set)
    for label, variants in dictionary.items():
        for variant in variants:
            by_initial[variant[0]].add((label, variant))
    by_initial = {initial: sorted(variants) for initial, variants in by_initial.items()}

    conn = sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)
    conn.execute("BEGIN")
    sql = """SELECT id, source_path, source_index, dynasty, genre, title, author,
                    paragraphs_json FROM records ORDER BY id"""
    terms = {
        term for spec in prompts.values() for group in spec["groups"].values() for term in group
    }
    # One pass to determine corpus-specific weights for question-search cues.
    term_frequency = Counter()
    scanned = 0
    for *_, paragraphs_json in conn.execute(sql):
        content = " ".join(split_clauses(json.loads(paragraphs_json)))
        term_frequency.update(term for term in terms if term in content)
        scanned += 1
    idf = {term: math.log1p((scanned + 1) / (term_frequency[term] + 1)) for term in terms}

    totals, char_frequency, word_frequency, work_frequency = (Counter() for _ in range(4))
    pair_counts = Counter()
    examples = defaultdict(list)
    literal_ranks, question_ranks = defaultdict(list), defaultdict(list)
    query_hit_counts = defaultdict(Counter)
    digest = hashlib.sha256()
    for record in conn.execute(sql):
        record_id, source, idx, dynasty, genre, title, author, paragraphs_json = record
        paragraphs = json.loads(paragraphs_json)
        clauses = split_clauses(paragraphs)
        digest.update((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
        if not clauses:
            continue
        metadata = {
            "来源记录ID": record_id, "文件": source, "数组索引": idx,
            "时代": dynasty, "体裁": genre, "作者": author, "题": title,
            "原文": list(paragraphs),
        }
        scopes = [("语料", "全部"), ("体裁", genre), ("时代体裁", f"{dynasty}/{genre}"),
                  ("作者体裁", f"{dynasty}/{genre}/{author}")]
        joined = "".join(clauses)
        char_frequency.update(joined)
        occurrences = []
        distinct_labels = set()
        offset = 0
        for clause_index, clause in enumerate(clauses):
            for position, initial in enumerate(clause):
                for label, variant in by_initial.get(initial, ()):
                    if clause.startswith(variant, position):
                        occurrences.append((offset + position, clause_index, position, label, variant))
                        distinct_labels.add(label)
            offset += len(clause)
        n = len(clauses)
        for level, scope in scopes:
            totals[(level, scope, "作品")] += 1
            totals[(level, scope, "汉字")] += len(joined)
            for label in distinct_labels:
                work_frequency[(level, scope, label)] += 1
            for _, clause_index, position, label, variant in occurrences:
                if n == 1:
                    section = "单句"
                elif clause_index == 0:
                    section = "首句"
                elif clause_index == n - 1:
                    section = "末句"
                else:
                    section = "中间句"
                head_tail = "句首" if position == 0 else (
                    "句末" if position + len(variant) == len(clauses[clause_index]) else "句中"
                )
                word_frequency[(level, scope, label, section, head_tail)] += 1

        by_clause = defaultdict(set)
        for _, clause_index, _, label, _ in occurrences:
            by_clause[clause_index].add(label)
        observed = {(a, b, "同作品") for a, b in itertools.combinations(sorted(distinct_labels), 2)}
        for labels in by_clause.values():
            observed.update((a, b, "同分句") for a, b in itertools.combinations(sorted(labels), 2))
        for i, (position, _, _, label, _) in enumerate(occurrences):
            for j in range(i + 1, len(occurrences)):
                other_position, _, _, other_label, _ = occurrences[j]
                distance = other_position - position
                if distance > windows[-1]:
                    break
                if label == other_label:
                    continue
                a, b = sorted((label, other_label))
                observed.update((a, b, f"起点≤{window}字") for window in windows if distance <= window)
        for a, b, window in sorted(observed):
            for level, scope in scopes[:3]:
                pair_counts[(level, scope, window, a, b)] += 1
            if len(examples[(window, a, b)]) < 2:
                examples[(window, a, b)].append(metadata)

        for prompt, spec in prompts.items():
            literal, relevance, matches, discounts = score_prompt(clauses, spec, idf)
            query_hit_counts[prompt]["字面"] += bool(literal)
            query_hit_counts[prompt]["问题"] += relevance > 0
            query_hit_counts[prompt]["交集"] += bool(literal) and relevance > 0
            if literal:
                add_top(literal_ranks[prompt], args.top, (literal,), dict(metadata, 得分=literal))
            if relevance > 0:
                add_top(question_ranks[prompt], args.top, (relevance,), dict(
                    metadata, 得分=round(relevance, 6),
                    命中特征={group: sorted(words) for group, words in matches.items()},
                    扣分词=discounts,
                ))
    conn.close()

    write_tsv(output, "denominators.tsv", ["分组", "组名", "计量", "数量"], (
        (*key, count) for key, count in sorted(totals.items())
    ))
    write_tsv(output, "characters.tsv", ["汉字", "次数"], char_frequency.most_common())
    flat_occurrences = Counter()
    for (level, scope, label, _, _), count in word_frequency.items():
        flat_occurrences[(level, scope, label)] += count
    write_tsv(output, "dictionary_frequency.tsv",
              ["分组", "组名", "意象词面", "出现次数", "作品数", "每万汉字次数", "作品占比"],
              ((*key, flat_occurrences[key], count,
                round(1e4 * flat_occurrences[key] / totals[(*key[:2], "汉字")], 6),
                round(count / totals[(*key[:2], "作品")], 6))
               for key, count in sorted(work_frequency.items())))
    write_tsv(output, "positions.tsv", ["分组", "组名", "意象词面", "作品内位置", "分句内位置", "次数"],
              ((*key, count) for key, count in sorted(word_frequency.items())))

    def pair_rows():
        for (level, scope, window, a, b), count in sorted(pair_counts.items()):
            n = totals[(level, scope, "作品")]
            df_a, df_b = (work_frequency[(level, scope, label)] for label in (a, b))
            eligible = (min(df_a, df_b) >= config["minimum_work_frequency"]
                        and count >= config["minimum_pair_support"])
            lift = (count * n) / (df_a * df_b)
            joint = pair_counts[(level, scope, "同作品", a, b)]
            use_association = eligible and window == "同作品"
            yield (level, scope, window, a, b, n, df_a, df_b, count,
                   round(count / joint, 6), "达标" if eligible else "低频",
                   round(lift, 6) if use_association else "",
                   round(math.log2(lift), 6) if use_association else "")

    write_tsv(output, "cooccurrence.tsv",
              ["分组", "组名", "窗口", "意象A", "意象B", "作品总数", "A作品数", "B作品数", "支持作品数",
               "相对同篇比例", "频次门槛", "同篇提升度", "同篇PMI"], pair_rows())
    for filename, result in [
        ("query_comparison.json", {
            prompt: {kind: [item for _, _, item in sorted(ranks[prompt], reverse=True)]
                     for kind, ranks in [("字面", literal_ranks), ("问题", question_ranks)]}
            for prompt in prompts
        }),
        ("cooccurrence_examples.json", {
            f"{window}/{a}/{b}": values for (window, a, b), values in sorted(examples.items())
        }),
        ("manifest.json", {
            "database": args.database.name, "table": "records", "stream_sha256": digest.hexdigest(),
            "scanned_rows": scanned, "analyzed_rows": totals[("语料", "全部", "作品")],
            "han_characters": totals[("语料", "全部", "汉字")], "results_per_query": args.top,
            "query_hit_counts": query_hit_counts,
            "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
            "configuration": config,
        }),
    ]:
        (output / filename).write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("study.json"))
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("results"))
    parser.add_argument("--top", type=int, default=10)
    arguments = parser.parse_args()
    if arguments.top < 1:
        parser.error("--top must be 1 or higher")
    analyze(arguments)
