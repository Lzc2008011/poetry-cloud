"""Round 6 Holdout-6B deterministic verifier, blind packager & cross-model aggregator.

Pure Python 3.10+ stdlib. Reuses ``form/check.py`` (22 ci tunes + variant lookup)
and ``concordance/concordance.sqlite3`` (read-only).

Subcommands:
  verify     --drafts <file.json> [--out <report.json>]
  package    --arms A=path B=path [C=path ...] --out-dir <dir> [--seed 20261201]
  aggregate  --key <key.json> --blind <blind.json> --review <r1.json> [--review <r2.json>]
             [--hard-report <v.json> ...] --report-out <md>
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
from itertools import combinations, product
import json
from pathlib import Path
import random
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FORM_DIR = ROOT / "form"
DB_PATH = ROOT / "concordance" / "concordance.sqlite3"
HOLDOUT_PATH = HERE / "holdout6b.json"

sys.path.insert(0, str(FORM_DIR))
import check as form_check  # noqa: E402

_INVERSE_VARIANTS: dict[str, set[str]] = defaultdict(set)
for _v, _t in form_check.VARIANT_MAP.items():
    _INVERSE_VARIANTS[_t].add(_v)


def variant_class(ch: str) -> set[str]:
    forms = {ch}
    t = form_check.VARIANT_MAP.get(ch)
    if t:
        forms.add(t)
    forms |= _INVERSE_VARIANTS.get(t or ch, set())
    return forms


def term_variants(term: str) -> set[str]:
    classes = [sorted(variant_class(c)) for c in term]
    return {"".join(p) for p in product(*classes)} if classes else set()


def open_ro_db(path: Path = DB_PATH) -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.OperationalError:
        conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def _norm_title(title: str) -> str:
    chars = []
    for c in title:
        if "\u3400" <= c <= "\u9fff":
            chars.append(form_check.VARIANT_MAP.get(c, c))
    return "".join(chars)


def _check_forbidden(hc: dict, text: str, issues: list[str]) -> None:
    for ch in hc.get("forbidden_chars", []):
        hits = sorted(f for f in variant_class(ch) if f in text)
        if hits:
            issues.append(f"命中禁字: {ch} ({'/'.join(hits)})")
    for term in hc.get("forbidden_terms", []):
        hits = sorted(v for v in term_variants(term) if v in text)
        if hits:
            issues.append(f"命中禁词: {term} ({'/'.join(hits)})")


def _prosody_ok(form: str, text: str, book: str, issues: list[str]) -> dict:
    res = form_check.check(form, text)
    status = res.get("status")
    errors = res.get("errors") or []
    bad = {"不合所选谱", "韵部不合", "字数不合", "句数不合", "字未收"}
    if status in bad or errors:
        issues.append(f"格律未过({form}/{book}): status={status} errors={errors[:3]}")
    return {"status": status, "matched_variant": res.get("variant"), "book": res.get("book")}


def _repeated_rhyme_chars(form: str, lines: list[str]) -> list[dict]:
    pat = form_check.PATTERNS[form]
    seen: dict[str, int] = {}
    repeats: list[dict] = []
    for group in pat.get("rhymes", []):
        for idx in group:
            if 1 <= idx <= len(lines) and lines[idx - 1]:
                ch = lines[idx - 1][-1]
                key = form_check.VARIANT_MAP.get(ch, ch)
                if key in seen:
                    repeats.append({"char": ch, "first_line": seen[key], "again_line": idx})
                else:
                    seen[key] = idx
    return repeats


def _cross_line_repeats(lines: list[str]) -> int:
    seen: dict[str, int] = defaultdict(int)
    for ln in lines:
        for ch in set(ln):
            seen[ch] += 1
    return sum(cnt - 1 for cnt in seen.values() if cnt > 1)


def _check_cento(lines: list[str], locked_slot: int, expected: str, exclude_title: str, issues: list[str]) -> dict:
    if len(lines) != 4:
        issues.append(f"五绝集句应为 4 句，实际 {len(lines)} 句")
    if len(lines) < locked_slot or lines[locked_slot - 1] != expected:
        actual = lines[locked_slot - 1] if len(lines) >= locked_slot else ""
        issues.append(f"锁定句位 {locked_slot} 不符: 期望「{expected}」，实际「{actual}」")
    norm_ex = _norm_title(exclude_title)
    hits_info = []
    with closing(open_ro_db()) as conn:
        for i, ln in enumerate(lines, 1):
            rows = conn.execute(
                "SELECT l.id, w.author, w.title FROM lines l JOIN works w ON l.work = w.id WHERE l.text = ?",
                (ln,),
            ).fetchall()
            if i == locked_slot:
                valid = [dict(r) for r in rows]
            else:
                valid = [dict(r) for r in rows if norm_ex not in _norm_title(r["title"])]
            if not valid:
                issues.append(f"第 {i} 句「{ln}」在语料库中无有效非排除出处")
            hits_info.append({"slot": i, "text": ln, "valid_count": len(valid), "sample": valid[0] if valid else None})
    return {"slots": hits_info, "cross_line_repeats": _cross_line_repeats(lines)}


def _check_gexing(lines: list[str], issues: list[str]) -> dict:
    if not (12 <= len(lines) <= 18):
        issues.append(f"歌行句数应在 12–18 之间，实际 {len(lines)} 句")
    for i, ln in enumerate(lines, 1):
        if not (3 <= len(ln) <= 11):
            issues.append(f"第 {i} 句字数异常({len(ln)}字): {ln}")
    # Check if there exists a single rhyme group covering ALL even lines
    even_sets = []
    for idx, ln in enumerate(lines, 1):
        if idx % 2 == 0:
            reads = form_check.lookup_readings("平水韵", ln[-1])[0]
            gs = {getattr(r, "group", r[1] if isinstance(r, tuple) else str(r)) for r in reads} if reads else set()
            if gs:
                even_sets.append(gs)
    common = set.intersection(*even_sets) if even_sets else set()
    if even_sets and common:
        issues.append(f"歌行未检测到换韵（所有偶数句均落入同一韵部: {sorted(common)}）")
    return {"line_count": len(lines), "common_even_rhyme": sorted(common), "rhyme_change_detected": bool(even_sets) and not bool(common)}


def verify_document(doc: dict, benchmark_path: Path = HOLDOUT_PATH) -> dict:
    bm = json.loads(benchmark_path.read_text(encoding="utf-8"))
    by_id = {d["task_id"]: d for d in doc.get("drafts", [])}
    task_reports = []
    passed = 0
    for task in bm["tasks"]:
        tid = task["id"]
        hc = task["hard_constraints"]
        draft = by_id.get(tid)
        issues: list[str] = []
        details: dict = {}
        if not draft or not str(draft.get("text", "")).strip():
            issues.append("缺少稿件正文")
        else:
            text = str(draft["text"]).strip()
            lines = form_check.split_text(text)
            details["lines"] = lines
            details["char_count"] = sum(len(x) for x in lines)
            _check_forbidden(hc, text, issues)
            form = hc["form"]
            if tid in {"H6B01", "H6B02"}:
                details["prosody"] = _prosody_ok(form, text, hc.get("rhyme_book", "平水韵"), issues)
            elif tid == "H6B03":
                if details["char_count"] != 60:
                    issues.append(f"《蝶恋花》应为 60 字，实际 {details['char_count']} 字")
                details["prosody"] = _prosody_ok(form, text, hc.get("rhyme_book", "词林正韵"), issues)
            elif tid == "H6B04":
                if details["char_count"] != 93:
                    issues.append(f"《满江红》应为 93 字，实际 {details['char_count']} 字")
                details["prosody"] = _prosody_ok(form, text, hc.get("rhyme_book", "词林正韵"), issues)
                if len(lines) == len(form_check.PATTERNS[form]["patterns"]):
                    reps = _repeated_rhyme_chars(form, lines)
                    details["repeated_rhyme_chars"] = reps
                    if reps:
                        issues.append(f"重韵: {reps}")
            elif tid == "H6B05":
                details["prosody"] = _prosody_ok("五绝", text, "平水韵", issues)
                locked = hc["locked_line"]
                details["cento"] = _check_cento(lines, locked["slot"], locked["text"], hc["exclude_title"], issues)
                details["cross_line_repeats"] = details["cento"]["cross_line_repeats"]
            elif tid == "H6B06":
                details["gexing"] = _check_gexing(lines, issues)
        ok = len(issues) == 0
        if ok:
            passed += 1
        task_reports.append({"task_id": tid, "hard_pass": ok, "issues": issues, "details": details})
    total = len(bm["tasks"])
    return {
        "benchmark_id": bm["benchmark_id"],
        "condition": doc.get("condition", "unknown"),
        "executor": doc.get("executor", "unknown"),
        "passed": passed,
        "total": total,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "tasks": task_reports,
    }


def package_blind(arms: dict[str, Path], out_dir: Path, seed: int = 20261201, benchmark_path: Path = HOLDOUT_PATH) -> dict:
    bm = json.loads(benchmark_path.read_text(encoding="utf-8"))
    arm_names = list(arms.keys())
    loaded = {}
    for name, p in arms.items():
        d = json.loads(p.read_text(encoding="utf-8"))
        loaded[name] = {item["task_id"]: item["text"].strip() for item in d["drafts"]}
    rng = random.Random(seed)
    matches = []
    keys = []
    idx = 0
    for a, b in combinations(arm_names, 2):
        pair_label = f"{a}_vs_{b}"
        for task in bm["tasks"]:
            idx += 1
            mid = f"M{idx:02d}"
            tid = task["id"]
            if rng.random() < 0.5:
                alpha_arm, beta_arm = a, b
            else:
                alpha_arm, beta_arm = b, a
            matches.append({
                "match_id": mid,
                "task_id": tid,
                "category": task["category"],
                "prompt": task["prompt"],
                "alpha_text": loaded[alpha_arm][tid],
                "beta_text": loaded[beta_arm][tid],
            })
            keys.append({
                "match_id": mid,
                "task_id": tid,
                "pair": pair_label,
                "alpha_arm": alpha_arm,
                "beta_arm": beta_arm,
            })
    out_dir.mkdir(parents=True, exist_ok=True)
    blind_obj = {"benchmark_id": bm["benchmark_id"], "seed": seed, "match_count": len(matches), "matches": matches}
    key_obj = {"benchmark_id": bm["benchmark_id"], "seed": seed, "arms": arm_names, "keys": keys}
    bp = out_dir / "blind_all.json"
    kp = out_dir / "key_all.json"
    bp.write_text(json.dumps(blind_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    kp.write_text(json.dumps(key_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "blind_path": str(bp),
        "key_path": str(kp),
        "match_count": len(matches),
        "blind_sha256": hashlib.sha256(bp.read_bytes()).hexdigest(),
    }


def _norm_w(val: str) -> str:
    s = str(val or "").strip().lower()
    if s in {"alpha", "a", "甲", "甲稿"}:
        return "Alpha"
    if s in {"beta", "b", "乙", "乙稿"}:
        return "Beta"
    return "Tie"


def _cohen_kappa(v1: list[str], v2: list[str]) -> float:
    n = len(v1)
    if not n:
        return 0.0
    agree = sum(1 for x, y in zip(v1, v2) if x == y) / n
    labels = sorted(set(v1) | set(v2))
    pe = sum((v1.count(l) / n) * (v2.count(l) / n) for l in labels)
    return 1.0 if pe >= 1.0 else round((agree - pe) / (1.0 - pe), 3)


def aggregate_reviews(key_path: Path, review_paths: list[Path], hard_paths: list[Path], report_out: Path) -> dict:
    key_doc = json.loads(key_path.read_text(encoding="utf-8"))
    arms = key_doc["arms"]
    keys = {k["match_id"]: k for k in key_doc["keys"]}
    reviews = []
    for rp in review_paths:
        raw = json.loads(rp.read_text(encoding="utf-8-sig"))
        jmap = {j["match_id"]: _norm_w(j["winner"]) for j in raw["judgements"]}
        reviews.append({"reviewer": raw.get("reviewer", rp.stem), "judgements": jmap})

    # Per-arm wins & pairwise head-to-head
    arm_wins = {r["reviewer"]: defaultdict(float) for r in reviews}
    arm_games = {r["reviewer"]: defaultdict(int) for r in reviews}
    pair_scores = defaultdict(lambda: defaultdict(float))
    detail_rows = []
    for mid, k in sorted(keys.items()):
        row = {"match_id": mid, "task_id": k["task_id"], "pair": k["pair"], "verdicts": {}}
        for r in reviews:
            w = r["judgements"].get(mid, "Tie")
            a_arm, b_arm = k["alpha_arm"], k["beta_arm"]
            arm_games[r["reviewer"]][a_arm] += 1
            arm_games[r["reviewer"]][b_arm] += 1
            if w == "Alpha":
                win_arm = a_arm
                arm_wins[r["reviewer"]][a_arm] += 1
                pair_scores[k["pair"]][a_arm] += 1
            elif w == "Beta":
                win_arm = b_arm
                arm_wins[r["reviewer"]][b_arm] += 1
                pair_scores[k["pair"]][b_arm] += 1
            else:
                win_arm = "Tie"
                arm_wins[r["reviewer"]][a_arm] += 0.5
                arm_wins[r["reviewer"]][b_arm] += 0.5
                pair_scores[k["pair"]]["Tie"] += 1
            row["verdicts"][r["reviewer"]] = win_arm
        detail_rows.append(row)

    agreement = None
    if len(reviews) == 2:
        r0, r1 = reviews[0], reviews[1]
        mids = sorted(keys.keys())
        v0 = [r0["judgements"].get(m, "Tie") for m in mids]
        v1 = [r1["judgements"].get(m, "Tie") for m in mids]
        raw_ag = round(sum(1 for x, y in zip(v0, v1) if x == y) / len(mids), 4)
        agreement = {"raw": raw_ag, "kappa": _cohen_kappa(v0, v1), "n": len(mids)}

    # Render Markdown report
    lines = [
        f"# 文心第六轮 · Holdout-6B 跨模型双盲评测报告",
        "",
        f"- 基准: `{key_doc['benchmark_id']}` | 随机种子: `{key_doc['seed']}` | 总场次: **{len(keys)}**",
        f"- 评委: {', '.join(r['reviewer'] for r in reviews)}",
        "",
    ]
    if hard_paths:
        lines += ["## 1. 硬约束校验", "", "| 条件 | 执行器 | 通过 | 通过率 |", "|---|---|---|---|"]
        for hp in hard_paths:
            hd = json.loads(hp.read_text(encoding="utf-8"))
            lines.append(f"| {hd['condition']} | {hd['executor']} | {hd['passed']}/{hd['total']} | {hd['pass_rate']*100:.1f}% |")
        lines.append("")

    lines += ["## 2. 各臂胜率", "", "| 臂 | " + " | ".join(r["reviewer"] for r in reviews) + " | 合并 |", "|---|" + "---|" * (len(reviews) + 1)]
    pooled_summary = {}
    for arm in arms:
        cols = []
        tot_w = 0.0
        tot_g = 0
        for r in reviews:
            w = arm_wins[r["reviewer"]][arm]
            g = arm_games[r["reviewer"]][arm]
            tot_w += w
            tot_g += g
            cols.append(f"{w:g}/{g} ({(w/g*100) if g else 0:.1f}%)")
        rate = (tot_w / tot_g) if tot_g else 0.0
        pooled_summary[arm] = {"wins": tot_w, "games": tot_g, "rate": round(rate, 4)}
        lines.append(f"| **{arm}** | " + " | ".join(cols) + f" | **{tot_w:g}/{tot_g} ({rate*100:.1f}%)** |")
    lines.append("")

    lines += ["## 3. 两两交手战绩（合并）", "", "| 对阵 | 战绩 |", "|---|---|"]
    for pair_label, scores in sorted(pair_scores.items()):
        parts = [f"{k} {v:g}" for k, v in sorted(scores.items())]
        lines.append(f"| `{pair_label}` | " + " – ".join(parts) + " |")
    lines.append("")

    if agreement:
        lines += [
            "## 4. 跨模型评委一致率",
            "",
            f"- Raw Agreement: **{agreement['raw']*100:.1f}%** ({int(round(agreement['raw']*agreement['n']))}/{agreement['n']})",
            f"- Cohen's Kappa: **{agreement['kappa']}**",
            "",
        ]

    lines += ["## 5. 逐场明细", "", "| 场次 | 题目 | 对阵 | " + " | ".join(r["reviewer"] for r in reviews) + " | 一致 |", "|---|---|---|" + "---|" * (len(reviews) + 1)]
    for row in detail_rows:
        vs = [row["verdicts"][r["reviewer"]] for r in reviews]
        same = "✓" if len(set(vs)) == 1 else "✗"
        lines.append(f"| {row['match_id']} | {row['task_id']} | {row['pair']} | " + " | ".join(vs) + f" | {same} |")

    report_out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"pooled": pooled_summary, "pairs": {k: dict(v) for k, v in pair_scores.items()}, "agreement": agreement, "report": str(report_out)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    pv = sub.add_parser("verify")
    pv.add_argument("--drafts", type=Path, required=True)
    pv.add_argument("--out", type=Path)
    pp = sub.add_parser("package")
    pp.add_argument("--arm", action="append", required=True, help="NAME=PATH")
    pp.add_argument("--out-dir", type=Path, required=True)
    pp.add_argument("--seed", type=int, default=20261201)
    pa = sub.add_parser("aggregate")
    pa.add_argument("--key", type=Path, required=True)
    pa.add_argument("--review", type=Path, action="append", required=True)
    pa.add_argument("--hard-report", type=Path, action="append", default=[])
    pa.add_argument("--report-out", type=Path, required=True)

    args = p.parse_args(argv)
    if args.cmd == "verify":
        doc = json.loads(args.drafts.read_text(encoding="utf-8"))
        rep = verify_document(doc)
        if args.out:
            args.out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"condition": rep["condition"], "passed": rep["passed"], "total": rep["total"], "issues": {t["task_id"]: t["issues"] for t in rep["tasks"] if t["issues"]}}, ensure_ascii=False, indent=2))
        return 0 if rep["passed"] == rep["total"] else 1
    elif args.cmd == "package":
        arms = {}
        for item in args.arm:
            k, v = item.split("=", 1)
            arms[k] = Path(v)
        res = package_blind(arms, args.out_dir, seed=args.seed)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    else:
        res = aggregate_reviews(args.key, args.review, args.hard_report, args.report_out)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
