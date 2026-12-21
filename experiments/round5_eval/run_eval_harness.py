"""Blind pairwise packaging harness for the Wenxin Round 5 Holdout-8.

Takes three condition manuscripts (``A``, ``B-Gated``, ``C3``) and produces a
100% anonymous blind judging pack covering all three pairwise contests
(``AB`` / ``AC`` / ``BC``, 8 tasks each, 24 matches total).

The blind pack keeps only six fields per match::

    match_id, task_id, category, prompt, alpha_text, beta_text

The Alpha/Beta left-right order is deterministically shuffled from the seed.
The isolated ``key_all_24.json`` file is the only place that records which arm
produced Alpha and Beta.  No ``author_notes``, ``condition``, ``executor``,
``route_card``, ``lineage`` or path hint ever reaches the blind pack.

Run::

    python -X utf8 run_eval_harness.py \
        --cond-a cond_a.json --cond-b cond_b_gated.json --cond-c cond_c3.json \
        --out-dir . --seed 20261130
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
HOLDOUT_PATH = HERE / "holdout8.json"

# Order matters only for deterministic match_id assignment.
PAIRS = (
    ("AB", "A", "B-Gated"),
    ("AC", "A", "C3"),
    ("BC", "B-Gated", "C3"),
)

ALLOWED_MATCH_KEYS = frozenset(
    {"match_id", "task_id", "category", "prompt", "alpha_text", "beta_text"}
)
FORBIDDEN_KEYS = frozenset(
    {
        "author_notes",
        "condition",
        "executor",
        "route_card",
        "lineage",
        "model",
        "source",
        "source_path",
        "path",
        "budget",
        "arm",
    }
)


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, obj) -> bytes:
    payload = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    Path(path).write_bytes(payload)
    return payload


def load_condition(path: Path, fallback_label: str) -> dict:
    """Load one condition manuscript into ``{task_id: text}`` plus metadata."""
    data = load_json(path)
    drafts = data.get("drafts")
    if drafts is None:
        drafts = data.get("submissions", [])
    texts: dict[str, str] = {}
    for item in drafts:
        task_id = item.get("task_id")
        if task_id is None:
            continue
        text = item.get("text")
        if text is None:
            text = item.get("poem", "")
        texts[task_id] = text
    return {
        "label": data.get("condition") or fallback_label,
        "executor": data.get("executor"),
        "texts": texts,
    }


def _flip(seed: int, pair: str, task_id: str) -> bool:
    digest = hashlib.sha256(f"{seed}|{pair}|{task_id}".encode("utf-8")).digest()
    return bool(digest[0] & 1)


def assert_clean(matches: list[dict]) -> None:
    """Hard guarantee that no identifying field leaked into the blind pack."""
    for match in matches:
        keys = set(match)
        if keys != ALLOWED_MATCH_KEYS:
            raise AssertionError(f"盲评包字段异常 {match.get('match_id')}: {sorted(keys)}")
        leaked = keys & FORBIDDEN_KEYS
        if leaked:
            raise AssertionError(f"盲评包泄露字段 {match.get('match_id')}: {sorted(leaked)}")
        for side in ("alpha_text", "beta_text"):
            if not isinstance(match[side], str):
                raise AssertionError(f"{match.get('match_id')} 的 {side} 必须为字符串")


def build_packages(
    benchmark: dict,
    arms: dict[str, dict],
    seed: int = 20261130,
) -> dict:
    """Build the 24 blind matches plus the isolated decryption key."""
    tasks = benchmark["tasks"]
    matches: list[dict] = []
    mapping: dict[str, dict] = {}
    pair_index: dict[str, list[str]] = {code: [] for code, _, _ in PAIRS}

    index = 0
    for pair_code, arm_left, arm_right in PAIRS:
        for task in tasks:
            task_id = task["id"]
            if task_id not in arms[arm_left]["texts"] or task_id not in arms[arm_right]["texts"]:
                raise ValueError(f"{pair_code} 缺少 {task_id} 的稿件")
            index += 1
            match_id = f"M{index:02d}"
            flip = _flip(seed, pair_code, task_id)
            if flip:
                alpha_arm, beta_arm = arm_right, arm_left
            else:
                alpha_arm, beta_arm = arm_left, arm_right
            matches.append(
                {
                    "match_id": match_id,
                    "task_id": task_id,
                    "category": task.get("category"),
                    "prompt": task.get("prompt"),
                    "alpha_text": arms[alpha_arm]["texts"][task_id],
                    "beta_text": arms[beta_arm]["texts"][task_id],
                }
            )
            mapping[match_id] = {
                "task_id": task_id,
                "pair": pair_code,
                "alpha_arm": alpha_arm,
                "beta_arm": beta_arm,
            }
            pair_index[pair_code].append(match_id)

    assert_clean(matches)
    return {
        "benchmark_id": benchmark.get("benchmark_id"),
        "seed": seed,
        "match_count": len(matches),
        "pair_counts": {code: len(ids) for code, ids in pair_index.items()},
        "matches": matches,
        "mapping": mapping,
        "pair_index": pair_index,
        "arm_labels": {key: value["label"] for key, value in arms.items()},
        "arm_executors": {key: value.get("executor") for key, value in arms.items()},
    }


def write_packages(package: dict, out_dir: Path, split_pairs: bool = True) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    blind = {
        "benchmark_id": package["benchmark_id"],
        "seed": package["seed"],
        "match_count": package["match_count"],
        "matches": package["matches"],
    }
    key = {
        "benchmark_id": package["benchmark_id"],
        "seed": package["seed"],
        "arm_labels": package["arm_labels"],
        "arm_executors": package["arm_executors"],
        "pair_counts": package["pair_counts"],
        "mapping": package["mapping"],
    }

    blind_bytes = write_json(out_dir / "blind_all_24.json", blind)
    key_bytes = write_json(out_dir / "key_all_24.json", key)

    written = ["blind_all_24.json", "key_all_24.json"]
    if split_pairs:
        by_id = {m["match_id"]: m for m in package["matches"]}
        for pair_code in package["pair_index"]:
            ids = package["pair_index"][pair_code]
            write_json(
                out_dir / f"blind_{pair_code}.json",
                {
                    "benchmark_id": package["benchmark_id"],
                    "match_count": len(ids),
                    "matches": [by_id[mid] for mid in ids],
                },
            )
            write_json(
                out_dir / f"key_{pair_code}.json",
                {
                    "benchmark_id": package["benchmark_id"],
                    "pair": pair_code,
                    "mapping": {mid: package["mapping"][mid] for mid in ids},
                },
            )
            written += [f"blind_{pair_code}.json", f"key_{pair_code}.json"]

    return {
        "files": written,
        "match_count": package["match_count"],
        "pair_counts": package["pair_counts"],
        "blind_all_24_sha256": hashlib.sha256(blind_bytes).hexdigest(),
        "key_all_24_sha256": hashlib.sha256(key_bytes).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", default=str(HOLDOUT_PATH))
    parser.add_argument("--cond-a", required=True, help="Arm A condition manuscript")
    parser.add_argument("--cond-b", required=True, help="Arm B-Gated condition manuscript")
    parser.add_argument("--cond-c", required=True, help="Arm C3 condition manuscript")
    parser.add_argument("--out-dir", default=str(HERE))
    parser.add_argument("--seed", type=int, default=20261130)
    parser.add_argument("--no-split", action="store_true", help="Only write the unified 24-match pack")
    args = parser.parse_args()

    benchmark = load_json(Path(args.benchmark))
    arms = {
        "A": load_condition(Path(args.cond_a), "A"),
        "B-Gated": load_condition(Path(args.cond_b), "B-Gated"),
        "C3": load_condition(Path(args.cond_c), "C3"),
    }
    package = build_packages(benchmark, arms, seed=args.seed)
    summary = write_packages(package, Path(args.out_dir), split_pairs=not args.no_split)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
