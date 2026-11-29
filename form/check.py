"""Offline historical-rhyme constraints. Run with Python 3.10+."""

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import product
import json
from pathlib import Path
import re
import sys
import unicodedata


HERE = Path(__file__).resolve().parent
P, Z, W = "平", "仄", "中"
POEMS = {"五绝": (5, 4), "七绝": (7, 4), "五律": (5, 8), "七律": (7, 8)}


@dataclass(frozen=True, order=True)
class Reading:
    tone: str
    group: str

    @property
    def polarity(self):
        return P if "平" in self.tone else Z


def load_books():
    books = defaultdict(lambda: defaultdict(set))
    for row in (HERE / "rhyme.tsv").read_text(encoding="utf-8").splitlines():
        book, tone, group, chars = row.split("\t")
        for char in chars:
            books[book][char].add(Reading(tone, group))
    return books


BOOKS = load_books()
PATTERNS = json.loads((HERE / "patterns.json").read_text(encoding="utf-8"))


def split_text(text):
    lines = []
    for part in re.split(r"[，,。．.!！？?；;、\n]+", text):
        line = "".join(char for char in part if not char.isspace())
        if not line:
            continue
        if any("IDEOGRAPH" not in unicodedata.name(char, "") for char in line):
            raise ValueError("正文只接受汉字与常用句读；请移除题名、括注和其他符号。")
        lines.append(line)
    return lines


def layouts(form):
    if form in PATTERNS:
        return "词林正韵", {form: PATTERNS[form]}
    if form not in POEMS:
        raise ValueError("请选择五绝、七绝、五律、七律或 book 子命令列出的具体词体。")
    width, height = POEMS[form]
    endings = {
        "A": "中仄中平仄",
        "B": "中仄仄平平",
        "C": "平平仄仄平",
        "D": "中平平仄仄",
    }
    profiles = {
        "仄起首句不入韵": "ACDB",
        "仄起首句入韵": "BCDB",
        "平起首句不入韵": "DBAC",
        "平起首句入韵": "CBAC",
    }
    variants = {}
    for name, keys in profiles.items():
        if width == 7:
            name = (P if name[0] == Z else Z) + name[1:]
        base = keys + ("ACDB" if keys[1] == "C" else "DBAC")
        patterns = []
        for key in base[:height]:
            lead = "" if width == 5 else ("中平" if key in "AB" else "中仄")
            tails = [endings[key]]
            if key == "C":
                tails.append("仄平平仄平")
            if key == "D":
                tails.append("平平仄平仄")
            patterns.append([lead + tail for tail in tails])
        rhyme_lines = list(range(2, height + 1, 2))
        if "首句入韵" in name:
            rhyme_lines.insert(0, 1)
        variants[name] = {
            "patterns": patterns, "rhymes": [rhyme_lines], "repeats": [],
            "source": "https://www.gongfa.com/wanglishilv.htm",
        }
    return "平水韵", variants


def options_for(book, lines, overrides):
    options = [[BOOKS[book].get(char, set()) for char in line] for line in lines]
    for position, row in overrides.items():
        if not re.fullmatch(r"[1-9]\d*:[1-9]\d*", position):
            raise ValueError(f"读音裁定位置无效：{position}")
        i, j = (int(value) - 1 for value in position.split(":"))
        if i >= len(lines) or j >= len(lines[i]):
            raise ValueError(f"读音裁定超出正文：{position}")
        if not isinstance(row, dict) or not all(
            isinstance(row.get(key), str) and row[key].strip()
            for key in ("tone", "group", "evidence")
        ):
            raise ValueError(f"读音裁定需填写 tone、group、evidence：{position}")
        picked = Reading(row["tone"], row["group"])
        if picked not in options[i][j]:
            raise ValueError(f"读音裁定不在当前韵书候选内：{position}，{lines[i][j]}")
        options[i][j] = {picked}
    return options


def alternatives(pattern):
    return [pattern] if isinstance(pattern, str) else pattern


def line_fits(tone_line, patterns):
    return any(all(req == W or req == actual for req, actual in zip(pattern, tone_line))
               for pattern in patterns)


