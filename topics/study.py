"""Author-held-out topic clustering of the two public anthology samples."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import argparse
import json
from math import comb, log, sqrt
from pathlib import Path
import random
import re
import sqlite3


HERE = Path(__file__).resolve().parent
CONFIGS = ((6, (1,)), (9, (1,)), (6, (1, 2)))
SEEDS = (17, 53, 97)
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U000323af]+")
NEAR_DUPLICATE = 0.80


def load_records(path):
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT id, source_path, source_index, dynasty, title, author, paragraphs_json
               FROM records ORDER BY id"""
        )
        records = []
        for row in rows:
            item = dict(row)
            item["paragraphs"] = json.loads(item.pop("paragraphs_json"))
            item["parts"] = HAN.findall(" ".join(item["paragraphs"]))
            item["text"] = "".join(item["parts"])
            records.append(item)
    return records


def shingles(text):
    return {text[index:index + 3] for index in range(len(text) - 2)}


def remove_versions(records):
    kept, audit, shingle_sets = [], [], []
    for record in records:
        if not record["text"]:
            audit.append({"removed": record["id"], "reason": "无可用汉字"})
            continue
        sample = shingles(record["text"])
        for earlier, earlier_sample in zip(kept, shingle_sets):
            exact = record["text"] == earlier["text"]
            enough = min(len(record["text"]), len(earlier["text"])) >= 20
            ratio = min(len(sample), len(earlier_sample)) / max(len(sample), len(earlier_sample), 1)
            similarity = len(sample & earlier_sample) / len(sample | earlier_sample) if enough and ratio >= NEAR_DUPLICATE else 0
            if exact or similarity >= NEAR_DUPLICATE:
                audit.append({"removed": record["id"], "kept": earlier["id"],
                              "reason": "正文相同" if exact else "近似版本",
                              "jaccard": 1.0 if exact else round(similarity, 4)})
                break
        else:
            kept.append(record)
            shingle_sets.append(sample)
    return kept, audit


def split_authors(records):
    # Use normalized author strings as groups, including same author across both books.
    authors = sorted({row["author"].strip() for row in records})
    random.Random(20261127).shuffle(authors)
    heldout = set(authors[:round(len(authors) * 0.23)])
    return ([row for row in records if row["author"].strip() not in heldout],
            [row for row in records if row["author"].strip() in heldout])


def terms(record, sizes):
    return Counter(part[index:index + size] for part in record["parts"]
                   for size in sizes for index in range(len(part) - size + 1))


def normalize(weights):
    norm = sqrt(sum(value * value for value in weights.values()))
    return {key: value / norm for key, value in weights.items()} if norm else {}


def vectorize(train, test, sizes):
    training_counts = [terms(record, sizes) for record in train]
    frequency = Counter(term for count in training_counts for term in count)
    idf = {term: 1 + log((len(train) + 1) / (df + 1))
           for term, df in frequency.items() if 3 <= df <= len(train) * 0.75}

    def vector(count):
        return normalize({term: (1 + log(number)) * idf[term]
                          for term, number in count.items() if term in idf})

    return [vector(count) for count in training_counts], [vector(terms(row, sizes)) for row in test], len(idf)


def score(sample, center):
    return sum(value * center.get(term, 0.0) for term, value in sample.items())


def rankings(vectors, centers):
    return [sorted(((score(vector, center), index) for index, center in enumerate(centers)),
                   key=lambda pair: (-pair[0], pair[1])) for vector in vectors]


def cluster(vectors, k, seed):
    """Spherical k-means: cosine assignment and renormalized cluster means."""
    rng = random.Random(seed)
    samples = [vector for vector in vectors if vector]
    centers = rng.sample(samples, k)
    previous = None
    for iteration in range(1, 61):
        assignments = [ranking[0][1] for ranking in rankings(samples, centers)]
        if assignments == previous:
            return centers, iteration, True
        totals = [defaultdict(float) for _ in range(k)]
        for vector, index in zip(samples, assignments):
            for term, value in vector.items():
                totals[index][term] += value
        centers = [normalize(total) if total else rng.choice(samples) for total in totals]
        previous = assignments
    return centers, iteration, False


