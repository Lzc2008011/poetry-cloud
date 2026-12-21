"""Aggregate cross-model blind verdicts for the Wenxin Round 5 Holdout-8.

Reads the isolated decryption key (``key_all_24.json``), the blind pack
(``blind_all_24.json``), optional hard-verification reports and any number of
anonymous reviewer verdict files, then produces:

* per-arm win rates, split by reviewer and pooled;
* pairwise head-to-head records (A vs B-Gated, A vs C3, B-Gated vs C3);
* cross-model raw agreement and Cohen's Kappa;
* a per-match detail table;
* the Wave 4 promotion gate check;
* a 4-item human blind pack (甲稿 / 乙稿) plus its separate decryption key.

Run::

    python -X utf8 aggregate_holdout8.py \
        --review reviews_sol.json --review reviews_gemini.json \
        --hard-report verify_A.json --hard-report verify_B.json --hard-report verify_C.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Iterable

HERE = Path(__file__).resolve().parent

PAIR_ARMS = {
    "AB": ("A", "B-Gated"),
    "AC": ("A", "C3"),
    "BC": ("B-Gated", "C3"),
}
ARM_ORDER = ("A", "B-Gated", "C3")
CATEGORY_PRIORITY_HINTS = ("中长调", "水调歌头", "七律", "集句", "歌行", "临江仙", "五律")


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _strip_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    return text


def load_review(path: Path) -> dict:
    raw = Path(path).read_text(encoding="utf-8-sig")
    data = json.loads(_strip_fence(raw))
    name = data.get("reviewer") or Path(path).stem
    judgements: dict[str, dict] = {}
    for item in data.get("judgements", []):
        match_id = item.get("match_id")
        if match_id:
            judgements[match_id] = item
    return {
        "reviewer": name,
        "source": Path(path).name,
        "judgements": judgements,
        "raw": data,
    }


# ---------------------------------------------------------------------------
# Unblinding / normalisation
# ---------------------------------------------------------------------------

def normalize_winner(value) -> str:
    text = str(value or "").strip().lower()
    if text in {"alpha", "a", "甲", "甲稿"}:
        return "Alpha"
    if text in {"beta", "b", "乙", "乙稿"}:
        return "Beta"
    if text in {"tie", "draw", "平", "平局"}:
        return "Tie"
    return "Unknown"


def unblind_review(review: dict, mapping: dict[str, dict]) -> list[dict]:
    judgements = review["judgements"]
    if isinstance(judgements, list):
        judgements = {item["match_id"]: item for item in judgements if item.get("match_id")}
    rows = []
    for match_id, judgement in judgements.items():
        entry = mapping.get(match_id)
        if not entry:
            continue
        side = normalize_winner(judgement.get("winner"))
        if side == "Alpha":
            arm = entry["alpha_arm"]
        elif side == "Beta":
            arm = entry["beta_arm"]
        else:
            arm = "Tie"
        rows.append(
            {
                "match_id": match_id,
                "task_id": entry["task_id"],
                "pair": entry["pair"],
                "side": side,
                "arm": arm,
                "reason": judgement.get("reason", judgement.get("verdict_reason", "")),
                "dimensions": judgement.get("dimensions", {}),
            }
        )
    rows.sort(key=lambda row: row["match_id"])
    return rows


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def _ordered_arms(arms: Iterable[str]) -> list[str]:
    known = [arm for arm in ARM_ORDER if arm in set(arms)]
    extras = sorted(set(arms) - set(known))
    return known + extras


def arm_statistics(rows: list[dict], arms: Iterable[str]) -> dict:
    arms = _ordered_arms(arms)
    stats = {
        "arms": {arm: {"wins": 0, "matches": 0} for arm in arms},
        "pairs": {
            code: {
                "arms": {left: 0, right: 0},
                "ties": 0,
                "total": 0,
            }
            for code, (left, right) in PAIR_ARMS.items()
        },
        "vs_a": {arm: {"wins": 0, "total": 0} for arm in arms if arm != "A"},
    }
    for row in rows:
        code = row["pair"]
        if code not in stats["pairs"]:
            continue
        left, right = PAIR_ARMS[code]
        pair = stats["pairs"][code]
        pair["total"] += 1
        stats["arms"].setdefault(left, {"wins": 0, "matches": 0})
        stats["arms"].setdefault(right, {"wins": 0, "matches": 0})
        stats["arms"][left]["matches"] += 1
        stats["arms"][right]["matches"] += 1
        if row["arm"] == "Tie":
            pair["ties"] += 1
        elif row["arm"] in pair["arms"]:
            pair["arms"][row["arm"]] += 1
            stats["arms"][row["arm"]]["wins"] += 1
        if "A" in (left, right):
            other = right if left == "A" else left
            stats["vs_a"].setdefault(other, {"wins": 0, "total": 0})
            stats["vs_a"][other]["total"] += 1
            if row["arm"] == other:
                stats["vs_a"][other]["wins"] += 1
    for arm, data in stats["arms"].items():
        data["win_rate"] = round(data["wins"] / data["matches"], 4) if data["matches"] else 0.0
    for arm, data in stats["vs_a"].items():
        data["rate"] = round(data["wins"] / data["total"], 4) if data["total"] else 0.0
    return stats


def cohens_kappa(labels_a: list[str], labels_b: list[str]) -> dict | None:
    """Cohen's Kappa for two raters over a shared list of categorical labels."""
    if len(labels_a) != len(labels_b):
        raise ValueError("两个评分序列长度不一致")
    n = len(labels_a)
    if n == 0:
        return None
    categories = sorted(set(labels_a) | set(labels_b))
    observed = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    expected = 0.0
    for label in categories:
        pa = labels_a.count(label) / n
        pb = labels_b.count(label) / n
        expected += pa * pb
    if expected >= 1.0:
        kappa = 1.0 if observed >= 1.0 else 0.0
    else:
        kappa = (observed - expected) / (1 - expected)
    return {
        "common": n,
        "raw_agreement": round(observed, 4),
        "expected_agreement": round(expected, 4),
        "kappa": round(kappa, 4),
        "categories": categories,
    }


