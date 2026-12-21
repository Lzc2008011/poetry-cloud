"""Aggregate all Round 4 blind pairwise matches across Part 1 (OE01-03/08-10) and Part 2 (OE04-07/11-12)."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_unblinded(folder_name: str, rev_filename: str) -> dict | None:
    d = HERE / folder_name
    rp = d / rev_filename
    kp = d / "key.json"
    if not rp.exists() or not kp.exists():
        return None
    key = json.loads(kp.read_text(encoding="utf-8"))
    raw = rp.read_text(encoding="utf-8").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        raw = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
    rev = json.loads(raw)
    kmap = {m["task_id"]: m for m in key["mapping"]}
    rows = []
    tally = {}
    for j in rev["judgements"]:
        tid = j["task_id"]
        w = j["winner"]
        real = "Tie" if w == "Tie" else kmap[tid][w]
        tally[real] = tally.get(real, 0) + 1
        rows.append({
            "task_id": tid,
            "blind_winner": w,
            "real_winner": real,
            "verdict_reason": j.get("verdict_reason", ""),
        })
    return {
        "folder": folder_name,
        "conditions": key["conditions"],
        "tally": tally,
        "rows": rows,
        "overall_observation": rev.get("overall_observation", ""),
    }


def main():
    batches = [
        ("Part 1 · A vs B", "blind_ab", "blind_review_ab.json"),
        ("Part 1 · A vs C", "blind_ac", "blind_review_ac.json"),
        ("Part 1 · B vs C", "blind_bc", "blind_review_bc.json"),
        ("Part 2 · A2 vs B2", "blind_p2_ab", "blind_review_p2_ab.json"),
        ("Part 2 · A2 vs C2", "blind_p2_ac", "blind_review_p2_ac.json"),
        ("Part 2 · B2 vs C2", "blind_p2_bc", "blind_review_p2_bc.json"),
    ]
    summary = {"batches": {}, "totals_by_arm": {"A": 0, "B": 0, "C": 0, "Tie": 0}}
    for label, folder, fname in batches:
        res = load_unblinded(folder, fname)
        if not res:
            continue
        summary["batches"][label] = res
        for arm_name, cnt in res["tally"].items():
            if arm_name == "Tie":
                summary["totals_by_arm"]["Tie"] += cnt
            elif arm_name.startswith("A"):
                summary["totals_by_arm"]["A"] += cnt
            elif arm_name.startswith("B"):
                summary["totals_by_arm"]["B"] += cnt
            elif arm_name.startswith("C"):
                summary["totals_by_arm"]["C"] += cnt
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
