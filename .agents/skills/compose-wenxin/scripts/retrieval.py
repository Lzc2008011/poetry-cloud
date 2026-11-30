"""Rank reading leads by the wording of a craft question."""
import math
import re
from collections import Counter

WORDS = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+", re.I)


def grams(text):
    features = set()
    for word in WORDS.findall(text.casefold()):
        if word.isascii():
            features.add(word)
        else:
            for size in (2, 3):
                features.update(word[i:i + size] for i in range(len(word) - size + 1))
    return features


def rank_routes(query, entries):
    query = query.strip().casefold()
    query_grams = grams(query)
    rows = []
    frequency = Counter()
    for entry in entries:
        if entry["id"].casefold() == query:
            return [dict(entry, matched=[entry["id"]])]
        phrases = [entry["title"], *entry["cues"]]
        vocabulary = set().union(*(grams(phrase) for phrase in phrases))
        frequency.update(vocabulary)
        rows.append((entry, phrases, vocabulary))
    ranked = []
    for entry, phrases, vocabulary in rows:
        overlap = query_grams & vocabulary
        exact = {phrase for phrase in phrases if len(phrase) >= 2 and phrase.casefold() in query}
        if not exact and len(overlap) < 2 and query not in overlap:
            continue
        weight = sum(math.log((1 + len(rows)) / frequency[gram]) for gram in sorted(overlap))
        score = weight + sum(min(len(phrase), 8) for phrase in exact)
        matched = sorted(exact or overlap, key=lambda value: (-len(value), value))[:6]
        ranked.append((score, entry["id"], dict(entry, matched=matched)))
    return [entry for _, _, entry in sorted(ranked, key=lambda row: (-row[0], row[1]))]