def reviewer_agreement(per_reviewer_rows: dict[str, list[dict]], reviewers: list[str]) -> list[dict]:
    by_reviewer = {
        name: {row["match_id"]: row for row in rows}
        for name, rows in per_reviewer_rows.items()
    }
    agreements = []
    for i in range(len(reviewers)):
        for j in range(i + 1, len(reviewers)):
            a, b = reviewers[i], reviewers[j]
            common = sorted(set(by_reviewer[a]) & set(by_reviewer[b]))
            labels_a = [by_reviewer[a][mid]["side"] for mid in common]
            labels_b = [by_reviewer[b][mid]["side"] for mid in common]
            result = cohens_kappa(labels_a, labels_b) or {
                "common": 0, "raw_agreement": None, "expected_agreement": None, "kappa": None
            }
            results = {
                "reviewer_a": a,
                "reviewer_b": b,
                **result,
            }
            # A concrete, human-readable interpretation appended later in Markdown.
            agreements.append(results)
    return agreements


def per_task_detail(per_reviewer_rows: dict[str, list[dict]], reviewers: list[str],
                    mapping: dict[str, dict]) -> list[dict]:
    detail = []
    for match_id in sorted(mapping):
        entry = mapping[match_id]
        winners = {}
        for name in reviewers:
            row = next((r for r in per_reviewer_rows[name] if r["match_id"] == match_id), None)
            winners[name] = row["arm"] if row else "—"
        values = [value for value in winners.values() if value != "—"]
        agreed = len(values) >= 2 and len(set(values)) == 1
        detail.append(
            {
                "match_id": match_id,
                "task_id": entry["task_id"],
                "pair": entry["pair"],
                "winners": winners,
                "agreed": agreed,
            }
        )
    return detail


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def compute_summary(
    key_data: dict,
    reviews: list[dict],
    hard_reports: list[dict] | None = None,
) -> dict:
    mapping = key_data["mapping"]
    arm_labels = key_data.get("arm_labels", {})
    reviewers = [review["reviewer"] for review in reviews]

    per_reviewer_rows = {
        review["reviewer"]: unblind_review(review, mapping) for review in reviews
    }
    all_rows = [row for rows in per_reviewer_rows.values() for row in rows]
    arms = set()
    for entry in mapping.values():
        arms.update({entry["alpha_arm"], entry["beta_arm"]})
    arms |= set(arm_labels)

    per_reviewer = {
        name: arm_statistics(rows, arms) for name, rows in per_reviewer_rows.items()
    }
    pooled = arm_statistics(all_rows, arms)
    agreements = reviewer_agreement(per_reviewer_rows, reviewers)
    per_task = per_task_detail(per_reviewer_rows, reviewers, mapping)

    vs_a = pooled["vs_a"]
    b_rate = vs_a.get("B-Gated", {}).get("rate", 0.0)
    c_rate = vs_a.get("C3", {}).get("rate", 0.0)
    b_pass = b_rate > 0.5
    c_pass = c_rate >= 0.65
    promotion = {
        "b_vs_a_rate": b_rate,
        "b_vs_a_wins": vs_a.get("B-Gated", {}).get("wins", 0),
        "b_vs_a_total": vs_a.get("B-Gated", {}).get("total", 0),
        "c_vs_a_rate": c_rate,
        "c_vs_a_wins": vs_a.get("C3", {}).get("wins", 0),
        "c_vs_a_total": vs_a.get("C3", {}).get("total", 0),
        "b_pass": b_pass,
        "c_pass": c_pass,
        "gate_reached": b_pass or c_pass,
    }

    hard_summary = []
    for report in hard_reports or []:
        failed = [row["task_id"] for row in report.get("tasks", []) if not row.get("hard_pass")]
        hard_summary.append(
            {
                "condition": report.get("condition"),
                "executor": report.get("executor"),
                "passed": report.get("passed"),
                "total": report.get("total"),
                "pass_rate": report.get("pass_rate"),
                "failed": failed,
            }
        )

    return {
        "benchmark_id": key_data.get("benchmark_id"),
        "seed": key_data.get("seed"),
        "match_count": len(mapping),
        "reviewers": reviewers,
        "arm_labels": arm_labels,
        "hard_reports": hard_summary,
        "per_reviewer": per_reviewer,
        "pooled": pooled,
        "agreement": agreements,
        "per_task": per_task,
        "promotion": promotion,
    }


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------

