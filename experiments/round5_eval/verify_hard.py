"""Deterministic hard-constraint verifier for the Wenxin Round 5 Holdout-8.

Input is a condition manuscript JSON such as::

    {"condition": "...", "executor": "...",
     "drafts": [{"task_id": "HO01", "text": "..."}, ...]}

Every task is checked against its frozen ``hard_constraints`` in
``holdout8.json``.  The verifier never edits the frozen holdout file and uses
only the Python standard library plus the repository's ``form/check.py`` and
the local 330k-poem concordance database.

Run::

    python -X utf8 verify_hard.py --drafts drafts.json [--out report.json]
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
from itertools import product
import json
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FORM_DIR = ROOT / "form"
DB_PATH = ROOT / "concordance" / "concordance.sqlite3"
HOLDOUT_PATH = HERE / "holdout8.json"

sys.path.insert(0, str(FORM_DIR))
import check as form_check  # noqa: E402


# ---------------------------------------------------------------------------
# Orthographic helpers (traditional / variant sync)
# ---------------------------------------------------------------------------

_INVERSE_VARIANTS: dict[str, set[str]] = defaultdict(set)
for _variant, _target in form_check.VARIANT_MAP.items():
    _INVERSE_VARIANTS[_target].add(_variant)


def variant_class(char: str) -> set[str]:
    """All orthographic forms of ``char`` that should be treated as equivalent."""
    forms = {char}
    target = form_check.VARIANT_MAP.get(char)
    if target:
        forms.add(target)
    forms |= _INVERSE_VARIANTS.get(target or char, set())
    return forms


def term_variants(term: str) -> set[str]:
    """Cartesian product of per-character variant classes for a forbidden term."""
    classes = [sorted(variant_class(ch)) for ch in term]
    if not classes:
        return set()
    # Terms in this benchmark are 2-4 characters; the product stays tiny.
    return {"".join(combo) for combo in product(*classes)}


# ---------------------------------------------------------------------------
# Corpus helpers
# ---------------------------------------------------------------------------

def open_ro_db(path: Path = DB_PATH) -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.OperationalError:
        conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def verify_cento_lines(
    lines: list[str],
    exclude_title: str | None = None,
    locked_slot: int | None = None,
) -> list[dict]:
    """Check each line verbatim against the concordance, honouring slot exclusion.

    ``locked_slot`` is reported for context but the excluded title never
    disqualifies that slot (it *is* the locked source line).
    """
    reports: list[dict] = []
    with closing(open_ro_db()) as db:
        for idx, line in enumerate(lines, 1):
            rows = db.execute(
                """
                SELECT l.id AS line_id, l.text, w.id AS work_id, w.dynasty,
                       w.genre, w.author, w.title
                FROM lines l JOIN works w ON l.work = w.id
                WHERE l.text = ?
                LIMIT 20
                """,
                (line,),
            ).fetchall()
            matches = [dict(row) for row in rows]
            filtered = [
                m for m in matches
                if not (exclude_title and exclude_title in m["title"])
            ]
            reports.append(
                {
                    "slot": idx,
                    "line": line,
                    "exact_corpus_hits": len(matches),
                    "non_excluded_hits": len(filtered),
                    "sample_sources": matches[:3],
                    "is_locked_slot": idx == locked_slot,
                }
            )
    return reports


# ---------------------------------------------------------------------------
# Local analyses
# ---------------------------------------------------------------------------

def cross_line_repeats(lines: list[str]) -> dict:
    """Count characters that reappear across different lines of a poem."""
    occurrences: dict[str, int] = defaultdict(int)
    line_numbers: dict[str, set[int]] = defaultdict(set)
    for number, line in enumerate(lines, 1):
        for char in line:
            occurrences[char] += 1
            line_numbers[char].add(number)
    repeated = {
        char: sorted(numbers)
        for char, numbers in line_numbers.items()
        if len(numbers) >= 2
    }
    total = sum(occurrences[char] for char in repeated)
    return {
        "cross_line_repeats": total,
        "repeated_chars": repeated,
        "distinct_repeated_chars": len(repeated),
    }


def line_rhyme_groups(line: str) -> set[str]:
    """Rhyme groups available for the final character, 平水韵 first, then 词林."""
    if not line:
        return set()
    char = line[-1]
    groups = {
        f"平水韵:{reading.group}"
        for reading in form_check.lookup_readings("平水韵", char)[0]
    }
    if not groups:
        groups = {
            f"词林正韵:{reading.group}"
            for reading in form_check.lookup_readings("词林正韵", char)[0]
        }
    return groups


def rhyme_change_report(lines: list[str]) -> dict:
    """Return distinct rhyme groups and the number of actual changes."""
    per_line = [line_rhyme_groups(line) for line in lines]
    distinct: set[str] = set()
    for groups in per_line:
        distinct |= groups
    changes = 0
    previous: set[str] | None = None
    for groups in per_line:
        if not groups:
            continue
        if previous is not None and previous.isdisjoint(groups):
            changes += 1
        previous = groups
    return {
        "per_line_groups": [sorted(groups) for groups in per_line],
        "distinct_groups": sorted(distinct),
        "distinct_group_count": len(distinct),
        "rhyme_changes": changes,
    }


def _rhyme_chars(form: str, lines: list[str]) -> list[dict]:
    recipe = form_check.PATTERNS[form]
    out = []
    for group in recipe["rhymes"]:
        for row in group:
            if 1 <= row <= len(lines):
                out.append({"line": row, "char": lines[row - 1][-1]})
    return out


def repeated_rhyme_chars(form: str, lines: list[str]) -> list[dict]:
    seen: dict[str, int] = {}
    repeated: list[dict] = []
    for item in _rhyme_chars(form, lines):
        char = item["char"]
        if char in seen:
            repeated.append({"char": char, "first_line": seen[char], "again_line": item["line"]})
        else:
            seen[char] = item["line"]
    return repeated


# ---------------------------------------------------------------------------
# Prosody helper
# ---------------------------------------------------------------------------

def run_prosody(form_name: str, text: str, readings: dict | None, issues: list[str]) -> dict | None:
    try:
        result = form_check.check(form_name, text, readings or {})
    except ValueError as exc:  # non-ideograph body, bad readings, etc.
        issues.append(f"正文/读音无法解析: {exc}")
        return None
    if result["status"] == "不合所选谱":
        errors = result["candidates"][0]["errors"]
        issues.append(f"格律不合所选谱: {errors[:3]}")
    return result


def _prosody_detail(result: dict | None) -> dict:
    if not result:
        return {"status": None, "top_errors": []}
    top = result["candidates"][0]
    return {
        "status": result["status"],
        "book": result.get("book"),
        "top_variant": top.get("variant"),
        "top_errors": top.get("errors", []),
        "review_count": len(top.get("review", [])),
    }


def _split(text: str, issues: list[str]) -> list[str]:
    try:
        return form_check.split_text(text)
    except ValueError as exc:
        issues.append(f"正文无法解析: {exc}")
        return []


# ---------------------------------------------------------------------------
# Per-task verification
# ---------------------------------------------------------------------------

def _check_forbidden(hc: dict, text: str, issues: list[str]) -> None:
    for char in hc.get("forbidden_chars", []):
        forms = variant_class(char)
        hit = sorted(form for form in forms if form in text)
        if hit:
            extra = "（含异体" + "/".join(hit) + "）" if hit != [char] else ""
            issues.append(f"命中禁字: {char}{extra}")
    for term in hc.get("forbidden_terms", []):
        matched = sorted(v for v in term_variants(term) if v in text)
        if matched:
            issues.append(f"命中禁词: {term}（匹配 {matched}）")


def _verify_ho01(task, text, readings, issues, details):
    lines = _split(text, issues)
    details["lines"] = lines
    _check_forbidden(task["hard_constraints"], text, issues)
    details["prosody"] = _prosody_detail(run_prosody("五绝", text, readings, issues))


def _verify_ho02(task, text, readings, issues, details):
    lines = _split(text, issues)
    details["lines"] = lines
    _check_forbidden(task["hard_constraints"], text, issues)
    details["prosody"] = _prosody_detail(run_prosody("七绝", text, readings, issues))


def _verify_ho03(task, text, readings, issues, details):
    lines = _split(text, issues)
    details["lines"] = lines
    _check_forbidden(task["hard_constraints"], text, issues)
    details["prosody"] = _prosody_detail(run_prosody("五律", text, readings, issues))


def _verify_ho04(task, text, readings, issues, details):
    lines = _split(text, issues)
    details["lines"] = lines
    _check_forbidden(task["hard_constraints"], text, issues)
    details["prosody"] = _prosody_detail(run_prosody("七律", text, readings, issues))


def _verify_ho05(task, text, readings, issues, details):
    form = "临江仙/贺铸体"
    lines = _split(text, issues)
    details["lines"] = lines
    details["char_count"] = sum(len(line) for line in lines)
    if details["char_count"] != 60:
        issues.append(f"《临江仙》字数应为 60，实际 {details['char_count']}")
    details["prosody"] = _prosody_detail(run_prosody(form, text, readings, issues))


def _verify_ho06(task, text, readings, issues, details):
    form = "水调歌头/苏轼体"
    lines = _split(text, issues)
    details["lines"] = lines
    details["char_count"] = sum(len(line) for line in lines)
    if details["char_count"] != 95:
        issues.append(f"《水调歌头》字数应为 95，实际 {details['char_count']}")
    details["prosody"] = _prosody_detail(run_prosody(form, text, readings, issues))
    if len(lines) == len(form_check.PATTERNS[form]["patterns"]):
        repeats = repeated_rhyme_chars(form, lines)
        details["rhyme_chars"] = _rhyme_chars(form, lines)
        details["repeated_rhyme_chars"] = repeats
        if repeats:
            issues.append(
                "重韵（韵脚重复）: "
                + "；".join(f"{r['char']}(第{r['first_line']}句/第{r['again_line']}句)" for r in repeats)
            )


def _verify_ho07(task, text, readings, issues, details):
    hc = task["hard_constraints"]
    lines = _split(text, issues)
    details["lines"] = lines
    locked = hc.get("locked_line", {})
    slot = locked.get("slot", 1)
    expected = locked.get("text", "")
    if len(lines) < slot or lines[slot - 1] != expected:
        actual = lines[slot - 1] if len(lines) >= slot else ""
        issues.append(f"锁定句位 {slot} 不符: 期望「{expected}」，实际「{actual}」")

    exclude_title = hc.get("exclude_title") if hc.get("exclude_same_source_poem_for_other_slots") else None
    cento = verify_cento_lines(lines, exclude_title=exclude_title, locked_slot=slot)
    details["cento_report"] = cento
    for item in cento:
        if item["slot"] == slot:
            continue
        if item["exact_corpus_hits"] == 0:
            issues.append(f"第{item['slot']}句「{item['line']}」未在语料库中检出逐字原文")
        elif exclude_title and item["non_excluded_hits"] == 0:
            issues.append(f"第{item['slot']}句「{item['line']}」仅出自被排除的原篇《{exclude_title}》")

    repeats = cross_line_repeats(lines)
    details.update(repeats)
    details["prosody"] = _prosody_detail(run_prosody("五绝", text, readings, issues))


def _verify_ho08(task, text, readings, issues, details):
    lines = _split(text, issues)
    details["lines"] = lines
    details["line_count"] = len(lines)
    details["line_lengths"] = [len(line) for line in lines]
    if not 12 <= len(lines) <= 18:
        issues.append(f"歌行句数应为 12–18，实际 {len(lines)}")
    bad_lengths = [
        {"line": number, "length": len(line)}
        for number, line in enumerate(lines, 1)
        if not 3 <= len(line) <= 11
    ]
    details["bad_line_lengths"] = bad_lengths
    if bad_lengths:
        issues.append(f"存在字数不合理的句子: {bad_lengths[:5]}")

    rhyme = rhyme_change_report(lines)
    details.update(rhyme)
    if rhyme["distinct_group_count"] < 2:
        issues.append(
            f"未换韵：句脚仅检出 {rhyme['distinct_group_count']} 个不同韵部"
            f"（{', '.join(rhyme['distinct_groups']) or '无'}）"
        )


_VERIFIERS = {
    "HO01": _verify_ho01,
    "HO02": _verify_ho02,
    "HO03": _verify_ho03,
    "HO04": _verify_ho04,
    "HO05": _verify_ho05,
    "HO06": _verify_ho06,
    "HO07": _verify_ho07,
    "HO08": _verify_ho08,
}


def verify_entry(task: dict, text: str, readings: dict | None = None) -> dict:
    """Verify a single draft against one holdout task."""
    issues: list[str] = []
    details: dict = {}
    verifier = _VERIFIERS.get(task["id"])
    if verifier is None:  # generic fallback, defensive only
        details["lines"] = _split(text or "", issues)
        _check_forbidden(task.get("hard_constraints", {}), text or "", issues)
    else:
        verifier(task, text or "", readings, issues, details)
    details.setdefault("lines", [])
    details["char_count"] = sum(len(line) for line in details["lines"])
    details["line_count"] = len(details["lines"])
    return {
        "task_id": task["id"],
        "category": task.get("category"),
        "form": task.get("form"),
        "hard_pass": not issues,
        "issues": issues,
        "details": details,
    }


def verify_document(document: dict, benchmark: dict | None = None) -> dict:
    """Verify every task in a condition manuscript against the holdout benchmark."""
    benchmark = benchmark or load_benchmark()
    drafts = document.get("drafts")
    if drafts is None:
        drafts = document.get("submissions", [])
    by_id = {item.get("task_id"): item for item in drafts}

    results = []
    for task in benchmark["tasks"]:
        draft = by_id.get(task["id"])
        if not draft:
            results.append(
                {
                    "task_id": task["id"],
                    "category": task.get("category"),
                    "form": task.get("form"),
                    "hard_pass": False,
                    "issues": ["缺少该题稿件"],
                    "details": {"missing": True},
                }
            )
            continue
        text = draft.get("text")
        if text is None:
            text = draft.get("poem", "")
        results.append(verify_entry(task, text, draft.get("readings")))

    passed = sum(1 for row in results if row["hard_pass"])
    return {
        "benchmark_id": benchmark.get("benchmark_id"),
        "condition": document.get("condition"),
        "executor": document.get("executor"),
        "passed": passed,
        "total": len(results),
        "pass_rate": round(passed / len(results), 4) if results else 0.0,
        "tasks": results,
    }


def load_benchmark(path: Path | None = None) -> dict:
    return json.loads(Path(path or HOLDOUT_PATH).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", required=True, help="Condition manuscript JSON file")
    parser.add_argument("--benchmark", default=str(HOLDOUT_PATH))
    parser.add_argument("--out", help="Optional path to write the JSON report")
    args = parser.parse_args()

    document = json.loads(Path(args.drafts).read_text(encoding="utf-8"))
    report = verify_document(document, load_benchmark(Path(args.benchmark)))
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
