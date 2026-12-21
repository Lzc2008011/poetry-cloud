"""Deterministic hard-constraint verifier for Round 4 open poetry benchmark."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "form"))
import check as form_check


def open_ro_db(path: Path) -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.OperationalError:
        conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def verify_cento_lines(lines: list[str], exclude_title: str | None = None) -> list[dict]:
    db_path = ROOT / "concordance" / "concordance.sqlite3"
    reports = []
    with closing(open_ro_db(db_path)) as db:
        for idx, line in enumerate(lines, 1):
            rows = db.execute(
                """
                SELECT l.id AS line_id, l.text, w.id AS work_id, w.dynasty, w.genre,
                       w.author, w.title, w.fingerprint
                FROM lines l JOIN works w ON l.work = w.id
                WHERE l.text = ?
                LIMIT 20
                """,
                (line,),
            ).fetchall()
            matches = [dict(r) for r in rows]
            filtered = [
                m for m in matches
                if not (exclude_title and exclude_title in m["title"])
            ]
            reports.append({
                "slot": idx,
                "line": line,
                "exact_corpus_hits": len(matches),
                "non_excluded_hits": len(filtered),
                "sample_sources": matches[:3],
            })
    return reports


def verify_entry(task: dict, poem_text: str, readings: dict | None = None) -> dict:
    hc = task.get("hard_constraints", {})
    form_name = hc.get("form")
    supported_forms = {"五绝", "七绝", "五律", "七律"} | set(form_check.PATTERNS.keys())
    is_compound_prose = bool(hc.get("deliverables")) or "两首" in str(form_name) or "长调" in str(form_name) or "歌行" in str(form_name)

    lines = []
    if form_name in supported_forms and not is_compound_prose:
        lines = form_check.split_text(poem_text)
        full_text = "".join(lines)
    else:
        full_text = poem_text
    issues = []

    # 1. Forbidden chars / terms
    for ch in hc.get("forbidden_chars", []):
        if ch in full_text:
            issues.append(f"命中禁字: {ch}")
    for term in hc.get("forbidden_terms", []):
        if term in full_text:
            issues.append(f"命中禁词: {term}")

    # Special check for OE12 dual-direction poems (check direction 1 forbidden chars if separated)
    d1_forbid = hc.get("direction1_forbidden_chars", [])
    if d1_forbid and "路向二" in poem_text:
        d1_part = poem_text.split("路向二", 1)[0]
        # Strip header label like "路向一（克制留白型）" so prompt label itself isn't falsely flagged
        d1_lines = [ln for ln in d1_part.splitlines() if "路向" not in ln and "禁" not in ln]
        d1_body = "\n".join(d1_lines)
        for ch in d1_forbid:
            if ch in d1_body:
                issues.append(f"路向一命中禁字: {ch}")

    # 2. Locked line check
    locked = hc.get("locked_line")
    if locked:
        slot = locked.get("slot")
        expected = locked.get("text")
        if slot and (slot > len(lines) or lines[slot - 1] != expected):
            issues.append(f"锁定句位 {slot} 不符: 期望「{expected}」，实际「{lines[slot-1] if slot <= len(lines) else ''}」")

    # 3. Prosody check if supported by form/check.py
    prosody = None
    if form_name in supported_forms and not is_compound_prose:
        prosody = form_check.check(form_name, poem_text, readings or {})
        if prosody["status"] == "不合所选谱":
            issues.append(f"格律不合: {prosody['candidates'][0]['errors'][:3]}")

    # 4. Cento corpus verification
    cento_report = None
    if hc.get("verbatim_corpus_only"):
        exclude_title = "楓橋夜泊" if hc.get("exclude_same_source_poem_for_other_slots") else None
        cento_report = verify_cento_lines(lines, exclude_title=exclude_title)
        locked_slot = (locked or {}).get("slot")
        for item in cento_report:
            if item["exact_corpus_hits"] == 0:
                issues.append(f"第{item['slot']}句「{item['line']}」未在33万语料库中检出逐字原文")
            elif exclude_title and item["slot"] != locked_slot and item["non_excluded_hits"] == 0:
                issues.append(f"第{item['slot']}句「{item['line']}」仅出自被排除的原篇《{exclude_title}》")

    return {
        "task_id": task["id"],
        "line_count": len(lines),
        "lines": lines,
        "hard_pass": len(issues) == 0,
        "issues": issues,
        "prosody_status": prosody["status"] if prosody else "未自动校验(非定格或需手工复核)",
        "prosody_top": prosody["candidates"][0] if prosody else None,
        "cento_report": cento_report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", default=str(Path(__file__).with_name("benchmark.json")))
    parser.add_argument("--task", required=True, help="Task ID, e.g. OE01")
    parser.add_argument("--poem-file", required=True, help="UTF-8 text file of poem body")
    parser.add_argument("--readings", help="Optional JSON manual readings override")
    args = parser.parse_args()

    bench = json.loads(Path(args.benchmark).read_text(encoding="utf-8"))
    tasks = {t["id"]: t for t in bench["tasks"]}
    if args.task not in tasks:
        raise SystemExit(f"Unknown task: {args.task}")
    poem = Path(args.poem_file).read_text(encoding="utf-8")
    readings = json.loads(Path(args.readings).read_text(encoding="utf-8")) if args.readings else None
    report = verify_entry(tasks[args.task], poem, readings)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["hard_pass"] else 1)


if __name__ == "__main__":
    main()