def _fmt_rate(data: dict) -> str:
    rate = data.get("win_rate", data.get("rate", 0.0))
    wins = data.get("wins", 0)
    matches = data.get("matches", data.get("total", 0))
    return f"{wins}/{matches} ({rate * 100:.1f}%)"


def render_report(summary: dict) -> str:
    lines: list[str] = []
    lines.append("# 文心第五轮 · Holdout-8 双盲评测聚合报告")
    lines.append("")
    lines.append(f"- 基准: `{summary.get('benchmark_id')}`")
    lines.append(f"- 随机种子: `{summary.get('seed')}`")
    lines.append(f"- 总场次: **{summary.get('match_count')}**")
    lines.append(f"- 评委: {', '.join(f'**{name}**' for name in summary['reviewers'])}")
    if summary.get("arm_labels"):
        labels = "；".join(f"`{arm}` = {label}" for arm, label in summary["arm_labels"].items())
        lines.append(f"- 臂标签: {labels}")
    lines.append("")

    # 1. Hard verification
    lines.append("## 1. 硬约束校验概览")
    lines.append("")
    if summary.get("hard_reports"):
        lines.append("| 条件 | 执行器 | 通过 | 通过率 | 未通过题目 |")
        lines.append("|---|---|---|---|---|")
        for report in summary["hard_reports"]:
            failed = "、".join(report["failed"]) if report["failed"] else "—"
            lines.append(
                f"| {report.get('condition') or '—'} | {report.get('executor') or '—'} | "
                f"{report.get('passed')}/{report.get('total')} | "
                f"{(report.get('pass_rate') or 0) * 100:.1f}% | {failed} |"
            )
    else:
        lines.append("_未提供硬校验报告。_")
    lines.append("")

    # 2. Arm win rates
    lines.append("## 2. 各臂胜率（按评委分开及合并）")
    lines.append("")
    header = "| 臂 | " + " | ".join(summary["reviewers"]) + " | 合并 |"
    lines.append(header)
    lines.append("|---" * (len(summary["reviewers"]) + 2) + "|")
    for arm in _ordered_arms(summary["pooled"]["arms"]):
        cells = []
        for name in summary["reviewers"]:
            cells.append(_fmt_rate(summary["per_reviewer"][name]["arms"].get(arm, {})))
        cells.append(_fmt_rate(summary["pooled"]["arms"].get(arm, {})))
        lines.append(f"| **{arm}** | " + " | ".join(cells) + " |")
    lines.append("")

    # 3. Pairwise
    lines.append("## 3. 两两交手战绩")
    lines.append("")
    lines.append("| 对阵 | " + " | ".join(summary["reviewers"]) + " | 合并 |")
    lines.append("|---" * (len(summary["reviewers"]) + 2) + "|")
    for code, (left, right) in PAIR_ARMS.items():
        cells = []
        for name in summary["reviewers"]:
            pair = summary["per_reviewer"][name]["pairs"][code]
            cells.append(f"{left} {pair['arms'][left]} – {pair['arms'][right]} {right}（平 {pair['ties']}）")
        pair = summary["pooled"]["pairs"][code]
        cells.append(f"{left} {pair['arms'][left]} – {pair['arms'][right]} {right}（平 {pair['ties']}）")
        lines.append(f"| {code} | " + " | ".join(cells) + " |")
    lines.append("")

    # 4. Agreement
    lines.append("## 4. 跨模型评委一致率")
    lines.append("")
    if summary.get("agreement"):
        lines.append("| 评委对 | 共同场次 | Raw Agreement | Cohen's Kappa |")
        lines.append("|---|---|---|---|")
        for item in summary["agreement"]:
            raw = item.get("raw_agreement")
            kappa = item.get("kappa")
            lines.append(
                f"| {item['reviewer_a']} ↔ {item['reviewer_b']} | {item.get('common')} | "
                f"{raw * 100:.1f}% | {kappa:.3f} |"
                if raw is not None and kappa is not None
                else f"| {item['reviewer_a']} ↔ {item['reviewer_b']} | 0 | — | — |"
            )
    else:
        lines.append("_需要至少两位评委才能计算一致率。_")
    lines.append("")

    # 5. Per-task detail
    lines.append("## 5. 逐题明细")
    lines.append("")
    lines.append("| 场次 | 题目 | 对阵 | " + " | ".join(summary["reviewers"]) + " | 一致 |")
    lines.append("|---" * (len(summary["reviewers"]) + 4) + "|")
    for row in summary["per_task"]:
        winners = " | ".join(row["winners"].get(name, "—") for name in summary["reviewers"])
        lines.append(
            f"| {row['match_id']} | {row['task_id']} | {row['pair']} | {winners} | "
            f"{'✓' if row['agreed'] else '✗'} |"
        )
    lines.append("")

    # 6. Promotion gate
    lines.append("## 6. Wave 4 晋升门槛")
    lines.append("")
    promotion = summary["promotion"]
    lines.append(
        f"- **B-Gated 胜 A**: {promotion['b_vs_a_wins']}/{promotion['b_vs_a_total']} "
        f"= {promotion['b_vs_a_rate'] * 100:.1f}% —— 门槛 >50%，{'达成 ✅' if promotion['b_pass'] else '未达成 ❌'}"
    )
    lines.append(
        f"- **C3 胜 A**: {promotion['c_vs_a_wins']}/{promotion['c_vs_a_total']} "
        f"= {promotion['c_vs_a_rate'] * 100:.1f}% —— 门槛 ≥65%，{'达成 ✅' if promotion['c_pass'] else '未达成 ❌'}"
    )
    lines.append(
        f"- **结论**: {'达到晋升门槛 🎉' if promotion['gate_reached'] else '未达到晋升门槛，维持现行路线'}"
    )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Human blind pack
