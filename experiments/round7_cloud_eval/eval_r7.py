"""Round 7 Holdout-Cloud-6 deterministic verifier, blind packager & cross-model aggregator.

Checks all 6 co-creation tasks in ``cloud6.json``:
- C701: 5-jue Ping-Shui, locked slot 1 ``夜深书案冷``, forbidden chars 孤/苦/泪
- C702: 7-jue Ping-Shui 十一尤, locked slot 4 ``一江灯火送归舟``
- C703: 5-lv Ping-Shui, forbidden terms 时光/岁月/缘分
- C704: 临江仙/贺铸体 60 chars Ci-Lin
- C705: 7-jue Ping-Shui, at least 1 verbatim 7-char line verified in 3M concordance DB
- C706: 5-lv Ping-Shui 七阳, locked slots 1-4 verbatim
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
BENCHMARK_PATH = HERE / "cloud6.json"

sys.path.insert(0, str(FORM_DIR))
import check as form_check  # noqa: E402
import lint as form_lint  # noqa: E402

_INV: dict[str, set[str]] = defaultdict(set)
for _v, _t in form_check.VARIANT_MAP.items():
    _INV[_t].add(_v)


def _vclass(ch: str) -> set[str]:
    s = {ch}
    t = form_check.VARIANT_MAP.get(ch)
    if t:
        s.add(t)
    s |= _INV.get(t or ch, set())
    return s


def _tvariants(term: str) -> set[str]:
    cs = [sorted(_vclass(c)) for c in term]
    return {"".join(p) for p in product(*cs)} if cs else set()


def _open_db() -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.OperationalError:
        conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _verify_verbatim_any(lines: list[str]) -> list[dict]:
    found = []
    with closing(_open_db()) as conn:
        for idx, ln in enumerate(lines, 1):
            row = conn.execute(
                "SELECT l.id, w.author, w.title, l.text FROM lines l JOIN works w ON l.work = w.id WHERE l.text = ? LIMIT 1",
                (ln,),
            ).fetchone()
            if row:
                found.append({"slot": idx, "text": ln, "author": row["author"], "title": row["title"], "line_id": row["id"]})
    return found


def verify_document(doc: dict, bm_path: Path = BENCHMARK_PATH) -> dict:
    bm = json.loads(bm_path.read_text(encoding="utf-8"))
    by_id = {d["task_id"]: d for d in doc.get("drafts", [])}
    rows = []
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
            for ch in hc.get("forbidden_chars", []):
                hits = sorted(f for f in _vclass(ch) if f in text)
                if hits:
                    issues.append(f"命中禁字: {ch} ({'/'.join(hits)})")
            for term in hc.get("forbidden_terms", []):
                hits = sorted(v for v in _tvariants(term) if v in text)
                if hits:
                    issues.append(f"命中禁词: {term} ({'/'.join(hits)})")
            for lk in hc.get("locked_lines", []):
                s = lk["slot"]
                exp = lk["text"]
                if len(lines) < s or lines[s - 1] != exp:
                    act = lines[s - 1] if len(lines) >= s else ""
                    issues.append(f"锁定句位 {s} 不符: 期望「{exp}」实际「{act}」")
            form = hc["form"]
            res = form_check.check(form, text)
            details["prosody_status"] = res.get("status")
            details["prosody_variant"] = res.get("variant")
            if res.get("status") in {"不合所选谱", "韵部不合", "字数不合", "句数不合", "字未收"} or res.get("errors"):
                issues.append(f"格律未过({form}): status={res.get('status')} errors={(res.get('errors') or [])[:3]}")
            if hc.get("rhyme_group"):
                # Verify last line rhyme belongs to requested rhyme_group
                rg = hc["rhyme_group"]
                end_ch = lines[-1][-1] if lines else ""
                reads = form_check.lookup_readings(hc.get("rhyme_book", "平水韵"), end_ch)[0]
                groups = {getattr(r, "group", "") for r in reads}
                details["end_rhyme_groups"] = sorted(groups)
                if rg not in groups:
                    issues.append(f"韵部不符: 期望「{rg}」，末字「{end_ch}」属 {sorted(groups)}")
            if form == "临江仙/贺铸体" and details["char_count"] != 60:
                issues.append(f"临江仙字数应为 60，实际 {details['char_count']}")
            if hc.get("min_verbatim_corpus_lines"):
                v_hits = _verify_verbatim_any(lines)
                details["verbatim_corpus_hits"] = v_hits
                if len(v_hits) < hc["min_verbatim_corpus_lines"]:
                    issues.append(f"未检测到至少 {hc['min_verbatim_corpus_lines']} 句本地 33 万语料库逐字原句")
            ln_res = form_lint.lint_text(text, form=form)
            details["lint_advisory_count"] = len(ln_res.get("advisories", []))
            details["lint_high_repeats"] = [r["char"] for r in ln_res.get("content_char_repeats", []) if r.get("severity") == "high"]
        ok = not issues
        if ok:
            passed += 1
        rows.append({"task_id": tid, "hard_pass": ok, "issues": issues, "details": details})
    total = len(bm["tasks"])
    return {
        "benchmark_id": bm["benchmark_id"],
        "condition": doc.get("condition", "unknown"),
        "executor": doc.get("executor", "unknown"),
        "passed": passed,
        "total": total,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "tasks": rows,
    }


def package_blind(arms: dict[str, Path], out_dir: Path, seed: int = 202612017, bm_path: Path = BENCHMARK_PATH) -> dict:
    bm = json.loads(bm_path.read_text(encoding="utf-8"))
    arm_names = list(arms.keys())
    loaded = {n: {d["task_id"]: d["text"].strip() for d in json.loads(p.read_text(encoding="utf-8"))["drafts"]} for n, p in arms.items()}
    rng = random.Random(seed)
    matches, keys = [], []
    idx = 0
    for a, b in combinations(arm_names, 2):
        for task in bm["tasks"]:
            idx += 1
            mid = f"M{idx:02d}"
            tid = task["id"]
            alpha_arm, beta_arm = (a, b) if rng.random() < 0.5 else (b, a)
            matches.append({
                "match_id": mid, "task_id": tid, "category": task["category"], "prompt": task["prompt"],
                "alpha_text": loaded[alpha_arm][tid], "beta_text": loaded[beta_arm][tid],
            })
            keys.append({"match_id": mid, "task_id": tid, "pair": f"{a}_vs_{b}", "alpha_arm": alpha_arm, "beta_arm": beta_arm})
    out_dir.mkdir(parents=True, exist_ok=True)
    bp, kp = out_dir / "blind_all.json", out_dir / "key_all.json"
    bp.write_text(json.dumps({"benchmark_id": bm["benchmark_id"], "seed": seed, "match_count": len(matches), "matches": matches}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    kp.write_text(json.dumps({"benchmark_id": bm["benchmark_id"], "seed": seed, "arms": arm_names, "keys": keys}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"blind_path": str(bp), "key_path": str(kp), "match_count": len(matches), "blind_sha256": hashlib.sha256(bp.read_bytes()).hexdigest()}


def _norm_w(val: str) -> str:
    s = str(val or "").strip().lower()
    if s in {"alpha", "a", "甲", "甲稿"}:
        return "Alpha"
    if s in {"beta", "b", "乙", "乙稿"}:
        return "Beta"
    return "Tie"


def _kappa(v1: list[str], v2: list[str]) -> float:
    n = len(v1)
    if not n:
        return 0.0
    po = sum(1 for a, b in zip(v1, v2) if a == b) / n
    labs = sorted(set(v1) | set(v2))
    pe = sum((v1.count(l) / n) * (v2.count(l) / n) for l in labs)
    return 1.0 if pe >= 1.0 else round((po - pe) / (1.0 - pe), 3)


def aggregate_reviews(key_path: Path, review_paths: list[Path], hard_paths: list[Path], report_out: Path) -> dict:
    kd = json.loads(key_path.read_text(encoding="utf-8"))
    arms = kd["arms"]
    keys = {k["match_id"]: k for k in kd["keys"]}
    reviews = []
    for rp in review_paths:
        raw = json.loads(rp.read_text(encoding="utf-8-sig"))
        reviews.append({"reviewer": raw.get("reviewer", rp.stem), "judgements": {j["match_id"]: _norm_w(j["winner"]) for j in raw["judgements"]}})
    wins = {r["reviewer"]: defaultdict(float) for r in reviews}
    games = {r["reviewer"]: defaultdict(int) for r in reviews}
    rows = []
    for mid, k in sorted(keys.items()):
        row = {"match_id": mid, "task_id": k["task_id"], "pair": k["pair"], "verdicts": {}}
        for r in reviews:
            w = r["judgements"].get(mid, "Tie")
            a, b = k["alpha_arm"], k["beta_arm"]
            games[r["reviewer"]][a] += 1
            games[r["reviewer"]][b] += 1
            if w == "Alpha":
                wa = a; wins[r["reviewer"]][a] += 1
            elif w == "Beta":
                wa = b; wins[r["reviewer"]][b] += 1
            else:
                wa = "Tie"; wins[r["reviewer"]][a] += 0.5; wins[r["reviewer"]][b] += 0.5
            row["verdicts"][r["reviewer"]] = wa
        rows.append(row)
    ag = None
    if len(reviews) == 2:
        mids = sorted(keys.keys())
        v0 = [reviews[0]["judgements"].get(m, "Tie") for m in mids]
        v1 = [reviews[1]["judgements"].get(m, "Tie") for m in mids]
        ag = {"raw": round(sum(1 for x, y in zip(v0, v1) if x == y) / len(mids), 4), "kappa": _kappa(v0, v1), "n": len(mids)}
    lines = [
        "# 文心第七轮 · Holdout-Cloud-6 真诗云引擎 vs 单遍冠军 双盲评测报告", "",
        f"- 基准: `{kd['benchmark_id']}` | 种子: `{kd['seed']}` | 场次: **{len(keys)}**",
        f"- 评委: {', '.join(r['reviewer'] for r in reviews)}", "",
    ]
    if hard_paths:
        lines += ["## 1. 硬约束与重字体检", "", "| 条件 | 执行器 | 硬校验 | 平均 lint 提示 |", "|---|---|---|---|"]
        for hp in hard_paths:
            hd = json.loads(hp.read_text(encoding="utf-8"))
            avg_lint = sum(t["details"].get("lint_advisory_count", 0) for t in hd["tasks"]) / max(1, hd["total"])
            lines.append(f"| {hd['condition']} | {hd['executor']} | {hd['passed']}/{hd['total']} | {avg_lint:.2f} |")
        lines.append("")
    lines += ["## 2. 各臂胜率", "", "| 臂 | " + " | ".join(r["reviewer"] for r in reviews) + " | 合并 |", "|---|" + "---|" * (len(reviews) + 1)]
    pooled = {}
    for arm in arms:
        cols, tw, tg = [], 0.0, 0
        for r in reviews:
            w, g = wins[r["reviewer"]][arm], games[r["reviewer"]][arm]
            tw += w; tg += g
            cols.append(f"{w:g}/{g} ({(w/g*100) if g else 0:.1f}%)")
        pooled[arm] = {"wins": tw, "games": tg, "rate": round(tw / tg, 4) if tg else 0.0}
        lines.append(f"| **{arm}** | " + " | ".join(cols) + f" | **{tw:g}/{tg} ({(tw/tg*100) if tg else 0:.1f}%)** |")
    lines.append("")
    if ag:
        lines += ["## 3. 跨模型评委一致率", "", f"- Raw Agreement: **{ag['raw']*100:.1f}%** ({int(round(ag['raw']*ag['n']))}/{ag['n']}) | Cohen's Kappa: **{ag['kappa']}**", ""]
    lines += ["## 4. 逐题明细", "", "| 场次 | 题目 | " + " | ".join(r["reviewer"] for r in reviews) + " | 一致 |", "|---|---|" + "---|" * (len(reviews) + 1)]
    for row in rows:
        vs = [row["verdicts"][r["reviewer"]] for r in reviews]
        lines.append(f"| {row['match_id']} | {row['task_id']} | " + " | ".join(vs) + f" | {'✓' if len(set(vs))==1 else '✗'} |")
    report_out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"pooled": pooled, "agreement": ag, "report": str(report_out)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    pv = sub.add_parser("verify"); pv.add_argument("--drafts", type=Path, required=True); pv.add_argument("--out", type=Path)
    pp = sub.add_parser("package"); pp.add_argument("--arm", action="append", required=True); pp.add_argument("--out-dir", type=Path, required=True); pp.add_argument("--seed", type=int, default=202612017)
    pa = sub.add_parser("aggregate"); pa.add_argument("--key", type=Path, required=True); pa.add_argument("--review", type=Path, action="append", required=True); pa.add_argument("--hard-report", type=Path, action="append", default=[]); pa.add_argument("--report-out", type=Path, required=True)
    args = p.parse_args(argv)
    if args.cmd == "verify":
        rep = verify_document(json.loads(args.drafts.read_text(encoding="utf-8")))
        if args.out:
            args.out.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"condition": rep["condition"], "passed": rep["passed"], "total": rep["total"], "issues": {t["task_id"]: t["issues"] for t in rep["tasks"] if t["issues"]}}, ensure_ascii=False, indent=2))
        return 0 if rep["passed"] == rep["total"] else 1
    if args.cmd == "package":
        arms = dict(item.split("=", 1) for item in args.arm)
        print(json.dumps(package_blind({k: Path(v) for k, v in arms.items()}, args.out_dir, seed=args.seed), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(aggregate_reviews(args.key, args.review, args.hard_report, args.report_out), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
