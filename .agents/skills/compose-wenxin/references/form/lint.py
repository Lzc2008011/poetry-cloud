"""Read-only deterministic cleanliness lint for poetry drafts. Python 3.10+.

只输出 LINT_ADVISORY 清理提示，不判定合格与否，也不改写正文。复用
check.split_text 切句；指定词体时读取 patterns.json 的韵位与必叠句位。

    python -X utf8 -B form/lint.py --form 七律 --text "……"
    python -X utf8 -B form/lint.py --form 临江仙/贺铸体 --file 正文.txt
    Get-Content 正文.txt -Raw | python -X utf8 -B form/lint.py --form 五律
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from check import PATTERNS, POEMS, VARIANT_MAP, lookup_readings, split_text


TOOL = "wenxin-form-lint"
LAYER = "LINT_ADVISORY"
BOOK_POEM = "平水韵"
BOOK_CI = "词林正韵"
CI_LONG_CHARS = 60
LONG_FORMS = frozenset({"古风", "歌行", "乐府", "五古", "七古", "七言歌行", "古体诗"})


def canonical_char(char: str) -> str:
    """Static one-way orthographic bridge; never used to rewrite the input text."""
    seen = set()
    while char in VARIANT_MAP and char not in seen:
        seen.add(char)
        char = VARIANT_MAP[char]
    return char


# 常见虚字、副词、介词、连词、助词与数词；实词/意象字不入此列。
FUNCTION_CHARS = (
    "一不无無如似又犹猶还還自更已未何谁誰将將初正皆都只独獨在向"
    "来來去入出上下中前后後里裏外间間边邊处處时時有是为爲与與之而"
    "也矣乎兮其所者且若则則乃焉哉岂豈怎得著着了么麽这這此彼那每各"
    "于於以因由从從对對把被二三四五六七八九十百千万萬半几幾两兩莫但惟唯"
)
FUNCTION_SET = frozenset(canonical_char(char) for char in FUNCTION_CHARS)

# 同联同字位的近义对举：只作合掌预警，不判定合掌。
_SYNONYM_TEXT = (
    "愁恨", "空虚虛", "明亮", "旧舊故", "晓曉晨", "远遠遥遙", "看望",
    "听闻聞聽", "静靜寂", "寒冷", "风風岚嵐", "归歸返", "独獨孤",
    "满滿盈", "微轻輕", "长長永", "新初",
)
SYNONYM_GROUPS = tuple(frozenset(canonical_char(char) for char in group)
                       for group in _SYNONYM_TEXT)

_HINT_TEXT = {
    "秋": "时令或物候字", "春": "时令或物候字", "夏": "时令或物候字",
    "冬": "时令或物候字", "月": "天体或时间意象字", "日": "天体或时间意象字",
    "风": "气象或感官字", "雨": "气象字", "云": "气象字", "雪": "气象字",
    "霜": "气象字", "花": "草木或物候字", "柳": "草木或物候字",
    "山": "地貌或空间字", "水": "水文或空间字", "江": "水文或空间字",
    "舟": "舟楫或行旅字", "夜": "时间字", "晓": "时间字", "暮": "时间字",
    "愁": "情绪字", "恨": "情绪字", "空": "空间或情态字", "残": "状态字",
    "旧": "时间或情态字", "缺": "形态字", "人": "人物字", "客": "人物字",
}
CHAR_HINTS = {canonical_char(char): hint for char, hint in _HINT_TEXT.items()}

_SEVERITY_RANK = {"high": 2, "medium": 1, "low": 0}


def resolve_form(form: str | None) -> str | None:
    """Normalize a form name; allow a bare tune name when its variant is unique."""
    if form is None:
        return None
    if not isinstance(form, str):
        raise ValueError("体式必须是字符串。")
    name = form.strip()
    if not name:
        return None
    if name in POEMS or name in PATTERNS or name in LONG_FORMS:
        return name
    matches = sorted(key for key in PATTERNS if key.split("/", 1)[0] == name)
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"词牌「{name}」有多个谱式，请写明：{'、'.join(matches)}")
    raise ValueError(
        f"未知体式「{name}」：请用五绝、七绝、五律、七律、古风/歌行，"
        "或 patterns.json 中的具体词体。"
    )


def form_profile(form: str | None, total_chars: int):
    if form in POEMS:
        return "近体诗", BOOK_POEM, True
    if form in PATTERNS:
        return "词", BOOK_CI, total_chars < CI_LONG_CHARS
    if form in LONG_FORMS:
        return "古风歌行", None, False
    return "未指定", None, total_chars < CI_LONG_CHARS


def collect_units(lines: list[str]):
    """Split each line into effective units; adjacent equal characters form one unit."""
    units: list[list[dict]] = []
    duplications: list[dict] = []
    for number, line in enumerate(lines, 1):
        row = []
        index = 0
        while index < len(line):
            char = canonical_char(line[index])
            end = index + 1
            while end < len(line) and canonical_char(line[end]) == char:
                end += 1
            row.append({"char": char, "text": line[index:end], "line": number,
                        "col": index + 1, "span": end - index})
            if end - index >= 2:
                duplications.append({"line": number, "col": index + 1,
                                     "text": line[index:end], "char": char,
                                     "layer": LAYER})
            index = end
        units.append(row)
    return units, duplications


def _positions(occurrences: list[dict]) -> list[dict]:
    return [{"line": unit["line"], "col": unit["col"]} for unit in occurrences]


def _line_numbers(occurrences: list[dict]) -> list[int]:
    return sorted({unit["line"] for unit in occurrences})


def _raw_variants(occurrences: list[dict]) -> list[str]:
    forms = set()
    for unit in occurrences:
        forms.update(unit["text"])
    return sorted(forms)


def classify_repeats(lines: list[str], units: list[list[dict]], short_form: bool,
                     exempt_lines: set[int]):
    occurrences: dict[str, list[dict]] = {}
    for number, row in enumerate(units, 1):
        if number in exempt_lines:
            continue
        for unit in row:
            occurrences.setdefault(unit["char"], []).append(unit)
    threshold = 2 if short_form else 3
    content, function = [], []
    for char, found in occurrences.items():
        count = len(found)
        if char in FUNCTION_SET:
            if short_form and count >= 3:
                function.append({
                    "char": char, "count": count, "severity": "low",
                    "variants": _raw_variants(found),
                    "positions": _positions(found), "lines": _line_numbers(found),
                    "layer": LAYER,
                })
            continue
        if count < threshold:
            continue
        severity = "high" if (short_form or count >= 4) else "medium"
        content.append({
            "char": char, "count": count, "severity": severity,
            "variants": _raw_variants(found),
            "positions": _positions(found), "lines": _line_numbers(found),
            "layer": LAYER,
        })
    content.sort(key=lambda entry: (
        -_SEVERITY_RANK[entry["severity"]], -entry["count"],
        entry["positions"][0]["line"], entry["positions"][0]["col"], entry["char"]))
    function.sort(key=lambda entry: (
        -entry["count"], entry["positions"][0]["line"],
        entry["positions"][0]["col"], entry["char"]))
    return content, function, threshold


def _line_map(row: list[dict]) -> dict[str, list[dict]]:
    mapping: dict[str, list[dict]] = {}
    for unit in row:
        mapping.setdefault(unit["char"], []).append(unit)
    return mapping


def _he_zhang(name: str, first: int, second: int, lines: list[str]) -> list[dict]:
    found = []
    for column, (left, right) in enumerate(zip(lines[first - 1], lines[second - 1]), 1):
        left_char, right_char = canonical_char(left), canonical_char(right)
        if left_char == right_char:
            continue
        if any(left_char in group and right_char in group for group in SYNONYM_GROUPS):
            found.append({
                "type": "possible_he_zhang",
                "couplet": name,
                "lines": [first, second],
                "column": column,
                "chars": [left, right],
                "advisory": True,
                "layer": LAYER,
                "note": "同联同字位近义对举，仅作合掌预警，请人工复核；不判定合掌。",
            })
    return found


def couplet_report(form: str | None, lines: list[str], units: list[list[dict]]) -> dict:
    if form not in ("五律", "七律"):
        return {"applicable": False, "reason": "仅五律、七律检查颔联与颈联",
                "findings": [], "layer": LAYER}
    findings: list[dict] = []
    couplets: list[dict] = []
    maps: dict[str, tuple[dict, dict]] = {}
    for name, (first, second) in (("颔联", (3, 4)), ("颈联", (5, 6))):
        if second > len(lines):
            continue
        couplets.append({"name": name, "lines": [first, second]})
        left, right = _line_map(units[first - 1]), _line_map(units[second - 1])
        maps[name] = (left, right)
        shared = sorted(set(left) & set(right),
                        key=lambda char: (left[char][0]["col"], char))
        for char in shared:
            positions = sorted(_positions(left[char]) + _positions(right[char]),
                               key=lambda item: (item["line"], item["col"]))
            findings.append({
                "type": "same_couplet_repeat",
                "couplet": name,
                "lines": [first, second],
                "char": char,
                "kind": "function_word" if char in FUNCTION_SET else "content_word",
                "positions": positions,
                "advisory": True,
                "layer": LAYER,
            })
        findings.extend(_he_zhang(name, first, second, lines))
    if "颔联" in maps and "颈联" in maps:
        head = set(maps["颔联"][0]) | set(maps["颔联"][1])
        neck = set(maps["颈联"][0]) | set(maps["颈联"][1])
        for char in sorted(head & neck):
            found = []
            for name in ("颔联", "颈联"):
                for side in maps[name]:
                    found.extend(side.get(char, []))
            positions = sorted(_positions(found),
                               key=lambda item: (item["line"], item["col"]))
            findings.append({
                "type": "cross_couplet_repeat",
                "couplets": ["颔联", "颈联"],
                "lines": sorted({item["line"] for item in positions}),
                "char": char,
                "kind": "function_word" if char in FUNCTION_SET else "content_word",
                "positions": positions,
                "advisory": True,
                "layer": LAYER,
            })
    return {"applicable": True, "couplets": couplets, "findings": findings,
            "layer": LAYER}


def _first_line_rhymes(line1: str, line2: str) -> bool:
    if not line1 or not line2:
        return False
    left = {reading.group for reading in lookup_readings(BOOK_POEM, line1[-1])[0]
            if reading.polarity == "平"}
    right = {reading.group for reading in lookup_readings(BOOK_POEM, line2[-1])[0]
             if reading.polarity == "平"}
    return bool(left & right)


def rhyme_report(form: str | None, lines: list[str]) -> list[dict]:
    if not lines:
        return []
    groups: list[tuple[str, list[int]]] = []
    mandatory: set[frozenset[int]] = set()
    if form in POEMS:
        height = POEMS[form][1]
        slots = list(range(2, min(height, len(lines)) + 1, 2))
        if len(lines) >= 2 and _first_line_rhymes(lines[0], lines[1]):
            slots.insert(0, 1)
        if len(slots) >= 2:
            groups.append(("近体韵脚", slots))
    elif form in PATTERNS:
        recipe = PATTERNS[form]
        mandatory = {frozenset(pair) for pair in recipe.get("repeats", [])}
        for index, group in enumerate(recipe["rhymes"], 1):
            slots = [number for number in group
                     if number <= len(lines) and lines[number - 1]]
            if len(slots) >= 2:
                groups.append((f"第{index}组韵", slots))
    found = []
    for label, slots in groups:
        seen: dict[str, list[tuple[int, str]]] = {}
        for number in slots:
            raw = lines[number - 1][-1]
            seen.setdefault(canonical_char(raw), []).append((number, raw))
        for char, occurrences in seen.items():
            if len(occurrences) < 2:
                continue
            numbers = [number for number, _ in occurrences]
            if len(numbers) == 2 and frozenset(numbers) in mandatory:
                continue
            if len(numbers) > 2:
                exempt = True
                for i, first in enumerate(numbers):
                    for second in numbers[i + 1:]:
                        if frozenset((first, second)) not in mandatory:
                            exempt = False
                            break
                    if not exempt:
                        break
                if exempt:
                    continue
            found.append({
                "char": char,
                "variants": sorted({raw for _, raw in occurrences}),
                "lines": numbers,
                "positions": [{"line": number, "col": len(lines[number - 1])}
                              for number in numbers],
                "rhyme_group": label,
                "layer": LAYER,
            })
    found.sort(key=lambda entry: (entry["lines"][0], entry["char"]))
    return found


def _slash(numbers: list[int]) -> str:
    return "/".join(str(number) for number in numbers)


def build_advisories(content: list[dict], function: list[dict], rhymes: list[dict],
                     couplets: dict, limit: int = 5) -> list[dict]:
    items: list[dict] = []
    seen: set[tuple] = set()
    advised_chars: set[str] = set()

    def add(item: dict) -> None:
        key = (item["type"], item.get("char"), tuple(item.get("lines", ())),
               item.get("couplet"), item.get("column"),
               tuple(item.get("chars", ())))
        if key in seen:
            return
        seen.add(key)
        items.append(item)

    for entry in rhymes:
        add({
            "type": "rhyme_repeat", "severity": "high", "char": entry["char"],
            "lines": entry["lines"],
            "text": f"第{_slash(entry['lines'])}句韵脚「{entry['char']}」重复，"
                    "构成重韵，建议一处改押同部他字。",
            "layer": LAYER,
        })
    for entry in content:
        hint = CHAR_HINTS.get(entry["char"], "近义或邻近意象字")
        add({
            "type": "content_char_repeat", "severity": entry["severity"],
            "char": entry["char"], "lines": entry["lines"],
            "text": f"第{_slash(entry['lines'])}句实词「{entry['char']}」"
                    f"重复{entry['count']}次，建议保留一处另换{hint}。",
            "layer": LAYER,
        })
        advised_chars.add(entry["char"])
    findings = couplets.get("findings", [])
    for entry in findings:
        if entry["type"] != "same_couplet_repeat" or entry["char"] in advised_chars:
            continue
        add({
            "type": "same_couplet_repeat", "char": entry["char"],
            "lines": entry["lines"],
            "text": f"第{_slash(entry['lines'])}句同联重字「{entry['char']}」，"
                    "建议一处换用他字或调整句法。",
            "layer": LAYER,
        })
        advised_chars.add(entry["char"])
    for entry in findings:
        if entry["type"] != "cross_couplet_repeat" or entry["char"] in advised_chars:
            continue
        add({
            "type": "cross_couplet_repeat", "char": entry["char"],
            "lines": entry["lines"],
            "text": f"第{_slash(entry['lines'])}句跨联重字「{entry['char']}」，"
                    "中二联宜避复。",
            "layer": LAYER,
        })
        advised_chars.add(entry["char"])
    for entry in findings:
        if entry["type"] != "possible_he_zhang":
            continue
        add({
            "type": "possible_he_zhang", "couplet": entry["couplet"],
            "column": entry["column"], "chars": entry["chars"],
            "lines": entry["lines"],
            "text": f"{entry['couplet']}第{entry['column']}字"
                    f"「{entry['chars'][0]}/{entry['chars'][1]}」近义对举，"
                    "疑合掌，建议一侧改具体物象。",
            "layer": LAYER,
        })
    for entry in function:
        add({
            "type": "function_word_repeat", "severity": "low",
            "char": entry["char"], "lines": entry["lines"],
            "text": f"第{_slash(entry['lines'])}句虚字「{entry['char']}」"
                    f"出现{entry['count']}次，短体中可酌情替换一处。",
            "layer": LAYER,
        })
    return items[:limit]


def lint_text(text: str, form: str | None = None) -> dict:
    """Lint a poem draft. Read-only and deterministic; every finding is advisory."""
    if not isinstance(text, str):
        raise ValueError("正文必须是字符串。")
    resolved = resolve_form(form)
    lines = split_text(text)
    if not lines:
        raise ValueError("正文为空。")

    total_chars = sum(len(line) for line in lines)
    kind, book, short_form = form_profile(resolved, total_chars)

    exempt_lines: set[int] = set()
    notes = ["本报告为 LINT_ADVISORY 清理提示，不判定合格与否，也不改写正文。"]
    if resolved in PATTERNS:
        recipe = PATTERNS[resolved]
        for first, second in recipe.get("repeats", []):
            exempt_lines.update((first, second))
        if exempt_lines:
            notes.append("词体必叠句位整行豁免重字检查：第"
                         f"{_slash(sorted(exempt_lines))}句。")
        expected = len(recipe["patterns"])
        if len(lines) != expected:
            notes.append(f"句数与词谱不符：谱 {expected} 句，正文 {len(lines)} 句；"
                         "韵位与叠句位按现有句数取用。")
    if resolved is None:
        notes.append("未指定体式：按总字数推定短体（<60 字）或长体阈值。")
    notes.append("实词重字阈值："
                 f"{'2 次（短体）' if short_form else '3 次（中长调或歌行）'}；"
                 "虚字低敏提醒仅限短体。")

    units, duplications = collect_units(lines)
    content, function, threshold = classify_repeats(
        lines, units, short_form, exempt_lines)
    couplets = couplet_report(resolved, lines, units)
    rhymes = rhyme_report(resolved, lines)
    advisories = build_advisories(content, function, rhymes, couplets)

    unique_chars = len({canonical_char(char) for line in lines for char in line})
    return {
        "tool": TOOL,
        "layer": LAYER,
        "advisory_only": True,
        "form": resolved,
        "form_kind": kind,
        "book": book,
        "short_form": short_form,
        "repeat_threshold": threshold,
        "lines": lines,
        "line_count": len(lines),
        "total_chars": total_chars,
        "unique_chars": unique_chars,
        "lexical_diversity": round(unique_chars / total_chars, 4)
                             if total_chars else 0.0,
        "exempt_lines": sorted(exempt_lines),
        "duplications": duplications,
        "content_char_repeats": content,
        "function_word_repeats": function,
        "rhyme_repeats": rhymes,
        "couplet_checks": couplets,
        "advisories": advisories,
        "notes": notes,
    }


def _read_text(args) -> str:
    if args.text is not None:
        return args.text
    if args.file is not None:
        return args.file.read_text(encoding="utf-8-sig")
    return sys.stdin.buffer.read().decode("utf-8-sig")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--form", help="五绝、七绝、五律、七律、古风/歌行或具体词体")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--text", help="直接给出正文")
    source.add_argument("--file", type=Path, help="只含正文的 UTF-8 文件")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = lint_text(_read_text(args), args.form)
    except (OSError, ValueError) as exc:
        parser.exit(3, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