def inspect_line(line, options, patterns, line_no):
    certain, review = [], []
    if len(line) != len(patterns[0]):
        return [{"type": "字数", "line": line_no, "expected": len(patterns[0]), "actual": len(line)}], review
    tones = [{reading.polarity for reading in readings} for readings in options]
    if not all(tones):
        for index, allowed in enumerate(tones, 1):
            if not allowed:
                review.append({"type": "字未收", "line": line_no, "column": index, "char": line[index - 1]})
    outcomes = {line_fits(tone_line, patterns) for tone_line in product(*(t or {P, Z} for t in tones))}
    if True not in outcomes:
        certain.append({"type": "平仄不合", "line": line_no, "expected": patterns,
                        "actual": ["".join(sorted(t)) or "?" for t in tones]})
    elif False in outcomes:
        for index, allowed in enumerate(tones, 1):
            if len(allowed) > 1 and any(pattern[index - 1] != W for pattern in patterns):
                review.append({"type": "平仄需辨读", "line": line_no, "column": index,
                               "char": line[index - 1], "options": [asdict(r) for r in sorted(options[index - 1])]})
    return certain, review


def rhyme_report(book, lines, options, recipe):
    errors, review, detail = [], [], []
    for group_number, group in enumerate(recipe["rhymes"], 1):
        candidates = []
        expected = []
        for row in group:
            patterns = alternatives(recipe["patterns"][row - 1])
            final_polarities = {pattern[-1] for pattern in patterns}
            readings = options[row - 1][-1]
            candidates.append({(r.polarity, r.group) for r in readings
                               if r.polarity in final_polarities})
            expected.append(bool(readings))
        known = [candidate for candidate, found in zip(candidates, expected) if found]
        shared = set.intersection(*known) if known else set()
        detail.append({"group": group_number, "lines": group, "chars": [lines[row - 1][-1] for row in group],
                       "shared": [{"polarity": tone, "group": name} for tone, name in sorted(shared)],
                       "by_line": [[{"polarity": tone, "group": name} for tone, name in sorted(values)]
                                   for values in candidates]})
        if known and not shared:
            errors.append({"type": "韵部不合", "lines": group})
        elif not all(expected):
            review.append({"type": "韵脚待核", "lines": group})
        elif len(shared) != 1 or any(candidate != shared for candidate in candidates):
            review.append({"type": "韵脚需辨读", "lines": group})
        if book == "平水韵" and len(set(detail[-1]["chars"])) != len(group):
            errors.append({"type": "近体重韵字", "lines": group})
    for first, second in recipe.get("changes", []):
        before, after = detail[first - 1]["shared"], detail[second - 1]["shared"]
        groups_before = {value["group"] for value in before}
        groups_after = {value["group"] for value in after}
        if groups_before & groups_after:
            review.append({"type": "换韵待考", "groups": [first, second],
                           "reason": "韵书合部可能掩盖原作换韵，需对照词例和较细韵目。"})
    return errors, review, detail


def check(form, text, overrides=None):
    book, variants = layouts(form)
    lines = split_text(text)
    options = options_for(book, lines, overrides or {})
    results = []
    for name, recipe in variants.items():
        patterns = recipe["patterns"]
        errors, review, rhymes = [], [], []
        if len(lines) != len(patterns):
            errors.append({"type": "句数", "expected": len(patterns), "actual": len(lines)})
        else:
            for index, (line, readings, pattern) in enumerate(zip(lines, options, patterns), 1):
                mismatch, ambiguous = inspect_line(line, readings, alternatives(pattern), index)
                errors.extend(mismatch)
                review.extend(ambiguous)
            for first, second in recipe["repeats"]:
                if lines[first - 1] != lines[second - 1]:
                    errors.append({"type": "叠句不合", "lines": [first, second]})
            if all(len(line) == len(alternatives(pat)[0]) for line, pat in zip(lines, patterns)):
                mismatch, ambiguous, rhymes = rhyme_report(book, lines, options, recipe)
                errors.extend(mismatch)
                review.extend(ambiguous)
        status = "不合所选谱" if errors else ("待人工辨读" if review else "所检项符合")
        results.append({"variant": name, "status": status, "errors": errors, "review": review,
                        "rhymes": rhymes, "source": recipe["source"]})
    rank = {"所检项符合": 0, "待人工辨读": 1, "不合所选谱": 2}
    results.sort(key=lambda row: (rank[row["status"]], len(row["errors"]), len(row["review"])))
    return {"form": form, "book": book, "status": results[0]["status"], "lines": lines,
            "candidates": results, "manual_readings": overrides or {}}