def adjusted_rand(left, right):
    table = Counter(zip(left, right))
    both = sum(comb(n, 2) for n in table.values())
    a = sum(comb(n, 2) for n in Counter(left).values())
    b = sum(comb(n, 2) for n in Counter(right).values())
    possible = comb(len(left), 2)
    if not possible:
        return None
    expected = a * b / possible
    ceiling = (a + b) / 2
    return round((both - expected) / (ceiling - expected), 4) if ceiling != expected else 1.0


def example(record, ranking):
    return {**{key: record[key] for key in ("id", "author", "title", "dynasty", "source_path", "source_index")},
            "opening": record["paragraphs"][0], "cosine": round(ranking[0][0], 4),
            "margin": round(ranking[0][0] - ranking[1][0], 4), "second_topic": ranking[1][1] + 1}


def describe(records, scores, centers):
    clusters = [[] for _ in centers]
    for row, ranking in zip(records, scores):
        if ranking[0][0] > 0:
            clusters[ranking[0][1]].append(example(row, ranking))
    output = []
    for index, (members, center) in enumerate(zip(clusters, centers), 1):
        top = sorted(members, key=lambda row: (-row["cosine"], row["id"]))
        edge = sorted(members, key=lambda row: (row["margin"], row["id"]))
        output.append({"topic": index, "keywords": sorted(center, key=lambda term: (-center[term], term))[:12],
                       "size": len(members), "dynasties": Counter(row["dynasty"] for row in members),
                       "max_author_share": round(max(Counter(row["author"] for row in members).values(), default=0)
                                                 / max(len(members), 1), 4),
                       "representatives": top[:2], "boundaries": edge[:1]})
    return output


def run(path):
    records = load_records(path)
    kept, audit = remove_versions(records)
    train, test = split_authors(kept)
    train_authors = sorted({row["author"].strip() for row in train})
    test_authors = sorted({row["author"].strip() for row in test})
    assert not set(train_authors).intersection(test_authors)
    report = {"source": path.name, "sha256": sha256(path.read_bytes()).hexdigest(), "input": len(records),
              "retained": len(kept), "dedup": audit, "split_seed": 20261127,
              "train": len(train), "test": len(test), "train_authors": train_authors, "test_authors": test_authors,
              "configs": []}
    first_run = []
    for k, sizes in CONFIGS:
        training, heldout, vocab_size = vectorize(train, test, sizes)
        models, score_rows = [], []
        for seed in SEEDS:
            centers, iterations, converged = cluster(training, k, seed)
            evaluation = rankings(heldout, centers)
            score_rows.append(evaluation)
            models.append({"seed": seed, "iterations": iterations, "converged": converged,
                           "train_mean_cosine": round(sum(row[0][0] for row in rankings(training, centers)) / len(training), 4),
                           "test_mean_cosine": round(sum(row[0][0] for row in evaluation) / len(evaluation), 4)})
            if seed == SEEDS[0]:
                topics = describe(test, evaluation, centers)
        labeled = [[rows[i][0][1] for i, vec in enumerate(heldout) if vec] for rows in score_rows]
        first_run.append([rows[0][1] if vector else -1 for rows, vector in zip(score_rows[0], heldout)])
        report["configs"].append({"k": k, "sizes": sizes, "vocabulary": vocab_size,
                                  "heldout_zero_vector": sum(not vec for vec in heldout), "models": models,
                                  "heldout_seed_ari": [{"seeds": [SEEDS[i], SEEDS[j]],
                                                        "ari": adjusted_rand(labeled[i], labeled[j])}
                                                       for i, j in combinations(range(len(SEEDS)), 2)],
                                  "heldout_topics_seed17": topics})
    report["cross_config_ari_seed17"] = [
        {"configs": [i + 1, j + 1],
         "ari": adjusted_rand(*zip(*pairs)) if pairs else None}
        for i, j in combinations(range(len(first_run)), 2)
        for pairs in [[(a, b) for a, b in zip(first_run[i], first_run[j]) if min(a, b) >= 0]]
    ]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=HERE.parent / "research" / "anthologies.sqlite3")
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(args.database), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
