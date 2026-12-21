"""Evaluation harness for Round 4 open poetry benchmark (hard verification + blind pairwise packaging)."""

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_hard


def build_blind_packets(benchmark_path: Path, cond_a_path: Path, cond_b_path: Path,
                        out_dir: Path, seed: int = 20261130) -> dict:
    bench = json.loads(benchmark_path.read_text(encoding="utf-8"))
    tasks = {t["id"]: t for t in bench["tasks"]}
    a_data = json.loads(cond_a_path.read_text(encoding="utf-8"))
    b_data = json.loads(cond_b_path.read_text(encoding="utf-8"))
    a_label = a_data.get("condition", "A")
    b_label = b_data.get("condition", "B")
    a_map = {item["task_id"]: item for item in a_data["submissions"]}
    b_map = {item["task_id"]: item for item in b_data["submissions"]}

    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    packets = []
    keys = []

    for tid, task in tasks.items():
        if tid not in a_map or tid not in b_map:
            continue
        sub_a = a_map[tid]
        sub_b = b_map[tid]
        hard_a = verify_hard.verify_entry(task, sub_a["poem"], sub_a.get("readings"))
        hard_b = verify_hard.verify_entry(task, sub_b["poem"], sub_b.get("readings"))

        flip = rng.choice([True, False])
        if flip:
            alpha, beta = (sub_b, hard_b, b_label), (sub_a, hard_a, a_label)
        else:
            alpha, beta = (sub_a, hard_a, a_label), (sub_b, hard_b, b_label)

        packets.append({
            "task_id": tid,
            "category": task["category"],
            "form": task["form"],
            "prompt": task["prompt"],
            "core_literary_challenge": task["core_literary_challenge"],
            "Alpha": {
                "poem": alpha[0]["poem"],
                "hard_check": {
                    "hard_pass": alpha[1]["hard_pass"],
                    "prosody_status": alpha[1]["prosody_status"],
                    "issues": alpha[1]["issues"],
                },
            },
            "Beta": {
                "poem": beta[0]["poem"],
                "hard_check": {
                    "hard_pass": beta[1]["hard_pass"],
                    "prosody_status": beta[1]["prosody_status"],
                    "issues": beta[1]["issues"],
                },
            },
        })
        keys.append({
            "task_id": tid,
            "Alpha": alpha[2],
            "Beta": beta[2],
            "Alpha_budget": alpha[0].get("budget", {}),
            "Beta_budget": beta[0].get("budget", {}),
        })

    packets_bytes = (json.dumps({"benchmark_id": bench["benchmark_id"], "pairs": packets}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    key_bytes = (json.dumps({"seed": seed, "conditions": [a_label, b_label], "mapping": keys}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    (out_dir / "blind_pairs.json").write_bytes(packets_bytes)
    (out_dir / "key.json").write_bytes(key_bytes)
    summary = {
        "pair_count": len(packets),
        "blind_pairs_sha256": hashlib.sha256(packets_bytes).hexdigest(),
        "key_sha256": hashlib.sha256(key_bytes).hexdigest(),
        "hard_pass_counts": {
            a_label: sum(1 for k, p in zip(keys, packets) if (p["Alpha"]["hard_check"]["hard_pass"] if k["Alpha"] == a_label else p["Beta"]["hard_check"]["hard_pass"])),
            b_label: sum(1 for k, p in zip(keys, packets) if (p["Alpha"]["hard_check"]["hard_pass"] if k["Alpha"] == b_label else p["Beta"]["hard_check"]["hard_pass"])),
        },
    }
    (out_dir / "package_manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", default=str(HERE / "benchmark.json"))
    parser.add_argument("--cond-a", required=True)
    parser.add_argument("--cond-b", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--seed", type=int, default=20261130)
    args = parser.parse_args()
    summary = build_blind_packets(Path(args.benchmark), Path(args.cond_a), Path(args.cond_b), Path(args.out_dir), args.seed)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