def shortlist(form, variant, slot, records, rhyme=None):
    """Screen exact corpus lines for one slot. Every surviving record retains source fields."""
    book, variants = layouts(form)
    if variant not in variants:
        raise ValueError("slot 需要显式指定格式。请先用 book 查看格式名称。")
    recipe = variants[variant]
    if not 1 <= slot <= len(recipe["patterns"]):
        raise ValueError("目标句位超出谱式。")
    if rhyme and not any(slot in group for group in recipe["rhymes"]):
        raise ValueError("指定句位不是独立韵位。")
    if not isinstance(records, list):
        raise ValueError("集句候选 JSON 必须为数组。")
    patterns = alternatives(recipe["patterns"][slot - 1])
    retained = []
    for row in records:
        if not isinstance(row, dict) or any(
            not isinstance(row.get(key), str) or not row[key].strip()
            for key in ("line", "author", "title", "source")
        ):
            raise ValueError("每条候选须有 line、author、title、source，且均为非空字符串。")
        lines = split_text(row["line"])
        if len(lines) != 1:
            raise ValueError("候选必须是一条完整原句。")
        line = lines[0]
        options = options_for(book, lines, {})[0]
        errors, review = inspect_line(line, options, patterns, slot)
        if errors:
            continue
        if rhyme:
            legal = {r.group for r in options[-1] if any(r.polarity == p[-1] for p in patterns)}
            if legal and rhyme not in legal:
                continue
            if legal != {rhyme}:
                review.append({"type": "韵脚待辨读", "expected": rhyme, "choices": sorted(legal)})
        retained.append({**row, "status": "待人工辨读" if review else "句位初筛符合", "review": review})
    return {"form": form, "variant": variant, "slot": slot, "book": book, "results": retained}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("book", help="列出格律谱式与收录词体")
    lookup = sub.add_parser("lookup", help="列出历史韵书候选")
    lookup.add_argument("book", choices=sorted(BOOKS))
    lookup.add_argument("characters")
    validate = sub.add_parser("check", help="按具体诗体或词体校验整首")
    validate.add_argument("form")
    validate.add_argument("file", type=Path, help="只含正文的 UTF-8 文件")
    validate.add_argument("--readings", type=Path, help="带证据的逐位置读音裁定 JSON")
    slot = sub.add_parser("slot", help="按句位初筛带出处的集句候选")
    slot.add_argument("form")
    slot.add_argument("variant")
    slot.add_argument("number", type=int)
    slot.add_argument("file", type=Path, help="含 line、author、title、source 的 JSON 数组")
    slot.add_argument("--rhyme")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "book":
            result = {form: layouts(form)[1] for form in (*POEMS, *PATTERNS)}
        elif args.command == "lookup":
            result = {char: [asdict(r) for r in sorted(BOOKS[args.book].get(char, set()))]
                      for char in args.characters if not char.isspace()}
        else:
            body = args.file.read_text(encoding="utf-8-sig")
            if args.command == "check":
                overrides = json.loads(args.readings.read_text(encoding="utf-8-sig")) if args.readings else {}
                if not isinstance(overrides, dict):
                    raise ValueError("读音裁定 JSON 必须是对象。")
                result = check(args.form, body, overrides)
            else:
                result = shortlist(args.form, args.variant, args.number, json.loads(body), args.rhyme)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return {"待人工辨读": 2, "不合所选谱": 1}.get(result.get("status"), 0)
    except (OSError, ValueError) as exc:
        parser.exit(3, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