# ---------------------------------------------------------------------------

def _category_score(category: str) -> int:
    return sum(20 for hint in CATEGORY_PRIORITY_HINTS if hint in (category or ""))


def select_human_items(
    summary: dict,
    key_data: dict,
    blind_data: dict,
    count: int = 4,
    seed: int = 20261130,
) -> list[dict]:
    mapping = key_data["mapping"]
    texts = {match["match_id"]: match for match in blind_data.get("matches", [])}
    reviewers = summary["reviewers"]

    promotion = summary["promotion"]
    strongest_new = "C3" if promotion["c_vs_a_rate"] >= promotion["b_vs_a_rate"] else "B-Gated"

    detail_by_id = {row["match_id"]: row for row in summary["per_task"]}
    scored = []
    for match_id, entry in mapping.items():
        if match_id not in texts:
            continue
        detail = detail_by_id.get(match_id, {})
        winners = [detail.get("winners", {}).get(name, "—") for name in reviewers]
        decided = [value for value in winners if value != "—"]
        disagree = len(set(decided)) > 1
        score = 0
        if disagree:
            score += 1000
        pair_arms = set(PAIR_ARMS.get(entry["pair"], ()))
        if "A" in pair_arms and strongest_new in pair_arms:
            score += 200
        score += _category_score(texts[match_id].get("category", ""))
        scored.append(
            {
                "match_id": match_id,
                "task_id": entry["task_id"],
                "pair": entry["pair"],
                "score": score,
                "disagree": disagree,
            }
        )
    scored.sort(key=lambda item: (-item["score"], item["match_id"]))

    chosen: list[dict] = []
    used_tasks: set[str] = set()
    for item in scored:
        if len(chosen) >= count:
            break
        if item["task_id"] in used_tasks:
            continue
        chosen.append(item)
        used_tasks.add(item["task_id"])
    # If there are fewer distinct tasks than requested, allow repeats.
    if len(chosen) < count:
        for item in scored:
            if len(chosen) >= count:
                break
            if item not in chosen:
                chosen.append(item)

    results = []
    for index, item in enumerate(chosen, 1):
        match_id = item["match_id"]
        entry = mapping[match_id]
        match = texts[match_id]
        swap = bool(hashlib.sha256(f"{seed}|human|{match_id}".encode("utf-8")).digest()[0] & 1)
        if swap:
            jia_arm, yi_arm = entry["beta_arm"], entry["alpha_arm"]
            jia_text, yi_text = match["beta_text"], match["alpha_text"]
        else:
            jia_arm, yi_arm = entry["alpha_arm"], entry["beta_arm"]
            jia_text, yi_text = match["alpha_text"], match["beta_text"]
        results.append(
            {
                "index": index,
                "match_id": match_id,
                "task_id": item["task_id"],
                "category": match.get("category"),
                "prompt": match.get("prompt"),
                "jia_text": jia_text,
                "yi_text": yi_text,
                "jia_arm": jia_arm,
                "yi_arm": yi_arm,
                "disagree": item["disagree"],
            }
        )
    return results


