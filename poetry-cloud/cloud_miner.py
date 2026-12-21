"""文心第七轮 R7-W1：L0 种子锚定蓝图 + L1 三源离线素材云召回。

本模块只做两件事，全部 0 Token、只读、纯 Python 3.10+ 标准库：

1. ``build_blueprint(seed)`` —— L0 种子锚定蓝图。
   读取 ``form/check.py`` 与 ``form/patterns.json``，把体式（五绝/七绝/五律/
   七律/22 种词牌/歌行）解析成逐句位蓝图：句位、句内角色标签、句长、平仄谱、
   是否韵位、韵组序号、叠句来源、用户锁定种子句；并在用户种子句落在韵位而
   未显式给韵部时，用 ``lookup_readings`` 自动推断候选韵部。

2. ``mine_cloud(seed)`` —— L1 三源离线素材云召回。
   * 源 1 古句灵感云：``concordance/concordance.sqlite3``（3,009,573 分句），
     按 ``(char_len, is_rhyme, rhyme_group)`` 去重分组查询，召回真实唐宋原句，
     原句逐字不改，标注 ``provenance="VERBATIM_CORPUS"``。
   * 源 2 意象与避熟套云：``round4/mining/query.py`` 的 ``QueryEngine``，
     跑 ``cliche``（熟套警报 + 跨作者新颖搭配）、绝句/律诗补 ``pivot``、
     指定名家时补 ``author``，全部标注 ``STATISTICAL_HINT``。
   * 源 3 知识卡范例骨架云：``poetics/route_gate.py`` v2 的 ``gate``，
     取 Top 1–2 结构最相关卡片、``register_guard`` 与取舍要点；即使
     ``NO_CARD_NEEDED`` 也保留 ``candidates`` 透明标明 gate 状态。

CLI::

    python -X utf8 -B poetry-cloud/cloud_miner.py --seed seed.json \\
        [--out brief.json] [--lines-per-slot 20]

只读，不创建或更新任何数据库/语料文件。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402  (poetry-cloud/common.py: 只读适配器)

ENGINE = "wenxin-poetry-cloud/R7-W1"
MODES = ("cloud_compose", "seed_continue", "semi_cento", "local_evolve")
LOCK_MODES = ("exact", "adaptable")
GEXING_FORMS = frozenset({"歌行", "七言歌行", "古风", "乐府", "五古", "七古", "古体诗"})
GEXING_LINES = 12
GEXING_CHAR_LEN = 7

POEM_STRUCTURAL_QUERY = {
    "五绝": "绝句 结句 结尾 如何宕开 以景结情",
    "七绝": "绝句 结句 结尾 如何宕开 以景结情",
    "五律": "律诗 中二联 颔联 颈联",
    "七律": "律诗 中二联 颔联 颈联",
}
CI_TWO_STANZA_QUERY = "过片 上下片 由景入情 换头"
CI_ONE_STANZA_QUERY = "小令 问答 对话"
GEXING_STRUCTURAL_QUERY = "歌行 长短句 呼告 声音层次 换韵"

# 双调词上片句数（0 = 单调小令，不分上下片）。仅用于句位角色标签与门控查询。
STANZA_SPLITS = {
    "如梦令": 0,
    "忆江南": 0,
    "渔歌子": 0,
    "浣溪沙": 3,
    "菩萨蛮": 4,
    "水调歌头": 9,
    "念奴娇": 9,
    "满江红": 8,
    "八声甘州": 9,
    "临江仙": 5,
    "蝶恋花": 5,
    "鹧鸪天": 4,
    "卜算子": 4,
    "清平乐": 4,
    "青玉案": 6,
    "定风波": 5,
    "声声慢": 9,
    "江城子": 8,
    "西江月": 4,
    "破阵子": 5,
    "永遇乐": 11,
}

PROVENANCE_POLICY = {
    "corpus": (
        "concordance/concordance.sqlite3 只读；召回原句逐字保留，"
        "provenance=VERBATIM_CORPUS，绝不改写字形或繁简。"
    ),
    "mining": (
        "round4/mining/wenxin_knowledge.sqlite3 只读；统计仅供熟套提醒与拓展线索，"
        "layer=STATISTICAL_HINT，高频不等于错误、低频不等于新颖。"
    ),
    "knowledge": "poetics/route_gate.py v2 只读；知识卡正文与 register_guard 不改写。",
    "no_write": "本模块不创建、迁移或更新任何数据库与语料文件；仅输出结构化 JSON。",
}

_POOL_LIMIT = 2500
_CHUNK = 240
_MAX_CHUNKS = 4


# ---------------------------------------------------------------------------
# 动态加载只读分析模块（不污染 sys.path）
# ---------------------------------------------------------------------------
_MODULE_CACHE: dict[str, object] = {}


def _load_module(name: str, path: Path):
    if name in _MODULE_CACHE:
        return _MODULE_CACHE[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载模块：{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    _MODULE_CACHE[name] = module
    return module


def _mining_module():
    return _load_module("wenxin_mining_query", ROOT / "round4" / "mining" / "query.py")


def _route_module():
    return _load_module("wenxin_route_gate", ROOT / "poetics" / "route_gate.py")


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value if str(item).strip()]


def _forbidden_chars(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [char for char in value if not char.isspace()]
    return [str(item) for item in value if str(item).strip()]


def _tune_name(form: str) -> str:
    return form.split("/", 1)[0]


def _stanza_split(form: str) -> int:
    return STANZA_SPLITS.get(_tune_name(form), 0)


def _slot_labels(form: str, count: int, kind: str):
    if kind == "gexing":
        return [f"歌行第{index}句" for index in range(1, count + 1)]
    if kind == "ci":
        split = _stanza_split(form)
        if split <= 0:
            return [f"第{index}句" for index in range(1, count + 1)]
        labels = []
        for index in range(1, count + 1):
            if index <= split:
                labels.append(f"上片第{index}句")
            elif index == split + 1:
                labels.append("过片")
            else:
                labels.append(f"下片第{index - split}句")
        return labels
    if count == 4:
        return ["起", "承", "转", "结"]
    if count == 8:
        return ["首联上", "首联下", "颔联上", "颔联下",
                "颈联上", "颈联下", "尾联上", "尾联下"]
    return [f"第{index}句" for index in range(1, count + 1)]


def _normalize_seed_lines(raw):
    """把用户种子句归一化为 {slot: {...}}，并做最小校验。"""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise ValueError("user_seed_lines 必须是数组或对象。")
    entries = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("user_seed_lines 的每一项必须是对象。")
        slot = item.get("slot")
        text = item.get("text")
        if not isinstance(slot, int) or isinstance(slot, bool) or slot < 1:
            raise ValueError("user_seed_lines 的 slot 必须是正整数。")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("user_seed_lines 的 text 不能为空。")
        lock_mode = item.get("lock_mode") or "exact"
        if lock_mode not in LOCK_MODES:
            raise ValueError("lock_mode 只能是 exact 或 adaptable。")
        entries[slot] = {"slot": slot, "text": text, "lock_mode": lock_mode}
    return entries


def _pick_variant(book, variants, locked):
    """近体诗多谱式时，用种子句平仄贴合度选出最匹配的一种。"""
    names = list(variants)
    if len(names) == 1:
        return names[0]

    def score(name):
        recipe = variants[name]
        patterns = recipe["patterns"]
        total = 0
        for slot, entry in locked.items():
            if slot > len(patterns):
                total -= 50
                continue
            alternatives = common.prosody.alternatives(patterns[slot - 1])
            text = entry["text"]
            if len(text) != len(alternatives[0]):
                total -= 10
                continue
            options = [common.prosody.lookup_readings(book, char)[0] for char in text]
            errors, _review = common.prosody.inspect_line(text, options, alternatives, slot)
            total += -5 if errors else 2
        return total

    best = max(range(len(names)), key=lambda index: (score(names[index]), -index))
    return names[best]


def _infer_rhyme_groups(book, slots, locked):
    """从落在韵位的种子句末字推断候选韵部（不改写任何正文）。"""
    inferred = defaultdict(set)
    if not book:
        return {}
    for slot, entry in locked.items():
        if slot < 1 or slot > len(slots):
            continue
        row = slots[slot - 1]
        if not row["is_rhyme"]:
            continue
        readings, _mapped = common.prosody.lookup_readings(book, entry["text"][-1])
        expected = {pattern[-1] for pattern in row["tone_alternatives"]}
        polarities = {value for value in expected if value in ("平", "仄")}
        accept_all = "中" in expected or not polarities
        for reading in readings:
            if accept_all or reading.polarity in polarities:
                inferred[row["rhyme_group_idx"]].add(reading.group)
    return {index: sorted(groups) for index, groups in inferred.items()}


def build_blueprint(seed):
    """L0：由种子生成逐句位蓝图（含自动推断韵部）。"""
    if not isinstance(seed, dict):
        raise ValueError("seed 必须是 JSON 对象。")
    form = seed.get("form")
    if not isinstance(form, str) or not form.strip():
        raise ValueError("seed 需要 form 字段（五绝/七绝/五律/七律/词牌/歌行）。")
    form = form.strip()

    mode = seed.get("mode") or "cloud_compose"
    if mode not in MODES:
        raise ValueError("mode 只能是：" + "、".join(MODES))
    locked = _normalize_seed_lines(seed.get("user_seed_lines"))

    if form in GEXING_FORMS:
        kind = "gexing"
        resolved = "歌行"
        book = None
        pattern = "中" * GEXING_CHAR_LEN
        patterns = [[pattern] for _ in range(GEXING_LINES)]
        # 歌行每联换韵：每个偶句自成一韵组（row 序号即韵组）。
        rhymes = [[index] for index in range(2, GEXING_LINES + 1, 2)]
        recipe = {"patterns": patterns, "rhymes": rhymes, "repeats": []}
        chosen = "歌行（七言换韵体）"
        variants = {chosen: recipe}
    else:
        variant = seed.get("variant")
        resolved, book, variants = common.resolve_form(form, variant)
        kind = "ci" if resolved in common.prosody.PATTERNS else "poem"
        if kind == "ci":
            chosen = next(iter(variants))
        else:
            chosen = _pick_variant(book, variants, locked)
        recipe = variants[chosen]

    patterns = recipe["patterns"]
    count = len(patterns)
    rhyme_index = {}
    for group_index, group in enumerate(recipe["rhymes"], 1):
        for slot in group:
            rhyme_index[slot] = group_index
    repeat_of = {second: first for first, second in recipe.get("repeats", [])}
    labels = _slot_labels(resolved, count, kind)

    if locked:
        over = sorted(slot for slot in locked if slot > count)
        if over:
            raise ValueError("user_seed_lines 句位超出谱式：" + ",".join(map(str, over)))

    slots = []
    for index, pattern in enumerate(patterns, 1):
        alternatives = [str(part) for part in common.prosody.alternatives(pattern)]
        char_len = len(alternatives[0])
        entry = locked.get(index)
        if entry is not None:
            length_mismatch = len(entry["text"]) != char_len
            if entry["lock_mode"] == "exact" and length_mismatch:
                raise ValueError(
                    f"第{index}句锁定种子句句长应为 {char_len}，实为 {len(entry['text'])}。"
                )
            locked_seed = {"text": entry["text"], "lock_mode": entry["lock_mode"],
                           "char_len_ok": not length_mismatch}
        else:
            locked_seed = None
        slots.append({
            "slot": index,
            "unit_label": labels[index - 1],
            "char_len": char_len,
            "tone_pattern": alternatives[0],
            "tone_alternatives": alternatives,
            "is_rhyme": index in rhyme_index,
            "rhyme_group_idx": rhyme_index.get(index),
            "repeat_of": repeat_of.get(index),
            "locked_seed": locked_seed,
        })

    explicit_rhyme = seed.get("rhyme_group")
    if explicit_rhyme:
        if not book:
            raise ValueError("该体式无固定韵书，不能指定 rhyme_group。")
        known = {reading.group
                 for readings in common.prosody.BOOKS[book].values()
                 for reading in readings}
        if explicit_rhyme not in known:
            raise ValueError("未知韵部（须用对应韵书的部名）：" + str(explicit_rhyme))

    inferred = _infer_rhyme_groups(book, slots, locked)
    effective = {}
    for group_index in sorted(set(rhyme_index.values())):
        if explicit_rhyme:
            effective[group_index] = [explicit_rhyme]
        else:
            effective[group_index] = list(inferred.get(group_index, []))

    blueprint = {
        "engine": ENGINE,
        "requested_form": form,
        "form": resolved,
        "variant": chosen,
        "variant_short": chosen.split("/", 1)[-1] if "/" in chosen else chosen,
        "book": book,
        "kind": kind,
        "is_ci": kind == "ci",
        "is_gexing": kind == "gexing",
        "mode": mode,
        "scene": seed.get("scene"),
        "emotion": seed.get("emotion"),
        "cues": seed.get("cues"),
        "style_author": seed.get("style_author"),
        "forbidden_chars": _forbidden_chars(seed.get("forbidden_chars")),
        "forbidden_terms": _as_list(seed.get("forbidden_terms")),
        "rhyme_group": explicit_rhyme,
        "inferred_rhyme_groups": {str(key): value for key, value in inferred.items()},
        "effective_rhyme_groups": {str(key): value for key, value in effective.items()},
        "line_count": count,
        "user_seed_lines": [locked[slot] for slot in sorted(locked)],
        "slots": slots,
    }
    return blueprint


# ---------------------------------------------------------------------------
# L1 源 1：古句灵感云
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _rhyme_chars(book: str, groups: tuple, polarities: tuple):
    chars = []
    for char, readings in common.prosody.BOOKS[book].items():
        for reading in readings:
            if reading.group in groups and (not polarities or reading.polarity in polarities):
                chars.append(char)
                break
    return tuple(sorted(chars))


def _polarities(slot):
    values = {pattern[-1] for pattern in slot["tone_alternatives"]}
    return tuple(sorted(value for value in values if value in ("平", "仄")))


def _parse_cues(cues):
    """返回 (解析结果, 用于查询的线索词表)。解析结果仅供打分，不改写原句。"""
    parsed = defaultdict(list)
    words = []
    if not cues:
        return parsed, words
    parsed = common.parse_cues(cues)
    for group in parsed.values():
        for expansion in group:
            for word in expansion:
                if word and word not in words:
                    words.append(word)
                if len(words) >= 24:
                    return parsed, words
    return parsed, words


def _cue_hits(line, parsed, slot):
    groups = list(parsed.get("any", [])) + list(parsed.get(str(slot), []))
    return sum(1 for group in groups if any(word in line for word in group))


def _is_forbidden(text, forbidden_chars, forbidden_terms):
    if forbidden_chars and any(char in text for char in forbidden_chars):
        return True
    if forbidden_terms and any(term in text for term in forbidden_terms):
        return True
    return False


def _rhyme_match(text, book, groups):
    if not book or not groups or not text:
        return None
    readings, _mapped = common.prosody.lookup_readings(book, text[-1])
    return any(reading.group in groups for reading in readings)


def _meter_fit(text, book, alternatives):
    if not book:
        return None
    try:
        options = [common.prosody.lookup_readings(book, char)[0] for char in text]
        errors, _review = common.prosody.inspect_line(text, options, alternatives, 1)
        return not errors
    except Exception:  # 未收字或读音异常时仅标注不可判，不中断
        return None


def _add_rows(rows, seen, source):
    for row in source:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        rows.append(row)


def _fetch_pool(corpus, char_len, book, groups, polarities, words):
    """按 (char_len, rhyme) 有界召回一池真实原句。"""
    rows, seen = [], set()
    chars = _rhyme_chars(book, tuple(sorted(groups)), polarities) if (book and groups) else ()
    if chars:
        for offset in range(0, min(len(chars), _CHUNK * _MAX_CHUNKS), _CHUNK):
            chunk = chars[offset:offset + _CHUNK]
            placeholders = ",".join("?" for _ in chunk)
            extra = f"substr(l.text,-1,1) IN ({placeholders})"
            if words:
                _add_rows(rows, seen, corpus.rows(length=char_len, words=words, extra=extra,
                                                  params=tuple(chunk), limit=_POOL_LIMIT))
            _add_rows(rows, seen, corpus.rows(length=char_len, extra=extra,
                                              params=tuple(chunk), limit=_POOL_LIMIT))
            if len(rows) >= _POOL_LIMIT:
                break
    else:
        if words:
            _add_rows(rows, seen, corpus.rows(length=char_len, words=words, limit=_POOL_LIMIT))
        _add_rows(rows, seen, corpus.rows(length=char_len, limit=_POOL_LIMIT))
    return rows[: _POOL_LIMIT], len(chars)


def _lines_for_slot(pool, slot, book, groups, parsed, blueprint, lines_per_slot):
    is_rhyme = slot["is_rhyme"]
    chars = blueprint["forbidden_chars"]
    terms = blueprint["forbidden_terms"]
    scored = []
    for row in pool:
        text = row["text"]
        if _is_forbidden(text, chars, terms):
            continue
        rhyme_ok = _rhyme_match(text, book, groups) if is_rhyme and groups else None
        hits = _cue_hits(text, parsed, slot["slot"])
        scored.append((hits, rhyme_ok, row))
    scored.sort(key=lambda item: (-item[0], 0 if item[1] is True else 1, item[2]["id"]))

    candidates = scored[: max(lines_per_slot * 3, lines_per_slot + 5)]
    annotated = []
    for hits, rhyme_ok, row in candidates:
        fit = _meter_fit(row["text"], book, slot["tone_alternatives"])
        annotated.append({
            "text": row["text"],
            "author": row["author"],
            "title": row["title"],
            "line_id": row["id"],
            "work_id": row["work"],
            "dynasty": row["dynasty"],
            "genre": row["genre"],
            "meter_fit": fit,
            "rhyme_match": rhyme_ok,
            "cue_hits": hits,
            "provenance": "VERBATIM_CORPUS",
        })
    annotated.sort(key=lambda item: (0 if item["meter_fit"] is True else 1,
                                     -item["cue_hits"],
                                     0 if item["rhyme_match"] is True else 1,
                                     item["line_id"]))

    lines, seen_text = [], set()
    for item in annotated:
        if item["text"] in seen_text:
            continue
        seen_text.add(item["text"])
        lines.append(item)
        if len(lines) >= lines_per_slot:
            break
    return lines


def _corpus_cloud(seed, blueprint, lines_per_slot):
    parsed, words = _parse_cues(blueprint.get("cues"))
    effective = {int(key): value for key, value in blueprint["effective_rhyme_groups"].items()}
    locked = {entry["slot"] for entry in blueprint["user_seed_lines"]}

    group_slots = defaultdict(list)
    group_meta = {}
    for slot in blueprint["slots"]:
        if slot["slot"] in locked:
            continue
        groups = tuple(effective.get(slot["rhyme_group_idx"], [])) if slot["is_rhyme"] else ()
        key = (slot["char_len"], bool(slot["is_rhyme"]), groups)
        group_slots[key].append(slot)
        group_meta[key] = {
            "char_len": slot["char_len"],
            "is_rhyme": bool(slot["is_rhyme"]),
            "rhyme_groups": list(groups),
        }

    slot_output = {str(slot["slot"]): {
        "slot": slot["slot"],
        "unit_label": slot["unit_label"],
        "char_len": slot["char_len"],
        "is_rhyme": slot["is_rhyme"],
        "rhyme_group_idx": slot["rhyme_group_idx"],
        "rhyme_groups": list(effective.get(slot["rhyme_group_idx"], [])) if slot["is_rhyme"] else [],
        "locked": slot["slot"] in locked,
        "locked_seed": slot["locked_seed"],
        "lines": [],
    } for slot in blueprint["slots"]}

    groups_report = []
    total = 0
    with common.Corpus() as corpus:
        for key, slots in group_slots.items():
            char_len, is_rhyme, groups = key
            polarities = ()
            if is_rhyme and groups:
                polarities = _polarities(slots[0])
            pool, rhyme_char_count = _fetch_pool(
                corpus, char_len, blueprint["book"], groups, polarities, words)
            for slot in slots:
                lines = _lines_for_slot(
                    pool, slot, blueprint["book"], groups, parsed, blueprint, lines_per_slot)
                slot_output[str(slot["slot"])]["lines"] = lines
                total += len(lines)
            groups_report.append({
                **group_meta[key],
                "polarities": list(polarities),
                "slots": [slot["slot"] for slot in slots],
                "pool": len(pool),
                "rhyme_chars": rhyme_char_count,
            })

    return {
        "provenance": "VERBATIM_CORPUS",
        "lines_per_slot": lines_per_slot,
        "query_group_count": len(group_slots),
        "total_lines": total,
        "groups": groups_report,
        "slots": slot_output,
    }


# ---------------------------------------------------------------------------
# L1 源 2：意象与避熟套云
# ---------------------------------------------------------------------------
def _mining_query_text(seed, blueprint, parsed):
    parts = [blueprint.get("scene"), blueprint.get("emotion")]
    parts.extend(entry["text"] for entry in blueprint["user_seed_lines"])
    for groups in parsed.values():
        for expansion in groups:
            parts.append(expansion[0])
    text = " ".join(str(part) for part in parts if part)
    return text or "秋月江天"


def _mining_hints(seed, blueprint, parsed):
    try:
        mining = _mining_module()
    except Exception as exc:  # 数据库或模块缺失时透明降级
        return {"layer": "STATISTICAL_HINT", "error": f"mining 不可用：{exc}"}
    text = _mining_query_text(seed, blueprint, parsed)
    hints = {
        "layer": "STATISTICAL_HINT",
        "query_text": text,
        "notice": getattr(mining, "NOTICE", "统计仅供熟套提醒与拓展线索。"),
        "source_db": "round4/mining/wenxin_knowledge.sqlite3",
        "cliche": None,
        "pivot": None,
        "author": None,
    }
    try:
        with mining.QueryEngine() as engine:
            hints["cliche"] = engine.query("cliche", text=text, limit=5)["data"]
            if blueprint["form"] in POEM_STRUCTURAL_QUERY:
                hints["pivot"] = engine.query("pivot", form=blueprint["form"], limit=5)["data"]
            author = seed.get("style_author")
            if author:
                try:
                    hints["author"] = engine.query("author", name=author, limit=5)["data"]
                except Exception as exc:
                    hints["author"] = {"error": str(exc), "requested_name": author}
    except Exception as exc:
        hints["error"] = str(exc)
    return hints


# ---------------------------------------------------------------------------
# L1 源 3：知识卡范例骨架云
# ---------------------------------------------------------------------------
def _gate_query(seed, blueprint, parsed):
    parts = []
    if blueprint["is_gexing"]:
        parts.append(GEXING_STRUCTURAL_QUERY)
    elif blueprint["is_ci"]:
        parts.append(_tune_name(blueprint["form"]))
        parts.append(CI_TWO_STANZA_QUERY if _stanza_split(blueprint["form"]) > 0
                     else CI_ONE_STANZA_QUERY)
    else:
        parts.append(POEM_STRUCTURAL_QUERY.get(blueprint["form"], ""))
    parts.extend([blueprint.get("scene"), blueprint.get("emotion")])
    for groups in parsed.values():
        for expansion in groups:
            parts.append(expansion[0])
    parts.extend(entry["text"] for entry in blueprint["user_seed_lines"])
    return " ".join(str(part) for part in parts if part).strip() or blueprint["form"]


def _knowledge_cards(seed, blueprint, parsed):
    try:
        route = _route_module()
    except Exception as exc:
        return {"gate": "UNAVAILABLE", "error": f"route_gate 不可用：{exc}"}
    query = _gate_query(seed, blueprint, parsed)
    try:
        result = route.gate(query, top=2, include_card=True)
    except Exception as exc:
        return {"gate": "ERROR", "query": query, "error": str(exc)}
    return {
        "query": query,
        "gate": result["gate"],
        "task_mode": result["task_mode"],
        "top_score": result["top_score"],
        "struct_evidence_min": result.get("struct_evidence_min"),
        "selected": result["selected"],
        "candidates": result["candidates"],
        "register_guard": result.get("register_guard"),
        "card": result.get("card"),
    }


# ---------------------------------------------------------------------------
# 编排
# ---------------------------------------------------------------------------
def mine_cloud(seed, lines_per_slot=20):
    """L1：三源离线素材云召回，返回结构化 cloud_brief。"""
    if not isinstance(lines_per_slot, int) or isinstance(lines_per_slot, bool) or lines_per_slot < 1:
        raise ValueError("lines_per_slot 必须是正整数。")
    started = time.perf_counter()
    blueprint = build_blueprint(seed)
    parsed, _words = _parse_cues(blueprint.get("cues"))

    corpus_cloud = _corpus_cloud(seed, blueprint, lines_per_slot)
    mining_hints = _mining_hints(seed, blueprint, parsed)
    knowledge_cards = _knowledge_cards(seed, blueprint, parsed)

    return {
        "engine": ENGINE,
        "requested_form": blueprint["requested_form"],
        "blueprint": blueprint,
        "corpus_line_cloud": corpus_cloud,
        "mining_hints": mining_hints,
        "knowledge_cards": knowledge_cards,
        "provenance_policy": PROVENANCE_POLICY,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_seed(path):
    data = Path(path).read_text(encoding="utf-8-sig")
    seed = json.loads(data)
    if not isinstance(seed, dict):
        raise ValueError("seed 文件必须是 JSON 对象。")
    return seed


def main(argv=None):
    parser = argparse.ArgumentParser(description="文心 R7-W1 种子蓝图与三源素材云召回")
    parser.add_argument("--seed", required=True, help="种子 JSON 文件路径")
    parser.add_argument("--out", help="输出 JSON 文件路径（缺省打印到标准输出）")
    parser.add_argument("--lines-per-slot", type=int, default=20, help="每个未锁定句位召回原句数上限")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        seed = _load_seed(args.seed)
        brief = mine_cloud(seed, lines_per_slot=args.lines_per_slot)
    except (OSError, ValueError) as exc:
        parser.exit(3, f"{exc}\n")

    text = json.dumps(brief, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        sys.stderr.write(f"wrote {args.out} ({len(text)} chars)\n")
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
