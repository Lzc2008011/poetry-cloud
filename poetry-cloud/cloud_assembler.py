"""L2 句/联级诗云确定性拼装器：0 Token 组合大浪淘沙与多路线拼装。

输入是一份 ``cloud_pool``（句位候选、可选联位候选、用户种子、禁字禁词、
线索与韵部约束）；输出是经过四道硬筛的完整初稿轨迹（T1/T2/T3）与每个句位
存活下来的精品句云抽屉。全程纯 Python 3.10+ 标准库、确定性、可复现。

四道硬筛
--------
1. 禁字禁词（繁简异体等价比较）、句长、``USER_SEED`` 锁定；
2. 整篇 ``form/check.py`` 格律与押韵校验：近体诗自动匹配仄起/平起与首句
   入韵/不入韵，词牌严格依 ``form/patterns.json``，歌行检句数与至少一次换韵；
3. ``form/lint.py`` 洁净度硬滤：high 级无意识实词重字、律诗同联重字、重韵。
   默认 ``max_lint_high=0``；无严格解时回退到最小违规集并显式标记
   ``lint_relaxed=True``；
4. 时空/季节与主题连贯：跨句季节/昼夜硬撞车、主题域偏移与异域场景冲突。

多路线择优不依赖单一黑盒总分：对全部硬合规组合计算透明多维特征
（``lint_advisory_count``、``lexical_diversity``、``theme_coherence``、
``axis_signature``、``provenance_mix``、``cue_coverage``），再以多目标
轮转与开放句位差异阈值挑出互异初稿。

只读依赖：``form/check.py``、``form/lint.py``、``form/patterns.json``；
不修改任何既有文件，不创建语料库或派生数据。

CLI::

    python -X utf8 -B poetry-cloud/cloud_assembler.py --pool pool.json \
        [--out assembled.json] [--top-k 3] [--beam-width 64] [--max-lint-high 0]
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import importlib.util
import json
import math
from pathlib import Path
import re
import sys
from time import perf_counter

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def _find_form_dir() -> Path:
    """Repo layout first; portable skill-bundle layouts as read-only fallbacks."""
    for candidate in (ROOT / "form", HERE / "form",
                      HERE / "references" / "form", ROOT / "references" / "form"):
        if (candidate / "check.py").is_file() and (candidate / "lint.py").is_file():
            return candidate
    return ROOT / "form"


FORM_DIR = _find_form_dir()


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载模块：{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


# form/check.py 是格律与韵书的唯一真源。lint.py 在导入时执行
# ``from check import ...``，因此临时把同一个模块对象注册为 ``check``，
# 导入完成后恢复，避免污染宿主进程里可能已有的同名模块。
PROSODY = _load_module("wenxin_cloud_assembler_check", FORM_DIR / "check.py")
_previous_check = sys.modules.get("check")
sys.modules["check"] = PROSODY
try:
    LINT = _load_module("wenxin_cloud_assembler_lint", FORM_DIR / "lint.py")
finally:
    if _previous_check is None:
        sys.modules.pop("check", None)
    else:
        sys.modules["check"] = _previous_check


ALLOWED_PROVENANCE = (
    "USER_SEED",
    "VERBATIM_CORPUS",
    "ADAPTED_SYNTAX",
    "DERIVED_ORIGINAL",
)
PROVENANCE_SET = frozenset(ALLOWED_PROVENANCE)
LONG_FORMS = frozenset(getattr(LINT, "LONG_FORMS", ()))
SEARCH_SCOPE = (
    "有界束搜索：理论组合按句位/联位候选数相乘；束宽内逐层剪枝，"
    "空轨迹不代表全空间无解。所有过滤规则均为确定性编辑启发式。"
)


# ---------------------------------------------------------------------------
# 繁简/异体等价比较（只用于禁字禁词与线索匹配，绝不改写正文）
# ---------------------------------------------------------------------------

def _canonical_char(char: str) -> str:
    return LINT.canonical_char(char)


def _canonical_text(text: str) -> str:
    return "".join(_canonical_char(char) for char in text)


# ---------------------------------------------------------------------------
# 线索
# ---------------------------------------------------------------------------

def _parse_cues(raw) -> dict[str, list[str]]:
    """Accept ``'1:秋,any:月,舟'``, a list of such tokens, or a slot dict."""
    groups: dict[str, list[str]] = defaultdict(list)
    if not raw:
        return groups
    if isinstance(raw, dict):
        items = []
        for key, value in raw.items():
            values = value if isinstance(value, (list, tuple)) else [value]
            for word in values:
                items.append((str(key), str(word)))
    else:
        tokens = raw if isinstance(raw, (list, tuple)) else re.split(r"[,，;；]", str(raw))
        items = []
        for token in tokens:
            token = str(token).strip()
            if not token:
                continue
            key, sep, word = token.partition(":")
            if not sep:
                key, word = "any", token
            items.append((key, word))
    for key, word in items:
        key, word = key.strip(), word.strip()
        if not word:
            raise ValueError("线索词不能为空。")
        if key != "any":
            if not key.isdigit() or int(key) < 1:
                raise ValueError("线索句位须为正整数或 any。")
            key = str(int(key))
        groups[key].append(word)
    return groups


def _cue_hit(text: str, word: str) -> bool:
    return _canonical_text(word) in _canonical_text(text)


def _cue_value(text: str, cues: dict[str, list[str]], slot: int) -> float:
    groups = cues.get("any", []) + cues.get(str(slot), [])
    if not groups:
        return 0.0
    return sum(1 for word in groups if _cue_hit(text, word)) / len(groups)


def _cue_exempt_pairs(cues: dict[str, list[str]]) -> set[frozenset[str]]:
    seasons, times = set(), set()
    for words in cues.values():
        for word in words:
            word_seasons, word_times = _line_signature(word)
            seasons |= word_seasons
            times |= word_times
    exempt = set()
    for first, second in SEASON_CONFLICTS:
        if first in seasons and second in seasons:
            exempt.add(frozenset((first, second)))
    for first, second in TIME_CONFLICTS:
        if first in times and second in times:
            exempt.add(frozenset((first, second)))
    return exempt


# ---------------------------------------------------------------------------
# 时空/季节硬冲突（规则与 poetry-cloud/cento_search.py 保持一致）
# ---------------------------------------------------------------------------

SEASON_GROUPS = {
    "春": ("春", "桃", "桃李", "杏", "梨", "燕", "鶯", "莺", "杜鵑", "杜鹃", "芳菲"),
    "夏": ("夏", "荷", "蓮", "莲", "蟬", "蝉", "榴", "藕"),
    "秋": ("秋", "菊", "桂", "楓", "枫", "茱萸", "重陽", "重阳"),
    "冬": ("冬", "雪", "冰", "霜", "臘", "腊"),
}
SEASON_CONFLICTS = (("春", "冬"), ("夏", "冬"))
TIME_GROUPS = {
    "晝": ("朝", "晨", "曉", "晓", "晝", "昼", "旭", "平明", "天明", "日出", "清晨", "早晨"),
    "夜": ("夜", "宵", "更漏", "漏盡", "漏尽", "漏聲", "漏声", "銅漏", "铜漏", "玉漏",
           "夜半", "三更", "五更", "殘更", "残更", "深更", "寒更"),
}
TIME_CONFLICTS = (("晝", "夜"),)
MASKED_TERMS = (
    "南朝", "六朝", "前朝", "本朝", "朝廷", "朝野", "王朝", "皇朝", "國朝", "国朝",
    "當朝", "当朝", "朝士", "朝臣", "朝政", "朝中", "朝堂", "朝市",
    "燕山", "燕然", "燕京", "燕臺", "燕台",
    "不曉", "不晓", "知曉", "知晓", "曉得", "晓得",
)
SIGNATURE_MASKS = MASKED_TERMS + ("千秋", "萬秋", "万秋", "春秋")

# 场景域与跨域冲突，参照 cento_search.py 的轻量连贯层；只作拼装剪枝启发式，
# 不是对单句原文的语义终判。
SCENE_DOMAINS = {
    "山林泉石": tuple("山峰嶺岭巖岩谷壑丘岫崖洞窟松竹林徑径苔石澗涧泉溪潭瀑嵐岚陂隴陇"),
    "秋令": ("秋", "楓", "枫", "菊", "桂", "茱萸", "重陽", "重阳", "中秋", "霜",
             "西風", "西风", "金風", "金风"),
    "夜月": ("夜", "宵", "更漏", "漏盡", "漏尽", "月", "星", "燭", "烛", "燈", "灯"),
    "春景芳菲": ("春", "桃", "杏", "梨", "海棠", "牡丹", "芍藥", "芍药", "芳菲", "柳絮",
                 "東風", "东风"),
    "冬雪": ("冬", "雪", "冰", "臘", "腊", "寒梅"),
    "江河水域": tuple("江河湖海水波浪濤涛潮汐浦渚渡津舟船帆棹槳桨"),
    "獨行羈旅": tuple("獨独孤客旅歸归愁寂幽驛驿途羈羁"),
    "田園閒居": ("田", "園", "园", "農", "农", "耕", "樵", "牧", "桑", "麻",
                 "閒", "闲", "居", "村", "舍", "籬", "篱"),
    "水鄉荷塘": ("荷", "蓮", "莲", "芙蓉", "菱", "藕", "芰荷", "菡萏",
                 "採蓮", "采莲", "蓮舟", "莲舟", "菱歌", "水鄉", "水乡"),
    "宮廷宴樂": ("宮殿", "宫殿", "宮闕", "宫阙", "金殿", "玉階", "玉阶", "金鑾", "金銮",
                 "御筵", "御宴", "御溝", "御沟", "笙歌", "歌舞", "畫堂", "画堂",
                 "珠簾", "珠帘", "羅帳", "罗帐", "金樽", "玉杯", "綺席", "绮席",
                 "龍樓", "龙楼", "鳳闕", "凤阙", "帝城", "帝都", "京華", "京华",
                 "丹墀", "宮娥", "宫娥", "宮人", "宫人", "御苑", "上林"),
    "邊塞烽火": ("邊塞", "边塞", "邊關", "边关", "邊城", "边城", "塞上", "塞外",
                 "烽火", "烽煙", "烽烟", "烽戍", "胡塵", "胡尘", "胡馬", "胡马", "胡笳",
                 "將軍", "将军", "鐵馬", "铁马", "戰馬", "战马", "干戈", "沙場", "沙场",
                 "玉門", "玉门", "樓蘭", "楼兰", "戍鼓", "戍樓", "戍楼", "征戰", "征战",
                 "弓刀", "金戈", "關山", "关山", "陰山", "阴山", "輪臺", "轮台"),
    "送別離情": ("送", "別", "别", "離", "离", "餞", "饯", "長亭", "长亭", "短亭",
                 "折柳", "陽關", "阳关", "渭城", "南浦", "銷魂", "销魂"),
}
DOMAIN_CONFLICTS = frozenset({
    frozenset(("秋令", "春景芳菲")),
    frozenset(("秋令", "水鄉荷塘")),
    frozenset(("冬雪", "春景芳菲")),
    frozenset(("冬雪", "水鄉荷塘")),
    frozenset(("山林泉石", "宮廷宴樂")),
    frozenset(("山林泉石", "邊塞烽火")),
    frozenset(("田園閒居", "宮廷宴樂")),
    frozenset(("田園閒居", "邊塞烽火")),
})
SCENE_MASKS = MASKED_TERMS + (
    "千秋", "萬秋", "万秋", "春秋", "一日三秋", "夜郎", "月氏", "月支",
)


def _masked(text: str, terms=MASKED_TERMS) -> str:
    for term in terms:
        if term in text:
            text = text.replace(term, "　" * len(term))
    return text


@lru_cache(maxsize=None)
def _line_signature(text: str):
    masked = _masked(text, SIGNATURE_MASKS)
    seasons = frozenset(
        name for name, terms in SEASON_GROUPS.items()
        if any(term in masked for term in terms)
    )
    times = frozenset(
        name for name, terms in TIME_GROUPS.items()
        if any(term in masked for term in terms)
    )
    return seasons, times


@lru_cache(maxsize=None)
def _scene_domains(text: str) -> frozenset[str]:
    if not text:
        return frozenset()
    masked = _masked(text, SCENE_MASKS)
    return frozenset(
        name for name, terms in SCENE_DOMAINS.items()
        if any(term in masked for term in terms)
    )


def _conflict_pairs(signatures, exempt) -> tuple[str, str] | None:
    """Return the first cross-line season/time conflict, if any.

    A conflict requires the two groups to come from different source lines.
    If one attested line itself contains both groups, that pair is exempt.
    """
    for family, pairs in ((0, SEASON_CONFLICTS), (1, TIME_CONFLICTS)):
        present = [signature[family] for signature in signatures]
        for first, second in pairs:
            if frozenset((first, second)) in exempt:
                continue
            has_first = [index for index, groups in enumerate(present) if first in groups]
            has_second = [index for index, groups in enumerate(present) if second in groups]
            if not has_first or not has_second:
                continue
            if any(a == b for a in has_first for b in has_second):
                continue
            return first, second
    return None


def _lines_exempt_pairs(texts) -> set[frozenset[str]]:
    """Locked lines that collectively name both sides exempt that pair."""
    exempt = set()
    signatures = [_line_signature(text) for text in texts]
    for family, pairs in ((0, SEASON_CONFLICTS), (1, TIME_CONFLICTS)):
        present = set().union(*(signature[family] for signature in signatures)) if signatures else set()
        for first, second in pairs:
            if first in present and second in present:
                exempt.add(frozenset((first, second)))
    return exempt


def _off_topic_domains(text: str, theme_domains: frozenset[str]) -> frozenset[str]:
    if not theme_domains:
        return frozenset()
    domains = _scene_domains(text)
    hits = set()
    for domain in domains:
        if domain in theme_domains:
            continue
        for theme_domain in theme_domains:
            if (frozenset((theme_domain, domain)) in DOMAIN_CONFLICTS
                    and theme_domain not in domains):
                hits.add(domain)
                break
    return frozenset(hits)


def _build_theme(cue_words, seed_texts) -> dict:
    domains, seasons, times = set(), set(), set()
    for text in list(cue_words) + list(seed_texts):
        domains |= _scene_domains(text)
        season_groups, time_groups = _line_signature(text)
        seasons |= season_groups
        times |= time_groups
    return {
        "domains": frozenset(domains),
        "seasons": frozenset(seasons),
        "times": frozenset(times),
    }


def _theme_coherence(texts, theme_domains: frozenset[str]) -> float:
    """Transparent 0.45/0.35/0.20 theme-link, adjacency, closing score."""
    if not texts:
        return 0.0
    domains = [_scene_domains(text) for text in texts]
    if len(texts) > 1:
        adjacent = [len(first & second) / max(1, len(first | second))
                    for first, second in zip(domains, domains[1:])]
        adjacency = sum(adjacent) / len(adjacent)
        prior = set().union(*domains[:-1])
        closing = 1.0 if (domains[-1] & prior) or (domains[-1] & theme_domains) else 0.0
    else:
        adjacency, closing = 0.0, 1.0
    if theme_domains:
        linked = sum(1 for domain in domains if domain & theme_domains) / len(domains)
        score = 0.45 * linked + 0.35 * adjacency + 0.20 * closing
    else:
        score = 0.50 * adjacency + 0.50 * closing
    if len(texts) > 1 and not closing:
        score -= 0.10
    return round(max(-1.0, min(1.0, score)), 6)


# ---------------------------------------------------------------------------
# 体式解析与输入规范化
# ---------------------------------------------------------------------------

def _resolve_form(form, variant):
    if not isinstance(form, str) or not form.strip():
        raise ValueError("cloud_pool.form 必须是非空字符串。")
    form = form.strip()
    if variant is not None and not isinstance(variant, str):
        raise ValueError("cloud_pool.variant 必须是字符串。")
    variant = variant.strip() if isinstance(variant, str) and variant.strip() else None

    if form in LONG_FORMS:
        return {
            "kind": "long", "form": form, "check_form": form, "lint_form": form,
            "book": None, "recipes": {}, "variant": None,
            "variant_requested": None,
        }

    def pick_variant(variants, requested):
        if requested is None:
            return None
        if requested in variants:
            return requested
        matches = [name for name in variants if name.endswith("/" + requested)
                   or name.endswith(requested)]
        if len(matches) == 1:
            return matches[0]
        raise ValueError(f"未知谱式：{requested}")

    if form in PROSODY.POEMS:
        book, variants = PROSODY.layouts(form)
        chosen = pick_variant(variants, variant)
        recipes = {chosen: variants[chosen]} if chosen else variants
        return {
            "kind": "poem", "form": form, "check_form": form, "lint_form": form,
            "book": book, "recipes": recipes, "variant": chosen,
            "variant_requested": chosen if variant is not None else None,
        }

    if form in PROSODY.PATTERNS:
        book, variants = PROSODY.layouts(form)
        chosen = form
        if variant is not None:
            matches = [name for name in variants
                       if name == variant or name.split("/")[-1] == variant
                       or name.endswith("/" + variant)]
            if not matches:
                raise ValueError(f"未知谱式：{variant}")
            chosen = matches[0]
        recipes = {chosen: variants[chosen]}
        return {
            "kind": "ci", "form": chosen, "check_form": chosen, "lint_form": chosen,
            "book": book, "recipes": recipes, "variant": chosen,
            # 词体只有一个谱式；完整名同时用于 form/check.py 的候选匹配。
            "variant_requested": chosen,
        }

    names = [name for name in PROSODY.PATTERNS if name.split("/")[0] == form]
    if variant is not None:
        names = [name for name in names
                 if name == f"{form}/{variant}" or name.split("/")[-1] == variant]
    if not names:
        raise ValueError(
            f"未知体式「{form}」：请用五绝、七绝、五律、七律、歌行，"
            "或 patterns.json 中的具体词体。"
        )
    if len(names) != 1:
        raise ValueError(
            f"词牌「{form}」有多个谱式，请用 variant 指定：{'、'.join(names)}"
        )
    chosen = names[0]
    book, variants = PROSODY.layouts(chosen)
    return {
        "kind": "ci", "form": chosen, "check_form": chosen, "lint_form": chosen,
        "book": book, "recipes": {chosen: variants[chosen]}, "variant": chosen,
        "variant_requested": chosen,
    }


def _normalise_line(value, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where} 必须是非空字符串。")
    try:
        parts = PROSODY.split_text(value)
    except ValueError as exc:
        raise ValueError(f"{where} 含非法字符：{exc}") from exc
    if len(parts) != 1 or parts[0] != value:
        raise ValueError(f"{where} 必须是单句汉字，不含标点或空白：{value!r}")
    return value


def _normalise_forbidden_chars(raw) -> frozenset[str]:
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        items = re.split(r"[,，;；]", raw) if re.search(r"[,，;；]", raw) else list(raw)
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    else:
        raise ValueError("forbidden_chars 必须是字符串或字符串数组。")
    result = set()
    for item in items:
        if not isinstance(item, str):
            raise ValueError("forbidden_chars 的每一项必须是字符串。")
        item = item.strip()
        if not item:
            continue
        for char in item:
            result.add(_canonical_char(char))
    return frozenset(result)


def _normalise_forbidden_terms(raw) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = re.split(r"[,，;；]", raw)
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    else:
        raise ValueError("forbidden_terms 必须是字符串或字符串数组。")
    result = []
    for item in items:
        if not isinstance(item, str):
            raise ValueError("forbidden_terms 的每一项必须是字符串。")
        item = item.strip()
        if not item:
            continue
        result.append(_canonical_text(item))
    return tuple(dict.fromkeys(result))


def _forbidden_hit(text: str, chars: frozenset[str], terms: tuple[str, ...]) -> bool:
    if not chars and not terms:
        return False
    canonical = _canonical_text(text)
    if any(char in canonical for char in chars):
        return True
    return any(term in canonical for term in terms)


def _line_meta(raw, slot: int, default_id: str) -> dict:
    if not isinstance(raw, dict):
        raise ValueError(f"句位 {slot} 的候选必须是对象。")
    candidate_id = raw.get("id")
    if candidate_id is None or candidate_id == "":
        candidate_id = default_id
    elif not isinstance(candidate_id, str):
        raise ValueError(f"候选 id 必须是字符串：{candidate_id!r}")
    text = _normalise_line(raw.get("text"), f"句位 {slot} 候选 {candidate_id} 的 text")
    provenance = raw.get("provenance")
    if not isinstance(provenance, str) or provenance not in PROVENANCE_SET:
        raise ValueError(
            f"候选 {candidate_id} 的 provenance 必须是 "
            + "、".join(ALLOWED_PROVENANCE) + f"；收到 {provenance!r}"
        )
    axis = raw.get("axis", "未标注")
    if not isinstance(axis, str) or not axis.strip():
        axis = "未标注"
    source_ref = raw.get("source_ref", "")
    note = raw.get("note", "")
    if source_ref is None:
        source_ref = ""
    elif not isinstance(source_ref, str):
        source_ref = str(source_ref)
    if note is None:
        note = ""
    elif not isinstance(note, str):
        note = str(note)
    return {
        "id": candidate_id,
        "text": text,
        "provenance": provenance,
        "axis": axis.strip(),
        "source_ref": source_ref,
        "note": note,
        "slot": slot,
        "locked": False,
        "pair_id": None,
    }


def _pair_meta(raw, start: int, default_id: str) -> dict:
    if not isinstance(raw, dict):
        raise ValueError(f"联位 {start}-{start + 1} 的候选必须是对象。")
    candidate_id = raw.get("id")
    if candidate_id is None or candidate_id == "":
        candidate_id = default_id
    elif not isinstance(candidate_id, str):
        raise ValueError(f"联位候选 id 必须是字符串：{candidate_id!r}")
    lines = raw.get("lines")
    if not isinstance(lines, (list, tuple)) or len(lines) != 2:
        raise ValueError(f"联位候选 {candidate_id} 的 lines 必须正好两句。")
    provs = raw.get("provenance")
    if isinstance(provs, (list, tuple)):
        if len(provs) != 2:
            raise ValueError(f"联位候选 {candidate_id} 的 provenance 必须是一或两项。")
        provs = list(provs)
    else:
        provs = [provs, provs]
    axis = raw.get("axis", "未标注")
    source_ref = raw.get("source_ref", "")
    note = raw.get("note", "")
    metas = []
    for offset, text in enumerate(lines):
        item = {
            "id": candidate_id,
            "text": text,
            "provenance": provs[offset],
            "axis": axis,
            "source_ref": source_ref,
            "note": note,
        }
        meta = _line_meta(item, start + offset, f"{candidate_id}-{offset + 1}")
        meta["pair_id"] = candidate_id
        metas.append(meta)
    return {
        "id": candidate_id,
        "lines": metas,
        "provenance": [meta["provenance"] for meta in metas],
        "axis": metas[0]["axis"],
        "source_ref": metas[0]["source_ref"],
        "note": metas[0]["note"],
        "start": start,
    }


def _normalise_seeds(raw, slot_count: int, slot_widths: dict[int, set[int]]):
    seeds: dict[int, dict] = {}
    if raw is None:
        return seeds
    if not isinstance(raw, (list, tuple)):
        raise ValueError("user_seed_lines 必须是数组。")
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError("user_seed_lines 的每一项必须是对象。")
        slot = item.get("slot")
        if isinstance(slot, str) and slot.strip().isdigit():
            slot = int(slot.strip())
        if isinstance(slot, bool) or not isinstance(slot, int) or not 1 <= slot <= slot_count:
            raise ValueError(f"USER_SEED 句位无效：{slot!r}")
        text = _normalise_line(item.get("text"), f"第 {slot} 句 USER_SEED")
        mode = item.get("lock_mode")
        if isinstance(mode, str):
            mode = mode.strip().lower()
        if mode not in ("exact", "adaptable"):
            raise ValueError(f"第 {slot} 句 USER_SEED 的 lock_mode 必须是 exact 或 adaptable。")
        widths = slot_widths.get(slot)
        if widths and len(text) not in widths:
            raise ValueError(
                f"第 {slot} 句 USER_SEED 字数 {len(text)} 与句位要求的 "
                f"{sorted(widths)} 不符；无法在不篡改的前提下拼装。"
            )
        candidate = {
            "id": f"SEED-{slot}",
            "text": text,
            "provenance": "USER_SEED",
            "axis": "用户锁定" if mode == "exact" else "用户种子",
            "source_ref": "user_seed_lines",
            "note": f"lock_mode={mode}",
            "slot": slot,
            "locked": mode == "exact",
            "pair_id": None,
        }
        previous = seeds.get(slot)
        if previous is None:
            seeds[slot] = {"text": text, "lock_mode": mode, "meta": candidate}
            continue
        if previous["text"] != text:
            raise ValueError(f"第 {slot} 句存在冲突的 USER_SEED。")
        if mode == "exact" and previous["lock_mode"] != "exact":
            seeds[slot] = {"text": text, "lock_mode": mode, "meta": candidate}
        elif mode == "exact":
            previous["lock_mode"] = "exact"
            previous["meta"]["locked"] = True
            previous["meta"]["axis"] = "用户锁定"
    return seeds


def _normalise_slot_candidates(raw, slot_count: int) -> dict[int, list[dict]]:
    result = {slot: [] for slot in range(1, slot_count + 1)}
    if raw is None:
        return result
    if not isinstance(raw, dict):
        raise ValueError("slot_candidates 必须是对象。")
    for key, items in raw.items():
        try:
            slot = int(key)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"slot_candidates 的句位键无效：{key!r}") from exc
        if not 1 <= slot <= slot_count:
            raise ValueError(f"slot_candidates 句位超出谱式：{slot}")
        if not isinstance(items, (list, tuple)):
            raise ValueError(f"句位 {slot} 的候选必须是数组。")
        for index, item in enumerate(items, 1):
            result[slot].append(_line_meta(item, slot, f"S{slot}-{index}"))
    return result


def _normalise_couplets(raw, slot_count: int, kind: str, form: str):
    result: dict[int, list[dict]] = {}
    if not raw:
        return result
    if kind != "poem" or form not in ("五律", "七律"):
        raise ValueError("couplet_candidates 仅适用于五律/七律。")
    if not isinstance(raw, dict):
        raise ValueError("couplet_candidates 必须是对象。")
    covered = set()
    for key, items in raw.items():
        match = re.fullmatch(r"(\d+)-(\d+)", str(key))
        if not match:
            raise ValueError(f"couplet_candidates 键必须是“起-止”句位：{key!r}")
        start, end = int(match.group(1)), int(match.group(2))
        if end != start + 1 or not 1 <= start < slot_count:
            raise ValueError(f"couplet_candidates 联位无效：{key!r}")
        if start in covered or end in covered:
            raise ValueError(f"couplet_candidates 联位重叠：{key!r}")
        if not isinstance(items, (list, tuple)):
            raise ValueError(f"联位 {key} 的候选必须是数组。")
        if not items:
            continue
        metas = []
        for index, item in enumerate(items, 1):
            metas.append(_pair_meta(item, start, f"C{start}{end}-{index}"))
        result[start] = metas
        covered.update((start, end))
    return result


# ---------------------------------------------------------------------------
# 句位/联位装配与逐句预筛
# ---------------------------------------------------------------------------

def _line_options(book: str, text: str):
    return tuple(frozenset(values) for values in PROSODY.options_for(book, [text], {})[0])


@lru_cache(maxsize=None)
def _line_fit(book: str, text: str, patterns: tuple[str, ...]) -> bool:
    errors, _review = PROSODY.inspect_line(text, _line_options(book, text), patterns, 1)
    return not errors


@lru_cache(maxsize=None)
def _rhyme_legal(book: str, text: str, patterns: tuple[str, ...]) -> frozenset:
    expected = {pattern[-1] for pattern in patterns}
    return frozenset(
        (reading.polarity, reading.group)
        for reading in _line_options(book, text)[-1]
        if reading.polarity in expected
    )


def _option_variant_data(lines: list[dict], ctx: dict) -> dict[str, list[tuple]]:
    """Per-variant line fit plus rhyme-slot legality for one option."""
    data = {}
    book = ctx["book"]
    for name, recipe in ctx["recipes"].items():
        patterns = recipe["patterns"]
        fit = True
        for line in lines:
            pats = tuple(PROSODY.alternatives(patterns[line["slot"] - 1]))
            if not _line_fit(book, line["text"], pats):
                fit = False
                break
        if not fit:
            continue
        slot_groups = defaultdict(list)
        for group_index, group in enumerate(recipe["rhymes"]):
            for number in group:
                slot_groups[number].append(group_index)
        infos = []
        for line in lines:
            for group_index in slot_groups.get(line["slot"], ()):
                pats = tuple(PROSODY.alternatives(patterns[line["slot"] - 1]))
                infos.append((
                    group_index,
                    _rhyme_legal(book, line["text"], pats),
                    line["text"][-1],
                    line["slot"],
                ))
        data[name] = infos
    return data


def _single_option(meta: dict, ctx: dict, stats: dict):
    slot = meta["slot"]
    widths = ctx["slot_widths"].get(slot)
    if widths and len(meta["text"]) not in widths:
        stats["width_rejected"] += 1
        return None
    if not meta["locked"] and _forbidden_hit(meta["text"], ctx["forbidden_chars"], ctx["forbidden_terms"]):
        stats["forbidden_rejected"] += 1
        return None
    if meta["locked"] and _forbidden_hit(meta["text"], ctx["forbidden_chars"], ctx["forbidden_terms"]):
        ctx["warnings"].append(
            f"USER_SEED 第{slot}句与禁字禁词冲突；按锁定优先原则保留原句。"
        )
    if ctx["kind"] != "long":
        data = _option_variant_data([meta], ctx)
        if not data:
            stats["prosody_line_rejected"] += 1
            return None
    else:
        data = {}
    return {
        "id": meta["id"],
        "kind": "single",
        "slots": [slot],
        "lines": [meta],
        "variant_rhymes": data,
    }


def _pair_option(pair: dict, ctx: dict, stats: dict):
    lines = []
    for meta in pair["lines"]:
        seed = ctx["seeds"].get(meta["slot"])
        if seed and seed["lock_mode"] == "exact":
            # 锁定句的正文与出处由用户种子决定；保留联位 id 以便审计成对关系。
            locked_meta = dict(seed["meta"])
            locked_meta["pair_id"] = pair["id"]
            locked_meta["slot"] = meta["slot"]
            locked_meta["locked"] = True
            lines.append(locked_meta)
        else:
            lines.append(meta)
    for meta in lines:
        widths = ctx["slot_widths"].get(meta["slot"])
        if widths and len(meta["text"]) not in widths:
            stats["width_rejected"] += 1
            return None
        if not meta["locked"] and _forbidden_hit(
                meta["text"], ctx["forbidden_chars"], ctx["forbidden_terms"]):
            stats["forbidden_rejected"] += 1
            return None
        if meta["locked"] and _forbidden_hit(
                meta["text"], ctx["forbidden_chars"], ctx["forbidden_terms"]):
            ctx["warnings"].append(
                f"USER_SEED 第{meta['slot']}句与禁字禁词冲突；按锁定优先原则保留原句。"
            )
    data = _option_variant_data(lines, ctx) if ctx["kind"] != "long" else {}
    if ctx["kind"] != "long" and not data:
        stats["prosody_line_rejected"] += 1
        return None
    return {
        "id": pair["id"],
        "kind": "couplet",
        "slots": [meta["slot"] for meta in lines],
        "lines": lines,
        "variant_rhymes": data,
    }


def _pair_matches_locks(pair: dict, seeds: dict[int, dict]) -> bool:
    for meta in pair["lines"]:
        seed = seeds.get(meta["slot"])
        if seed and seed["lock_mode"] == "exact" and seed["text"] != meta["text"]:
            return False
    return True


def _split_pair_to_singles(pair: dict) -> list[dict]:
    result = []
    for meta in pair["lines"]:
        clone = dict(meta)
        clone["pair_id"] = pair["id"]
        clone["note"] = (clone["note"] + "；" if clone["note"] else "") + "联位候选拆分"
        result.append(clone)
    return result


def _build_units(slot_candidates, seeds, couplets, ctx, stats):
    slot_count = ctx["slot_count"]
    slot_lists = {slot: list(slot_candidates.get(slot, ())) for slot in range(1, slot_count + 1)}
    for slot, seed in seeds.items():
        if seed["lock_mode"] == "exact":
            slot_lists[slot] = [seed["meta"]]
            ctx["locked_slots"].add(slot)
        else:
            if not any(meta["text"] == seed["text"] for meta in slot_lists[slot]):
                slot_lists[slot].append(seed["meta"])
    pair_options: dict[int, list[dict]] = {}
    for start, pairs in couplets.items():
        compatible = [pair for pair in pairs if _pair_matches_locks(pair, seeds)]
        if compatible:
            if len(compatible) != len(pairs):
                ctx["warnings"].append(
                    f"联位 {start}-{start + 1} 有 {len(pairs) - len(compatible)} "
                    "组候选与 USER_SEED 锁定冲突，已剔除。"
                )
            pair_options[start] = compatible
            continue
        ctx["warnings"].append(
            f"联位 {start}-{start + 1} 的成对候选与 USER_SEED 锁定不兼容，已退回单句候选。"
        )
        for pair in pairs:
            for meta in _split_pair_to_singles(pair):
                if not any(existing["id"] == meta["id"] and existing["text"] == meta["text"]
                           for existing in slot_lists[meta["slot"]]):
                    slot_lists[meta["slot"]].append(meta)

    # 任何拆分回退都不得松动 USER_SEED exact 的逐字锁定。
    for slot, seed in seeds.items():
        if seed["lock_mode"] == "exact":
            slot_lists[slot] = [seed["meta"]]

    units = []
    slot = 1
    while slot <= slot_count:
        if slot in pair_options:
            options = []
            for pair in pair_options[slot]:
                option = _pair_option(pair, ctx, stats)
                if option is not None:
                    options.append(option)
            if not options:
                ctx["warnings"].append(
                    f"联位 {slot}-{slot + 1} 无通过禁字/句长/格律预筛的成对候选，"
                    "已退回单句候选。"
                )
                del pair_options[slot]
                for pair in couplets.get(slot, ()):
                    for meta in _split_pair_to_singles(pair):
                        seed = seeds.get(meta["slot"])
                        if seed and seed["lock_mode"] == "exact":
                            continue
                        if not any(existing["id"] == meta["id"]
                                   and existing["text"] == meta["text"]
                                   for existing in slot_lists[meta["slot"]]):
                            slot_lists[meta["slot"]].append(meta)
                continue
            units.append({
                "kind": "couplet",
                "slots": [slot, slot + 1],
                "raw_count": len(pair_options[slot]),
                "options": options,
            })
            ctx["pair_unit_slots"].append([slot, slot + 1])
            slot += 2
            continue
        options = []
        for meta in slot_lists[slot]:
            option = _single_option(meta, ctx, stats)
            if option is not None:
                options.append(option)
        if not options:
            ctx["warnings"].append(
                f"句位 {slot} 无通过禁字/句长/格律预筛的候选，拼装不可行。"
            )
        units.append({
            "kind": "single",
            "slots": [slot],
            "raw_count": len(slot_lists[slot]),
            "options": options,
        })
        slot += 1
    return units


# ---------------------------------------------------------------------------
# 束搜索
# ---------------------------------------------------------------------------

def _clone_variant(state: dict) -> dict:
    return {
        "shared": dict(state["shared"]),
        "unknown": dict(state["unknown"]),
        "finals": {index: dict(chars) for index, chars in state["finals"].items()},
    }


def _initial_variants(ctx: dict) -> dict:
    variants = {}
    for name, recipe in ctx["recipes"].items():
        count = len(recipe["rhymes"])
        variants[name] = {
            "shared": {index: None for index in range(count)},
            "unknown": {index: False for index in range(count)},
            "finals": {index: {} for index in range(count)},
        }
    return variants


def _initial_state(ctx: dict) -> dict:
    theme = ctx["theme"]
    return {
        "lines": [],
        "variants": _initial_variants(ctx),
        "sigs": [(theme["seasons"], theme["times"])],
        "cue_sum": 0.0,
        "axes": [],
        "char_counts": Counter(),
    }


def _mandatory_pair(recipe: dict, first: int, second: int) -> bool:
    pair = frozenset((first, second))
    return any(frozenset(item) == pair for item in recipe.get("repeats", ()))


def _duplicate_ok(recipe: dict, new_lines: list[dict]) -> bool:
    repeat_destinations = {second for _first, second in recipe.get("repeats", ())}
    seen = {}
    for line in new_lines:
        previous = seen.get(line["text"])
        if previous is not None:
            if line["locked"] or previous["locked"] or line["slot"] in repeat_destinations:
                continue
            return False
        seen[line["text"]] = line
    return True


def _repeats_ok(recipe: dict, new_lines: list[dict]) -> bool:
    index = {line["slot"]: line for line in new_lines}
    for first, second in recipe.get("repeats", ()):
        if second in index:
            if first not in index or index[first]["text"] != index[second]["text"]:
                return False
    return True


def _update_rhyme(state: dict, infos, ctx: dict, recipe: dict) -> bool:
    for group_index, legal, final_char, slot in infos:
        if legal:
            if ctx["rhyme_group"] and group_index == 0 and not any(
                    group == ctx["rhyme_group"] for _polarity, group in legal):
                return False
            current = state["shared"].get(group_index)
            updated = legal if current is None else current & legal
            if not updated:
                return False
            state["shared"][group_index] = updated
        else:
            if ctx["rhyme_group"] and group_index == 0:
                return False
            state["unknown"][group_index] = True
        # form/check.py 对平水韵近体直接把同字韵脚判为“近体重韵字”错误；
        # 词林正韵的重韵交给最终 lint 硬筛，以便 max_lint_high 的显式放宽生效。
        if ctx["book"] == "平水韵":
            previous_slot = state["finals"][group_index].get(final_char)
            if previous_slot is not None:
                if not _mandatory_pair(recipe, previous_slot, slot):
                    return False
            else:
                state["finals"][group_index][final_char] = slot
    for first, second in recipe.get("rhyme_links", ()):
        left = state["shared"].get(first - 1)
        right = state["shared"].get(second - 1)
        if left and right and not ({group for _polarity, group in left}
                                   & {group for _polarity, group in right}):
            return False
    return True


def _advance(state: dict, option: dict, ctx: dict, stats: dict):
    new_lines = state["lines"] + option["lines"]
    for line in option["lines"]:
        if not line["locked"] and _off_topic_domains(line["text"], ctx["theme"]["domains"]):
            stats["theme_domain_pruned"] += 1
            return None
    signatures = state["sigs"] + [_line_signature(line["text"]) for line in option["lines"]]
    if _conflict_pairs(signatures, ctx["exempt_pairs"]) is not None:
        stats["season_time_pruned"] += 1
        return None

    variants = {}
    for name, variant_state in state["variants"].items():
        infos = option["variant_rhymes"].get(name)
        if infos is None:
            continue
        recipe = ctx["recipes"][name]
        if not _duplicate_ok(recipe, new_lines):
            continue
        if not _repeats_ok(recipe, new_lines):
            continue
        updated = _clone_variant(variant_state)
        if not _update_rhyme(updated, infos, ctx, recipe):
            continue
        variants[name] = updated
    if ctx["kind"] != "long" and not variants:
        stats["variant_rhyme_pruned"] += 1
        return None

    char_counts = state["char_counts"].copy()
    for line in option["lines"]:
        for char in line["text"]:
            char_counts[_canonical_char(char)] += 1
    cue_gain = sum(_cue_value(line["text"], ctx["cues"], line["slot"])
                   for line in option["lines"])
    return {
        "lines": new_lines,
        "variants": variants,
        "sigs": signatures,
        "cue_sum": state["cue_sum"] + cue_gain,
        "axes": state["axes"] + [line["axis"] for line in option["lines"]],
        "char_counts": char_counts,
    }


def _beam_score(state: dict):
    repeated = sum(count - 1 for count in state["char_counts"].values() if count > 1)
    return (state["cue_sum"], -repeated, len(set(state["axes"])))


def _beam_key(state: dict):
    parts = []
    for name in sorted(state["variants"]):
        variant = state["variants"][name]
        shared = []
        for index in sorted(variant["shared"]):
            value = variant["shared"][index]
            shared.append((index, tuple(sorted(value)) if value else ()))
        parts.append((name, tuple(shared)))
    return tuple(parts)


def _select_beam(states: list[dict], width: int, stats: dict) -> list[dict]:
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for state in states:
        buckets[_beam_key(state)].append(state)
    ordered = []
    seen_texts = set()
    for key, bucket in buckets.items():
        bucket.sort(key=_beam_score, reverse=True)
        unique = []
        for state in bucket:
            text_key = tuple(line["text"] for line in state["lines"])
            if text_key in seen_texts:
                continue
            seen_texts.add(text_key)
            unique.append(state)
        if unique:
            buckets[key] = unique
            ordered.append((key, unique))
    ordered.sort(key=lambda item: (_beam_score(item[1][0]), repr(item[0])), reverse=True)
    selected = []
    while len(selected) < width:
        progressed = False
        for key, _bucket in ordered:
            if buckets[key]:
                selected.append(buckets[key].pop(0))
                progressed = True
                if len(selected) >= width:
                    break
        if not progressed:
            break
    stats["beam_pruned"] += max(0, len(states) - len(selected))
    return selected


# ---------------------------------------------------------------------------
# 整篇硬筛与特征
# ---------------------------------------------------------------------------

def _check_long(lines: list[dict], ctx: dict):
    count = len(lines)
    if count != ctx["slot_count"]:
        return False, {"reason": "句数不符"}
    rhyme_slots = list(range(2, count + 1, 2))
    if count % 2 == 1 and count >= 3:
        # 歌行末句常入韵；奇数句时补入末句，避免漏掉最后一次换韵。
        rhyme_slots.append(count)
    if len(rhyme_slots) < 2:
        rhyme_slots = list(range(1, count + 1))
    groups, detail = [], []
    for number in rhyme_slots:
        text = lines[number - 1]["text"]
        readings = PROSODY.lookup_readings(ctx["book"], text[-1])[0]
        names = frozenset(reading.group for reading in readings)
        groups.append(names)
        detail.append({"line": number, "char": text[-1], "groups": sorted(names)})
    known = [names for names in groups if names]
    require_change = ctx["form"] in ("歌行", "七言歌行")
    if require_change and len(known) < 2:
        return False, {"reason": "韵脚可考不足两处", "detail": detail}
    if not known:
        return False, {"reason": "韵脚无可考", "detail": detail}
    distinct = set().union(*known)
    changes = sum(
        1 for first, second in zip(groups, groups[1:])
        if first and second and not (first & second)
    )
    if require_change and (len(distinct) < 2 or changes < 1):
        return False, {"reason": "至少须换韵一次", "detail": detail,
                       "distinct_groups": sorted(distinct), "changes": changes}
    if ctx["rhyme_group"]:
        first_group = groups[0] if groups else frozenset()
        if not first_group or ctx["rhyme_group"] not in first_group:
            return False, {"reason": "首韵与 rhyme_group 不符", "detail": detail}
    return True, {
        "checker": "歌行自定义", "rhyme_slots": rhyme_slots,
        "rhyme_groups": [
            {"line": item["line"], "char": item["char"], "groups": item["groups"]}
            for item in detail
        ],
        "distinct_groups": sorted(distinct), "changes": changes,
    }


def _primary_group_ok(lines: list[dict], ctx: dict, variant: str) -> bool:
    recipe = ctx["recipes"][variant]
    group = ctx["rhyme_group"]
    for number in recipe["rhymes"][0]:
        text = lines[number - 1]["text"]
        patterns = tuple(PROSODY.alternatives(recipe["patterns"][number - 1]))
        legal = _rhyme_legal(ctx["book"], text, patterns)
        if not any(name == group for _polarity, name in legal):
            return False
    return True


def _lint_stats(report: dict) -> dict:
    high_content = [item for item in report.get("content_char_repeats", ())
                    if item.get("severity") == "high"]
    couplets = report.get("couplet_checks") or {}
    same_couplet = [item for item in couplets.get("findings", ())
                    if item.get("type") == "same_couplet_repeat"]
    rhymes = report.get("rhyme_repeats", ())
    high_total = len(high_content) + len(same_couplet) + len(rhymes)
    return {
        "advisory_count": len(report.get("advisories", ())),
        "high_content_repeats": len(high_content),
        "same_couplet_repeats": len(same_couplet),
        "rhyme_repeats": len(rhymes),
        "high_total": high_total,
        "lexical_diversity": report.get("lexical_diversity", 0.0),
        "repeat_threshold": report.get("repeat_threshold"),
    }


def _provenance_mix(lines: list[dict]) -> dict[str, int]:
    mix = {label: 0 for label in ALLOWED_PROVENANCE}
    for line in lines:
        mix[line["provenance"]] += 1
    return mix


def _public_line(line: dict) -> dict:
    return {
        "slot": line["slot"],
        "text": line["text"],
        "id": line["id"],
        "candidate_id": line["id"],
        "provenance": line["provenance"],
        "axis": line["axis"],
        "source_ref": line["source_ref"],
        "note": line["note"],
        "locked": line["locked"],
    }


def _final_validate(state: dict, ctx: dict):
    lines = state["lines"]
    text = "\n".join(line["text"] for line in lines)
    if ctx["kind"] == "long":
        ok, detail = _check_long(lines, ctx)
        if not ok:
            return None
        variant = None
        status = "歌行自检符合"
        review_count = 0
        rhyme_groups = []
    else:
        if not state["variants"]:
            return None
        report = PROSODY.check(ctx["check_form"], text)
        candidates = report["candidates"]
        if ctx["variant_requested"]:
            candidates = [item for item in candidates
                          if item["variant"] == ctx["variant_requested"]]
        else:
            viable = set(state["variants"])
            filtered = [item for item in candidates if item["variant"] in viable]
            if filtered:
                candidates = filtered
        chosen = None
        for item in candidates:
            if item["errors"] or item["status"] == "不合所选谱":
                continue
            if ctx["rhyme_group"] and not _primary_group_ok(
                    lines, ctx, item["variant"]):
                continue
            chosen = item
            break
        if chosen is None:
            return None
        variant = chosen["variant"]
        status = chosen["status"]
        review_count = len(chosen["review"])
        rhyme_groups = [
            {
                "lines": item["lines"],
                "shared": sorted({value["group"] for value in item["shared"]}),
            }
            for item in chosen.get("rhymes", ())
        ]

    try:
        lint_report = LINT.lint_text(text, ctx["lint_form"])
    except ValueError:
        return None
    lint = _lint_stats(lint_report)
    features = {
        "lint_advisory_count": lint["advisory_count"],
        "lexical_diversity": lint_report.get("lexical_diversity", 0.0),
        "theme_coherence": _theme_coherence(
            [line["text"] for line in lines], ctx["theme"]["domains"]),
        "axis_signature": [line["axis"] for line in lines],
        "provenance_mix": _provenance_mix(lines),
        "cue_coverage": round(
            sum(_cue_value(line["text"], ctx["cues"], line["slot"]) for line in lines)
            / max(1, len(lines)), 6),
    }
    pair_units = []
    for slots in ctx["pair_unit_slots"]:
        found = {line["pair_id"] for line in lines if line["slot"] in slots}
        if len(found) == 1 and None not in found:
            pair_units.append({"slots": slots, "candidate_id": next(iter(found))})
    return {
        "text": text,
        "lines": [_public_line(line) for line in lines],
        "variant": variant,
        "status": status,
        "review_count": review_count,
        "features": features,
        "lint": lint,
        "rhyme_groups": rhyme_groups,
        "pair_units": pair_units,
        "locked_slots": sorted(ctx["locked_slots"]),
        "open_slots": [slot for slot in range(1, ctx["slot_count"] + 1)
                       if slot not in ctx["locked_slots"]],
        "_lines": lines,
        "_lint_high": lint["high_total"],
    }


# ---------------------------------------------------------------------------
# 多路线择优与抽屉
# ---------------------------------------------------------------------------

SELECTION_AXES = (
    "cue_coverage",
    "theme_coherence",
    "lexical_diversity",
    "lint_cleanliness",
    "axis_variety",
)


def _selection_value(record: dict, axis: str) -> float:
    features = record["features"]
    if axis == "lint_cleanliness":
        return -float(features["lint_advisory_count"])
    if axis == "axis_variety":
        return float(len(set(features["axis_signature"])))
    return float(features[axis])


def _texts_by_slot(record: dict) -> dict[int, str]:
    return {line["slot"]: line["text"] for line in record["lines"]}


def _open_diff(first: dict, second: dict, open_slots: list[int]) -> float:
    if not open_slots:
        return 0.0
    left, right = _texts_by_slot(first), _texts_by_slot(second)
    different = sum(1 for slot in open_slots if left.get(slot) != right.get(slot))
    return different / len(open_slots)


def _select_trajectories(records: list[dict], top_k: int, locked_slots: set[int],
                         slot_count: int):
    unique = []
    seen = set()
    for record in records:
        if record["text"] in seen:
            continue
        seen.add(record["text"])
        unique.append(record)
    open_slots = [slot for slot in range(1, slot_count + 1) if slot not in locked_slots]
    if not unique:
        return [], {
            "open_slots": open_slots,
            "pairwise": [],
            "min_open_slot_difference": None,
            "threshold": 0.5,
            "diversity_satisfied": False,
            "relaxed": False,
            "axes_covered": [],
        }
    orders = {
        axis: sorted(range(len(unique)),
                     key=lambda index: (-_selection_value(unique[index], axis),
                                        unique[index]["text"]))
        for axis in SELECTION_AXES
    }
    chosen, chosen_ids = [], set()
    relaxed = False
    for threshold in (0.5, 0.34, 0.0):
        for rank in range(len(unique)):
            for axis in SELECTION_AXES:
                index = orders[axis][rank]
                if index in chosen_ids:
                    continue
                record = unique[index]
                if all(_open_diff(record, other, open_slots) >= threshold
                       for other in chosen):
                    chosen.append(record)
                    chosen_ids.add(index)
                    if len(chosen) >= top_k:
                        break
            if len(chosen) >= top_k:
                break
        if len(chosen) >= top_k:
            if threshold < 0.5:
                relaxed = True
            break
    pairwise = []
    for first_index in range(len(chosen)):
        for second_index in range(first_index + 1, len(chosen)):
            ratio = _open_diff(chosen[first_index], chosen[second_index], open_slots)
            pairwise.append({
                "pair": f"T{first_index + 1}-T{second_index + 1}",
                "different_open_slots": round(ratio * len(open_slots)),
                "open_slots": len(open_slots),
                "ratio": round(ratio, 4),
            })
            if ratio < 0.5:
                relaxed = True
    axes_covered = sorted({
        axis for record in chosen for axis in record["features"]["axis_signature"]
    })
    return chosen, {
        "open_slots": open_slots,
        "pairwise": pairwise,
        "min_open_slot_difference": min((item["ratio"] for item in pairwise), default=None),
        "threshold": 0.5,
        "diversity_satisfied": all(item["ratio"] >= 0.5 for item in pairwise),
        "relaxed": relaxed,
        "axes_covered": axes_covered,
    }


def _slot_drawers(accepted: list[dict], chosen: list[dict], slot_count: int) -> dict:
    drawers = {str(slot): {} for slot in range(1, slot_count + 1)}
    for record in accepted:
        for line in record["_lines"]:
            key = (line["id"], line["text"], line["provenance"])
            entry = drawers[str(line["slot"])].get(key)
            if entry is None:
                entry = {
                    "id": line["id"],
                    "candidate_id": line["id"],
                    "text": line["text"],
                    "provenance": line["provenance"],
                    "axis": line["axis"],
                    "source_ref": line["source_ref"],
                    "note": line["note"],
                    "locked": line["locked"],
                    "poems": 0,
                    "_records": set(),
                    "selected_in": [],
                }
                drawers[str(line["slot"])][key] = entry
            entry["poems"] += 1
            entry["_records"].add(id(record))
    for tid, record in zip((f"T{index}" for index in range(1, len(chosen) + 1)), chosen):
        for line in record["_lines"]:
            key = (line["id"], line["text"], line["provenance"])
            entry = drawers[str(line["slot"])].get(key)
            if entry is not None and id(record) in entry["_records"]:
                entry["selected_in"].append(tid)
    result = {}
    for slot, entries in drawers.items():
        ordered = sorted(
            entries.values(),
            key=lambda entry: (-entry["poems"], entry["candidate_id"], entry["text"]),
        )[:5]
        result[slot] = [
            {key: value for key, value in entry.items() if key != "_records"}
            for entry in ordered
        ]
    return result


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def _build_context(cloud_pool: dict) -> dict:
    form = cloud_pool.get("form")
    variant = cloud_pool.get("variant")
    resolved = _resolve_form(form, variant)
    kind = resolved["kind"]

    if kind == "long":
        slot_count = cloud_pool.get("line_count")
        candidates = cloud_pool.get("slot_candidates") or {}
        seed_lines = cloud_pool.get("user_seed_lines") or []
        raw_slots = set()
        if isinstance(candidates, dict):
            for key in candidates:
                try:
                    raw_slots.add(int(key))
                except (TypeError, ValueError):
                    pass
        if isinstance(seed_lines, (list, tuple)):
            for item in seed_lines:
                if not isinstance(item, dict):
                    continue
                seed_slot = item.get("slot")
                if isinstance(seed_slot, str) and seed_slot.strip().isdigit():
                    seed_slot = int(seed_slot.strip())
                if isinstance(seed_slot, int) and not isinstance(seed_slot, bool):
                    raw_slots.add(seed_slot)
        if slot_count is None:
            slot_count = max(raw_slots, default=0)
        if isinstance(slot_count, bool) or not isinstance(slot_count, int) or slot_count < 1:
            raise ValueError("歌行的 line_count 必须是正整数。")
        if raw_slots and max(raw_slots) > slot_count:
            raise ValueError("歌行候选句位超出 line_count。")
        missing = [slot for slot in range(1, slot_count + 1)
                   if slot not in raw_slots]
        if missing:
            raise ValueError(f"歌行缺少句位候选：{missing}")
        widths = {}
        raw_widths = cloud_pool.get("slot_widths")
        if raw_widths is not None:
            if not isinstance(raw_widths, dict):
                raise ValueError("slot_widths 必须是对象。")
            for key, value in raw_widths.items():
                slot = int(key)
                values = value if isinstance(value, (list, tuple, set)) else [value]
                widths[slot] = {int(item) for item in values}
        line_length = cloud_pool.get("line_length")
        if line_length is not None:
            if isinstance(line_length, bool) or not isinstance(line_length, int) or line_length < 1:
                raise ValueError("line_length 必须是正整数。")
            for slot in range(1, slot_count + 1):
                widths.setdefault(slot, {line_length})
        for slot in range(1, slot_count + 1):
            widths.setdefault(slot, set(range(1, 31)))
        book = cloud_pool.get("rhyme_book") or "平水韵"
        if isinstance(book, str):
            book = book.strip()
        if book not in ("平水韵", "词林正韵"):
            raise ValueError("rhyme_book 必须是平水韵或词林正韵。")
        resolved = dict(resolved, book=book)
    else:
        recipe = next(iter(resolved["recipes"].values()))
        slot_count = len(recipe["patterns"])
        widths = {}
        for slot, pattern in enumerate(recipe["patterns"], 1):
            widths[slot] = {
                len(item) for item in PROSODY.alternatives(pattern)
            }
        book = resolved["book"]
        requested_book = cloud_pool.get("rhyme_book")
        if isinstance(requested_book, str):
            requested_book = requested_book.strip()
        if requested_book:
            if requested_book not in ("平水韵", "词林正韵"):
                raise ValueError("rhyme_book 必须是平水韵或词林正韵。")
            if requested_book != book:
                raise ValueError(
                    f"rhyme_book={requested_book} 与体式用韵 {book} 不符。"
                )

    rhyme_group = cloud_pool.get("rhyme_group")
    if rhyme_group is not None:
        if not isinstance(rhyme_group, str) or not rhyme_group.strip():
            raise ValueError("rhyme_group 必须是非空字符串。")
        rhyme_group = rhyme_group.strip()
        groups = {reading.group for readings in PROSODY.BOOKS[resolved["book"]].values()
                  for reading in readings}
        if rhyme_group not in groups:
            raise ValueError(f"未知韵部：{rhyme_group}（{resolved['book']}）")

    seeds = _normalise_seeds(cloud_pool.get("user_seed_lines"), slot_count, widths)
    seed_texts = tuple(seed["text"] for seed in seeds.values())
    cues = _parse_cues(cloud_pool.get("cues"))
    for key in cues:
        if key != "any" and int(key) > slot_count:
            raise ValueError(f"线索句位超出谱式：{key}")
    cue_words = tuple(dict.fromkeys(
        word for words in cues.values() for word in words))
    theme = _build_theme(cue_words, seed_texts)
    exempt_pairs = _cue_exempt_pairs(cues) | _lines_exempt_pairs(seed_texts)

    ctx = {
        **resolved,
        "slot_count": slot_count,
        "slot_widths": widths,
        "forbidden_chars": _normalise_forbidden_chars(cloud_pool.get("forbidden_chars")),
        "forbidden_terms": _normalise_forbidden_terms(cloud_pool.get("forbidden_terms")),
        "rhyme_group": rhyme_group,
        "cues": cues,
        "theme": theme,
        "exempt_pairs": exempt_pairs,
        "seeds": seeds,
        "locked_slots": set(),
        "pair_unit_slots": [],
        "warnings": [],
    }
    return ctx


def assemble_cloud(cloud_pool: dict, top_k: int = 3, beam_width: int = 64,
                   max_lint_high: int = 0) -> dict:
    """Assemble complete drafts from a slot/couplet cloud pool.

    The search is deterministic: candidates are expanded in input order, beam
    buckets preserve every viable rhyme/variant state, and the final Top-K is
    chosen by transparent multi-objective round-robin with an open-slot
    difference threshold (default 50%). No model call is made.
    """
    started = perf_counter()
    if not isinstance(cloud_pool, dict):
        raise ValueError("cloud_pool 必须是对象。")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k 必须是正整数。")
    if isinstance(beam_width, bool) or not isinstance(beam_width, int) or beam_width < 1:
        raise ValueError("beam_width 必须是正整数。")
    if isinstance(max_lint_high, bool) or not isinstance(max_lint_high, int) or max_lint_high < 0:
        raise ValueError("max_lint_high 必须是非负整数。")

    ctx = _build_context(cloud_pool)
    stats = Counter({
        "forbidden_rejected": 0,
        "width_rejected": 0,
        "prosody_line_rejected": 0,
        "season_time_pruned": 0,
        "theme_domain_pruned": 0,
        "variant_rhyme_pruned": 0,
        "beam_pruned": 0,
        "final_prosody_rejected": 0,
    })

    slot_candidates = _normalise_slot_candidates(
        cloud_pool.get("slot_candidates"), ctx["slot_count"])
    couplets = _normalise_couplets(
        cloud_pool.get("couplet_candidates"), ctx["slot_count"], ctx["kind"],
        ctx["form"])
    units = _build_units(slot_candidates, ctx["seeds"], couplets, ctx, stats)
    theoretical = math.prod(unit["raw_count"] for unit in units)
    available = math.prod(len(unit["options"]) for unit in units)

    states = [_initial_state(ctx)]
    completed = True
    for unit in units:
        expanded = []
        for state in states:
            for option in unit["options"]:
                new_state = _advance(state, option, ctx, stats)
                if new_state is not None:
                    expanded.append(new_state)
        if not expanded:
            ctx["warnings"].append(
                f"单元 {unit['slots']} 后无可行前缀，束搜索提前终止。"
            )
            completed = False
            states = []
            break
        states = _select_beam(expanded, beam_width, stats)

    records = []
    if completed:
        for state in states:
            record = _final_validate(state, ctx)
            if record is None:
                stats["final_prosody_rejected"] += 1
            else:
                records.append(record)

    strict = [record for record in records if record["_lint_high"] <= max_lint_high]
    lint_relaxed = False
    threshold_used = max_lint_high
    if strict:
        accepted = strict
    elif records:
        threshold_used = min(record["_lint_high"] for record in records)
        accepted = [record for record in records
                    if record["_lint_high"] == threshold_used]
        lint_relaxed = True
        ctx["warnings"].append(
            "无严格洁净组合；已回退到最小 lint 违规集，"
            f"有效阈值 {threshold_used}（请求 {max_lint_high}）。"
        )
    else:
        accepted = []
        ctx["warnings"].append("没有组合通过格律/押韵或歌行自检。")

    chosen, diversity = _select_trajectories(
        accepted, top_k, ctx["locked_slots"], ctx["slot_count"])
    for index, record in enumerate(chosen, 1):
        record["_tid"] = f"T{index}"

    for record in chosen:
        by_slot = _texts_by_slot(record)
        for slot, seed in ctx["seeds"].items():
            if seed["lock_mode"] == "exact" and by_slot.get(slot) != seed["text"]:
                raise RuntimeError(f"内部错误：USER_SEED 第{slot}句未被逐字保留。")

    trajectories = []
    for record in chosen:
        item = {key: value for key, value in record.items()
                if not key.startswith("_")}
        item["id"] = record["_tid"]
        item["line_texts"] = [line["text"] for line in record["lines"]]
        item["provenance_mix"] = record["features"]["provenance_mix"]
        item["axis_signature"] = record["features"]["axis_signature"]
        trajectories.append(item)

    drawers = _slot_drawers(accepted, chosen, ctx["slot_count"])
    for drawer in drawers.values():
        for entry in drawer:
            entry["selected_in"] = sorted(set(entry["selected_in"]))
            entry["count"] = entry["poems"]
    if len(chosen) < top_k:
        ctx["warnings"].append(
            f"仅找到 {len(chosen)} 首互异合规初稿（请求 {top_k} 首）。"
        )

    filter_stats = {
        "candidates_line": sum(len(items) for items in slot_candidates.values()),
        "candidates_pair": sum(len(items) for items in couplets.values()),
        "forbidden_rejected": stats["forbidden_rejected"],
        "width_rejected": stats["width_rejected"],
        "prosody_line_rejected": stats["prosody_line_rejected"],
        "season_time_pruned": stats["season_time_pruned"],
        "theme_domain_pruned": stats["theme_domain_pruned"],
        "variant_rhyme_pruned": stats["variant_rhyme_pruned"],
        "beam_pruned": stats["beam_pruned"],
        "final_prosody_rejected": stats["final_prosody_rejected"],
        "lint_strict_rejected": len(records) - len(strict),
    }
    return {
        "task_id": cloud_pool.get("task_id", ""),
        "form": cloud_pool.get("form"),
        "resolved_form": ctx["form"],
        "requested_variant": cloud_pool.get("variant"),
        "variant": ctx["variant"],
        "rhyme_book": ctx["book"],
        "rhyme_group": ctx["rhyme_group"],
        "theme": {
            "domains": sorted(ctx["theme"]["domains"]),
            "seasons": sorted(ctx["theme"]["seasons"]),
            "times": sorted(ctx["theme"]["times"]),
        },
        "locked_slots": sorted(ctx["locked_slots"]),
        "feasible": bool(records),
        "lint_relaxed": lint_relaxed,
        "lint_threshold_used": threshold_used,
        "theoretical_combinations": theoretical,
        "available_combinations": available,
        "evaluated_combinations": len(states) if completed else 0,
        "hard_passed_count": len(accepted),
        "strict_hard_passed_count": len(strict),
        "beam_width": beam_width,
        "top_k": top_k,
        "trajectories": trajectories,
        "slot_drawers": drawers,
        "diversity": diversity,
        "filter_stats": filter_stats,
        "warnings": list(dict.fromkeys(ctx["warnings"])),
        "search_scope": SEARCH_SCOPE,
        "elapsed_seconds": round(perf_counter() - started, 4),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="L2 句/联级诗云确定性拼装器（0 Token 束搜索）。")
    parser.add_argument("--pool", type=Path, required=True, help="cloud_pool JSON 文件")
    parser.add_argument("--out", type=Path, help="可选：完整结果写入路径")
    parser.add_argument("--top-k", type=int, default=3, help="互异初稿数（默认 3）")
    parser.add_argument("--beam-width", type=int, default=64, help="束宽（默认 64）")
    parser.add_argument("--max-lint-high", type=int, default=0,
                        help="允许的 high 级 lint 违规数（默认 0）")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        pool = json.loads(args.pool.read_text(encoding="utf-8-sig"))
        result = assemble_cloud(
            pool,
            top_k=args.top_k,
            beam_width=args.beam_width,
            max_lint_high=args.max_lint_high,
        )
        payload = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            args.out.write_text(payload + "\n", encoding="utf-8")
        print(payload)
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"cloud_assembler: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