def render_human_pack(items: list[dict]) -> str:
    lines = [
        "# 真人盲选包 · 文心第五轮 Holdout-8",
        "",
        "> 请在 **5 分钟**内凭第一直觉判断：每题两首中，哪一首更打动你、更像好诗。",
        "> 只需在每题末尾写下 **甲** 或 **乙**，无需说明理由。不要查资料，不要反复推敲。",
        "",
    ]
    for item in items:
        lines.append(f"## 第 {item['index']} 题 · {item.get('category') or item['task_id']}")
        lines.append("")
        if item.get("prompt"):
            lines.append("**题目要求**")
            lines.append("")
            lines.append(item["prompt"])
            lines.append("")
        lines.append("### 甲稿")
        lines.append("")
        lines.append(item["jia_text"])
        lines.append("")
        lines.append("### 乙稿")
        lines.append("")
        lines.append(item["yi_text"])
        lines.append("")
        lines.append(f"我的选择：第 {item['index']} 题 → ______（甲 / 乙）")
        lines.append("")
    return "\n".join(lines)


def human_key(items: list[dict], seed: int) -> dict:
    return {
        "seed": seed,
        "note": "本文件为真人盲选包解密表，请勿与 human_blind_pack.md 一并交给盲评者。",
        "items": [
            {
                "index": item["index"],
                "match_id": item["match_id"],
                "task_id": item["task_id"],
                "甲": item["jia_arm"],
                "乙": item["yi_arm"],
            }
            for item in items
        ],
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", default=str(HERE / "key_all_24.json"))
    parser.add_argument("--blind", default=str(HERE / "blind_all_24.json"))
    parser.add_argument("--review", action="append", required=True, help="Anonymous reviewer JSON (repeatable)")
    parser.add_argument("--hard-report", action="append", default=[], help="verify_hard JSON report (repeatable)")
    parser.add_argument("--report-out", default=str(HERE / "results_holdout8.md"))
    parser.add_argument("--human-pack-out", default=str(HERE / "human_blind_pack.md"))
    parser.add_argument("--human-key-out", default=str(HERE / "human_blind_key.json"))
    parser.add_argument("--human-count", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20261130)
    args = parser.parse_args()

    key_data = load_json(Path(args.key))
    blind_data = load_json(Path(args.blind))
    reviews = [load_review(Path(path)) for path in args.review]
    hard_reports = [load_json(Path(path)) for path in args.hard_report]

    summary = compute_summary(key_data, reviews, hard_reports)
    report_md = render_report(summary)
    Path(args.report_out).write_text(report_md, encoding="utf-8")

    items = select_human_items(summary, key_data, blind_data, count=args.human_count, seed=args.seed)
    Path(args.human_pack_out).write_text(render_human_pack(items), encoding="utf-8")
    Path(args.human_key_out).write_text(
        json.dumps(human_key(items, args.seed), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "report": args.report_out,
                "human_pack": args.human_pack_out,
                "human_key": args.human_key_out,
                "human_items": len(items),
                "promotion": summary["promotion"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
