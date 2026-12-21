"""L3 局部句云二次引爆 + L4 人机共创卡片（文心第七轮 R7-W2B，v1.0 诗云引擎）。

本模块在 ``cloud_miner``（L0/L1）与 ``cloud_assembler``（L2）之上补上两层：

* **L3 局部弱句引爆**：锁定全诗除目标句位以外的所有句位，把替换候选逐句
  嵌回完整全篇，先跑确定性硬筛（``form/check.py`` + ``form/lint.py`` +
  禁字禁词），再复用 ``tournament.prepare/finalize`` 做 100% 匿名的两两
  盲比。``finalize`` 使用精英保留（``elite_guard``）：只有嵌回全篇后在盲比
  中真实击败原全篇 ``D0_original`` 的局部替换稿才晋升，否则稳守原稿，
  零退化。
* **L4 人机共创交互**：``swap_slot`` 让用户一句指令换句（抽屉第 N 条或
  自己新想的一句），自动重跑格律与重字体检；``render_cloud_card`` 渲染
  高审美的 Markdown「诗云共创卡片」，含终稿溯源、三路线初稿、筛选漏斗、
  演化谱系与逐句位精品句云抽屉。

数据契约与 ``cloud_assembler`` 输出 100% 衔接：本模块的「状态」既可直接
接受 ``assemble_cloud`` 的返回值，也可接受本模块自己产出的
``wenxin-cloud-state/v1`` 文档。纯 Python 3.10+ 标准库、确定性、0 Token。
只读依赖 ``form/check.py``、``form/lint.py``；不修改任何既有语料文件。

CLI 见 ``poetry-cloud/cli.py cloud {mine,assemble,burst-prepare,
burst-finalize,swap,render}``。
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import cloud_assembler as assembler
import tournament as tournament_engine
from lineage import Lineage

STATE_SCHEMA = "wenxin-cloud-state/v1"
BURST_SCHEMA = "wenxin-cloud-burst/v1"
BURST_KEY_SCHEMA = "wenxin-cloud-burst-key/v1"
FINALIZE_SCHEMA = "wenxin-cloud-burst-result/v1"

ALLOWED_PROVENANCE = assembler.ALLOWED_PROVENANCE
PROVENANCE_TAGS = {
    "USER_SEED": "用户原句",
    "VERBATIM_CORPUS": "古句原引",
    "ADAPTED_SYNTAX": "化用骨架",
    "DERIVED_ORIGINAL": "衍生新句",
}
D0_ID = "D0_original"


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def _read_json(value, label):
    """接受已解析对象、字典/列表、Path 或 JSON 文件路径。"""
    if isinstance(value, Path):
        return json.loads(value.read_text(encoding="utf-8-sig"))
    if isinstance(value, str):
        path = Path(value)
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8-sig"))
        raise ValueError(f"{label}须为 JSON 文件路径或已解析对象。")
    if isinstance(value, (dict, list)):
        return copy.deepcopy(value)
    raise ValueError(f"{label}须为 JSON 文件路径或已解析对象。")


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def _tag(provenance):
    return f"[{PROVENANCE_TAGS.get(provenance, provenance or '未标注')}]"


def _join_text(lines):
    return "\n".join(line["text"] for line in lines)


def _draft_provenance_mix(lines):
    mix = {label: 0 for label in ALLOWED_PROVENANCE}
    for line in lines:
        mix[line.get("provenance", "DERIVED_ORIGINAL")] = \
            mix.get(line.get("provenance", "DERIVED_ORIGINAL"), 0) + 1
    return mix


# ---------------------------------------------------------------------------
# 状态归一化：assembler 输出 ⇄ wenxin-cloud-state/v1
# ---------------------------------------------------------------------------

def _state_constraints(document):
    return {
        "forbidden_chars": sorted(
            assembler._normalise_forbidden_chars(document.get("forbidden_chars"))),
        "forbidden_terms": list(
            assembler._normalise_forbidden_terms(document.get("forbidden_terms"))),
        "cues": document.get("cues"),
    }


def _state_from_assembler(result):
    trajectories = result.get("trajectories") or []
    drafts = {}
    for index, trajectory in enumerate(trajectories, 1):
        draft_id = trajectory.get("id") or f"T{index}"
        lines = [dict(line) for line in trajectory.get("lines") or []]
        if not lines:
            continue
        drafts[draft_id] = {
            "id": draft_id,
            "role": f"初始路线 {draft_id}",
            "origin": "assembler",
            "parent_id": None,
            "text": trajectory.get("text") or _join_text(lines),
            "lines": lines,
            "variant": trajectory.get("variant"),
            "status": trajectory.get("status"),
            "review_count": trajectory.get("review_count"),
            "lint": dict(trajectory.get("lint") or {}),
            "features": dict(trajectory.get("features") or {}),
            "audit": None,
        }
    selected = next(iter(drafts), None)
    slot_count = len(drafts[selected]["lines"]) if selected else 0
    constraints = _state_constraints(result)
    return {
        "schema": STATE_SCHEMA,
        "task_id": result.get("task_id", ""),
        "form": result.get("form"),
        "resolved_form": result.get("resolved_form"),
        "variant": result.get("variant"),
        "rhyme_book": result.get("rhyme_book"),
        "rhyme_group": result.get("rhyme_group"),
        "forbidden_chars": constraints["forbidden_chars"],
        "forbidden_terms": constraints["forbidden_terms"],
        "cues": constraints["cues"],
        "slot_count": slot_count,
        "selected": selected,
        "drafts": drafts,
        "trajectories": copy.deepcopy(trajectories),
        "slot_drawers": copy.deepcopy(result.get("slot_drawers") or {}),
        "filter_stats": copy.deepcopy(result.get("filter_stats") or {}),
        "theoretical_combinations": result.get("theoretical_combinations"),
        "available_combinations": result.get("available_combinations"),
        "evaluated_combinations": result.get("evaluated_combinations"),
        "hard_passed_count": result.get("hard_passed_count"),
        "feasible": result.get("feasible"),
        "lint_relaxed": result.get("lint_relaxed"),
        "diversity": copy.deepcopy(result.get("diversity") or {}),
        "warnings": list(result.get("warnings") or []),
        "evolution": [],
    }


def normalize_state(document):
    """把 assembler 输出或云状态统一成 ``wenxin-cloud-state/v1``（深拷贝）。"""
    data = _read_json(document, "诗云状态")
    if not isinstance(data, dict):
        raise ValueError("诗云状态必须是 JSON 对象。")
    if data.get("schema") == STATE_SCHEMA:
        state = copy.deepcopy(data)
        if not isinstance(state.get("drafts"), dict):
            raise ValueError("诗云状态的 drafts 必须是对象。")
        state.setdefault("slot_drawers", {})
        state.setdefault("evolution", [])
        return state
    if "trajectories" in data or "slot_drawers" in data:
        state = _state_from_assembler(data)
        if not state["drafts"]:
            raise ValueError("assembler 输出中没有可用的完整初稿。")
        return state
    raise ValueError("无法识别的诗云状态：需要 assemble_cloud 输出或 wenxin-cloud-state/v1。")


def selected_draft(state):
    """返回当前选中的完整初稿；状态为空时给出明确错误。"""
    drafts = state.get("drafts") or {}
    draft_id = state.get("selected")
    if draft_id in drafts:
        return drafts[draft_id]
    if drafts:
        first = next(iter(drafts))
        state["selected"] = first
        return drafts[first]
    raise ValueError("诗云状态中没有可用初稿；请先运行 cloud assemble。")


def _form_context(state, draft=None):
    form = state.get("resolved_form") or state.get("form")
    if not isinstance(form, str) or not form.strip():
        raise ValueError("诗云状态缺少 form。")
    variant = (draft or {}).get("variant") or state.get("variant")
    variant = variant if isinstance(variant, str) and variant.strip() else None
    try:
        return assembler._resolve_form(form, variant)
    except ValueError:
        # 词牌短名 + 完整谱名：先解析到唯一完整名，再按完整名取谱。
        resolved = assembler._resolve_form(form, None)
        return assembler._resolve_form(resolved["form"], variant)


# ---------------------------------------------------------------------------
# 确定性体检：form/check.py + form/lint.py + 禁字禁词
# ---------------------------------------------------------------------------

def _audit_text(state, draft, text):
    """对整篇做确定性硬筛与提示，返回可读反馈。"""
    ctx = _form_context(state, draft)
    reasons = []
    forbidden_chars = set(state.get("forbidden_chars") or [])
    forbidden_terms = tuple(state.get("forbidden_terms") or [])
    canonical = assembler._canonical_text(text)
    hit_chars = sorted(char for char in forbidden_chars if char in canonical)
    hit_terms = [term for term in forbidden_terms if term in canonical]
    if hit_chars:
        reasons.append("命中禁用字：" + "、".join(hit_chars))
    if hit_terms:
        reasons.append("命中禁用词：" + "、".join(hit_terms))

    try:
        parts = assembler.PROSODY.split_text(text)
    except ValueError as exc:
        return {
            "passed": False,
            "prosody": {"ok": False, "status": "正文格式无效", "variant": None,
                        "errors": None, "review": None},
            "lint": {}, "forbidden": {"ok": not hit_chars and not hit_terms,
                                      "chars": hit_chars, "terms": hit_terms},
            "reasons": reasons + ["正文格式无效：" + str(exc)],
        }

    if ctx["kind"] == "long":
        lines = [{"text": part} for part in parts]
        ok, detail = assembler._check_long(lines, {
            "form": ctx["form"],
            "book": ctx["book"] or "平水韵",
            "slot_count": len(lines),
            "rhyme_group": state.get("rhyme_group"),
        })
        prosody = {"ok": bool(ok),
                   "status": "歌行自检符合" if ok else detail.get("reason", "歌行自检不合"),
                   "variant": None, "errors": 0 if ok else 1, "review": 0}
        if not ok:
            reasons.append("form/check.py：" + detail.get("reason", "歌行自检不合"))
    else:
        report = assembler.PROSODY.check(ctx["check_form"], text)
        wanted = ctx["variant_requested"]
        candidate = None
        if wanted:
            candidate = next((item for item in report["candidates"]
                              if item["variant"] == wanted), None)
            if candidate is None:
                reasons.append("form/check.py 未给出谱式「%s」的结果。" % wanted)
        else:
            candidate = next((item for item in report["candidates"]
                              if not item["errors"] and item["status"] != "不合所选谱"), None)
        if candidate is None:
            prosody = {"ok": False, "status": "无合谱结果", "variant": wanted,
                       "errors": None, "review": None}
        else:
            ok = not candidate["errors"] and candidate["status"] != "不合所选谱"
            prosody = {"ok": ok, "status": candidate["status"],
                       "variant": candidate["variant"],
                       "errors": len(candidate["errors"]),
                       "review": len(candidate["review"])}
            if candidate["errors"]:
                reasons.append(
                    "form/check.py 判为不合所选谱（%d 处）。" % len(candidate["errors"]))

    lint = {}
    try:
        lint = assembler._lint_stats(assembler.LINT.lint_text(text, ctx["lint_form"]))
    except ValueError as exc:
        reasons.append("form/lint.py 无法分析：" + str(exc))

    forbidden_ok = not hit_chars and not hit_terms
    passed = bool(prosody.get("ok")) and forbidden_ok and bool(lint)
    return {"passed": passed, "prosody": prosody, "lint": lint,
            "forbidden": {"ok": forbidden_ok, "chars": hit_chars, "terms": hit_terms},
            "reasons": reasons}


# ---------------------------------------------------------------------------
# 局部句云引爆：prepare
# ---------------------------------------------------------------------------

def _slot_list(value, label="句位"):
    if isinstance(value, int) and not isinstance(value, bool):
        value = [value]
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("%s必须是非空的句位数组。" % label)
    result = []
    for item in value:
        if isinstance(item, bool):
            raise ValueError("%s含非法值：%r" % (label, item))
        if isinstance(item, str) and item.strip().isdigit():
            item = int(item.strip())
        if not isinstance(item, int) or item < 1:
            raise ValueError("%s须为正整数：%r" % (label, item))
        if item in result:
            raise ValueError("%s重复：%d" % (label, item))
        result.append(item)
    return result


def _coerce_replacement(item, index, targets):
    """把单句/联对候选归一为 {slots, texts, provenance, axis, ...}。"""
    if not isinstance(item, dict):
        raise ValueError("第 %d 个替换候选必须是对象。" % index)
    if "lines" in item:
        texts = item["lines"]
        if not isinstance(texts, (list, tuple)) or not texts:
            raise ValueError("第 %d 个替换候选的 lines 必须是非空数组。" % index)
        texts = list(texts)
        slots = item.get("slots")
        if slots is None:
            if len(targets) != len(texts):
                raise ValueError(
                    "第 %d 个联对候选句数与目标句位不一致，请显式给 slots。" % index)
            slots = list(targets)
    else:
        if "text" not in item:
            raise ValueError("第 %d 个替换候选缺少 text 或 lines。" % index)
        texts = [item["text"]]
        slots = item.get("slot")
        if slots is None:
            if len(targets) != 1:
                raise ValueError(
                    "第 %d 个单句候选未注明 slot，且目标句位不止一句。" % index)
            slots = [targets[0]]
        else:
            slots = [slots]
    slots = _slot_list(slots, "第 %d 个替换候选句位" % index)
    if len(slots) != len(texts):
        raise ValueError("第 %d 个替换候选的 slots 与 lines 数量不一致。" % index)
    outside = [slot for slot in slots if slot not in targets]
    if outside:
        raise ValueError(
            "第 %d 个替换候选触碰了未引爆的句位：%s；本轮目标句位为 %s。"
            % (index, outside, targets))
    provenance = item.get("provenance", "DERIVED_ORIGINAL")
    if isinstance(provenance, (list, tuple)):
        if len(provenance) != len(texts):
            raise ValueError("第 %d 个替换候选的 provenance 数量不一致。" % index)
        provenance = list(provenance)
    else:
        provenance = [provenance] * len(texts)
    for label in provenance:
        if label not in ALLOWED_PROVENANCE:
            raise ValueError(
                "第 %d 个替换候选的 provenance 非法：%r；可用 %s。"
                % (index, label, "、".join(ALLOWED_PROVENANCE)))
    normalized = [
        assembler._normalise_line(text, "第 %d 个替换候选第 %d 句" % (index, slot))
        for slot, text in zip(slots, texts)
    ]
    return {
        "slots": slots,
        "texts": normalized,
        "provenance": provenance,
        "axis": item.get("axis") or "局部替换",
        "source_ref": item.get("source_ref") or "",
        "note": item.get("note") or "",
    }


def _embed_lines(base_lines, slots, texts, provenance, meta):
    lines = [dict(line) for line in base_lines]
    for slot, text, label in zip(slots, texts, provenance):
        line = dict(lines[slot - 1])
        line.update({
            "text": text,
            "id": "%s-%d" % (meta["id"], slot),
            "candidate_id": "%s-%d" % (meta["id"], slot),
            "provenance": label,
            "axis": meta.get("axis") or "局部替换",
            "source_ref": meta.get("source_ref") or "",
            "note": meta.get("note") or "",
            "locked": False,
        })
        lines[slot - 1] = line
    return lines


def prepare_local_burst(draft_state, target_slots, replacement_candidates, *,
                        blind_out, key_out, task_id=None):
    """锁定目标句位以外的全篇，把替换候选嵌回并生成匿名对决包。"""
    state = normalize_state(draft_state)
    base = selected_draft(state)
    base_lines = base["lines"]
    slot_count = len(base_lines)
    targets = _slot_list(target_slots, "target_slots")
    over = [slot for slot in targets if slot > slot_count]
    if over:
        raise ValueError("目标句位超出全篇句数 %d：%s" % (slot_count, over))

    exact_seeds = {line["slot"] for line in base_lines if line.get("locked")}
    touched = sorted(set(targets) & exact_seeds)
    if touched:
        raise ValueError(
            "第 %s 句是 exact 锁定的 USER_SEED 不可变句位，局部引爆拒绝改写。"
            % touched)

    base_text = _join_text(base_lines)
    base_audit = _audit_text(state, base, base_text)
    base_high = base_audit["lint"].get("high_total", 0) if base_audit["lint"] else 0

    if not isinstance(replacement_candidates, (list, tuple)):
        raise ValueError("replacement_candidates 必须是数组。")
    if not replacement_candidates:
        raise ValueError("replacement_candidates 不能为空。")

    passed, rejected = [], []
    for index, raw in enumerate(replacement_candidates, 1):
        replacement = _coerce_replacement(raw, index, targets)
        widths_ok = all(
            len(text) == len(base_lines[slot - 1]["text"])
            for slot, text in zip(replacement["slots"], replacement["texts"]))
        if not widths_ok:
            rejected.append({
                "index": index, "slots": replacement["slots"],
                "texts": replacement["texts"],
                "reasons": [
                    "句长不符：目标句位要求 " + "、".join(
                        "第%d句%d字" % (slot, len(base_lines[slot - 1]["text"]))
                        for slot in replacement["slots"])],
            })
            continue
        meta = dict(replacement, id="R%d" % (len(passed) + len(rejected) + 1))
        lines = _embed_lines(base_lines, replacement["slots"], replacement["texts"],
                             replacement["provenance"], meta)
        text = _join_text(lines)
        audit = _audit_text(state, base, text)
        reasons = list(audit["reasons"])
        high = audit["lint"].get("high_total", 0) if audit["lint"] else 0
        if high > base_high:
            reasons.append(
                "form/lint.py high 级重字 %d 处，高于原稿 %d 处。" % (high, base_high))
        if reasons:
            rejected.append({"index": index, "slots": replacement["slots"],
                             "texts": replacement["texts"],
                             "provenance": replacement["provenance"],
                             "reasons": list(dict.fromkeys(reasons))})
            continue
        candidate_id = "R%d_slot_%s" % (
            len(passed) + 1, "-".join(str(slot) for slot in replacement["slots"]))
        while any(item["id"] == candidate_id for item in passed):
            candidate_id += "x"
        meta["id"] = candidate_id
        lines = _embed_lines(base_lines, replacement["slots"], replacement["texts"],
                             replacement["provenance"], meta)
        passed.append({
            "id": candidate_id,
            "role": "R%d_替换第%s句" % (
                len(passed) + 1,
                "、".join(str(slot) for slot in replacement["slots"])),
            "text": _join_text(lines),
            "slots": replacement["slots"],
            "texts": replacement["texts"],
            "provenance": replacement["provenance"],
            "axis": meta.get("axis"),
            "source_ref": meta.get("source_ref"),
            "note": meta.get("note"),
            "audit": audit,
        })

    if not passed:
        raise ValueError(
            "没有任何替换候选通过硬筛：" + "；".join(
                "#%d " % item["index"] + "，".join(item["reasons"]) for item in rejected))

    if task_id is None:
        digest = hashlib.sha256(json.dumps({
            "base": base_text,
            "targets": targets,
            "candidates": [[item["slots"], item["texts"]] for item in passed],
        }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        task_id = "cloud-burst-" + digest
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id 必须是非空字符串。")
    task_id = task_id.strip()

    ctx = _form_context(state, base)
    pool_doc = {
        "task_id": task_id,
        "form": ctx["form"],
        "rhyme_book": state.get("rhyme_book") or ctx.get("book"),
        "forbidden_chars": list(state.get("forbidden_chars") or []),
        "forbidden_terms": list(state.get("forbidden_terms") or []),
        "candidates": [
            {"id": D0_ID, "role": D0_ID, "text": base_text,
             "parent_id": None, "note": "原始全篇精英锚点（局部引爆前）"},
            *[{"id": item["id"], "role": item["role"], "text": item["text"],
               "parent_id": D0_ID,
               "note": ("provenance=" + "/".join(item["provenance"])
                        + "；句位 " + "-".join(str(slot) for slot in item["slots"]))}
              for item in passed],
        ],
    }
    prepared = tournament_engine.prepare(pool_doc, blind_out=blind_out, key_out=key_out)
    if not any(candidate["id"] == D0_ID
               for candidate in prepared["key"]["candidates"]):
        raise ValueError("原始全篇未通过 tournament 硬筛："
                         + "；".join(base_audit["reasons"]))

    key_data = json.loads(Path(key_out).read_text(encoding="utf-8-sig"))
    key_data["burst"] = {
        "schema": BURST_KEY_SCHEMA,
        "task_id": task_id,
        "base_draft_id": D0_ID,
        "base_text": base_text,
        "base_lines": copy.deepcopy(base_lines),
        "base_audit": base_audit,
        "target_slots": targets,
        "locked_slots": sorted(exact_seeds),
        "held_slots": [slot for slot in range(1, slot_count + 1)
                       if slot not in targets],
        "replacements": {
            item["id"]: {"id": item["id"], "slots": item["slots"],
                         "texts": item["texts"], "provenance": item["provenance"],
                         "axis": item["axis"], "source_ref": item["source_ref"],
                         "note": item["note"], "text": item["text"]}
            for item in passed},
        "rejected": rejected,
        "source_state": copy.deepcopy(state),
        "variant": base.get("variant"),
    }
    _write_json(key_out, key_data)

    return {
        "schema": BURST_SCHEMA,
        "task_id": task_id,
        "form": ctx["form"],
        "base_draft_id": D0_ID,
        "selected_draft": base["id"],
        "target_slots": targets,
        "locked_slots": sorted(exact_seeds),
        "held_slots": [slot for slot in range(1, slot_count + 1)
                       if slot not in targets],
        "base_audit": base_audit,
        "candidates_passed": len(passed),
        "candidates_rejected": len(rejected),
        "candidates": [{"id": item["id"], "slots": item["slots"],
                        "provenance": item["provenance"], "texts": item["texts"]}
                       for item in passed],
        "rejected": rejected,
        "matchups": prepared["matchups"],
        "blind_out": str(blind_out),
        "key_out": str(key_out),
        "warnings": [] if prepared["matchups"] else
                    ["只有原稿通过硬筛，未形成匿名对决；请补充有效替换候选。"],
    }


# ---------------------------------------------------------------------------
# 精英保留收束：finalize
# ---------------------------------------------------------------------------

def _make_draft(draft_id, lines, *, origin, parent_id, variant, audit,
                role="", text=None):
    return {
        "id": draft_id,
        "role": role or draft_id,
        "origin": origin,
        "parent_id": parent_id,
        "text": text or _join_text(lines),
        "lines": [dict(line) for line in lines],
        "variant": variant,
        "status": (audit or {}).get("prosody", {}).get("status"),
        "review_count": (audit or {}).get("prosody", {}).get("review"),
        "lint": dict((audit or {}).get("lint") or {}),
        "features": {},
        "audit": audit,
    }


def _lineage_source(base_lines):
    if base_lines and all(line.get("provenance") == "USER_SEED" for line in base_lines):
        return "HUMAN_ORIGINAL"
    return "AI_GENERATED"


def _write_burst_lineage(path, key_task, burst, result, evolution):
    """把完整演化记录（原稿、替换稿、被拦截退化稿）写入 lineage JSONL。"""
    log = Lineage(path)
    standings = {row["id"]: row for row in result["standings"]}
    session = key_task
    d0_node = "%s:%s" % (session, D0_ID)
    base_rows = burst["base_lines"]
    d0_row = standings.get(D0_ID, {})
    log.add(
        session_id=session, draft_id=d0_node, operation="draft",
        text=burst["base_text"],
        provenance={"source_type": _lineage_source(base_rows),
                    "line_provenance": [line.get("provenance") for line in base_rows],
                    "burst_task_id": burst["task_id"]},
        literary_intent="局部引爆前原全篇（D0 精英锚点，目标句位 %s）"
                        % burst["target_slots"],
        cost_and_gain=json.dumps({"role": "elite_anchor"}, ensure_ascii=False),
        aesthetic_axis=["cloud_burst"],
        evaluation={key: d0_row.get(key, 0) for key in
                    ("copeland", "wins", "losses", "ties")},
    )
    qualified = set(result["elite_guard"]["qualified_revision_ids"])
    for candidate_id, replacement in burst["replacements"].items():
        row = standings.get(candidate_id, {})
        blocked = candidate_id not in qualified
        log.add(
            session_id=session, draft_id="%s:%s" % (session, candidate_id),
            parent_id=d0_node, operation="revise",
            text=replacement["text"],
            provenance={"source_type": "AI_GENERATED",
                        "replacement_slots": replacement["slots"],
                        "original_lines": [base_rows[slot - 1]["text"]
                                           for slot in replacement["slots"]],
                        "replacement_lines": list(replacement["texts"]),
                        "line_provenance": replacement["provenance"],
                        "burst_task_id": burst["task_id"]},
            literary_intent=(
                "局部替换第%s句（provenance=%s）；%s"
                % ("、".join(str(slot) for slot in replacement["slots"]),
                   "/".join(replacement["provenance"]),
                   "未击败全部初稿，精英守卫拦截" if blocked else "击败原全篇，可晋升")),
            cost_and_gain=json.dumps({
                "copeland": row.get("copeland"), "wins": row.get("wins"),
                "losses": row.get("losses"), "ties": row.get("ties"),
                "blocked_by_elite_guard": blocked}, ensure_ascii=False),
            aesthetic_axis=["cloud_burst"],
            evaluation={key: row.get(key, 0) for key in
                        ("copeland", "wins", "losses", "ties")},
        )
    winner_key = D0_ID if result["winner_id"] == D0_ID else result["winner_id"]
    log.add(
        session_id=session, draft_id="%s:burst_winner" % session,
        parent_id="%s:%s" % (session, winner_key), operation="select",
        text=result["winner_text"],
        provenance={"source_type": "AI_GENERATED",
                    "burst_task_id": burst["task_id"]},
        literary_intent=("精英守卫收束：%s" % ("局部替换晋升" if evolution["promoted"]
                                               else "稳守原稿（零退化）")),
        cost_and_gain=json.dumps({
            "winner_id": result["winner_id"],
            "revision_beat_initial": result["revision_beat_initial"],
            "blocked_revisions": result["elite_guard"]["blocked_revisions"]},
            ensure_ascii=False),
        aesthetic_axis=["cloud_burst"],
        evaluation={key: standings.get(winner_key, {}).get(key, 0) for key in
                    ("copeland", "wins", "losses", "ties")},
    )
    return str(Path(path).resolve())


def finalize_local_burst(key_path, verdict_paths, *, lineage_path=None):
    """汇总匿名裁决，执行精英保留，返回晋升/守住结果与最新状态。"""
    key_path = Path(key_path)
    key_data = json.loads(key_path.read_text(encoding="utf-8-sig"))
    burst = key_data.get("burst")
    if not isinstance(burst, dict) or burst.get("schema") != BURST_KEY_SCHEMA:
        raise ValueError("不是 burst-prepare 生成的隔离密钥（缺少 burst 元数据）。")

    result = tournament_engine.finalize(key_path, verdict_paths)
    winner_id = result["winner_id"]
    promoted = winner_id != D0_ID
    qualified = list(result["elite_guard"]["qualified_revision_ids"])
    blocked = list(result["elite_guard"]["blocked_revisions"])
    non_qualified = [candidate_id for candidate_id in burst["replacements"]
                     if candidate_id not in qualified]

    state = copy.deepcopy(burst["source_state"])
    state.setdefault("drafts", {})
    state["variant"] = state.get("variant") or burst.get("variant")
    base_lines = burst["base_lines"]
    base_draft = _make_draft(
        D0_ID, base_lines, origin="burst_anchor",
        parent_id=burst.get("base_draft_id"), variant=burst.get("variant"),
        audit=burst.get("base_audit"),
        role="原始全篇精英锚点", text=burst["base_text"])
    state["drafts"][D0_ID] = base_draft

    for candidate_id, replacement in burst["replacements"].items():
        lines = _embed_lines(base_lines, replacement["slots"], replacement["texts"],
                             replacement["provenance"], replacement)
        audit = _audit_text(state, base_draft, replacement["text"])
        state["drafts"][candidate_id] = _make_draft(
            candidate_id, lines, origin="burst", parent_id=D0_ID,
            variant=burst.get("variant"), audit=audit,
            role="局部替换 %s" % candidate_id, text=replacement["text"])

    state["selected"] = D0_ID if winner_id == D0_ID else winner_id
    evolution = {
        "round": len(state.get("evolution") or []) + 1,
        "kind": "local_burst",
        "task_id": burst["task_id"],
        "base_draft_id": D0_ID,
        "target_slots": burst["target_slots"],
        "winner_id": winner_id,
        "winner_role": result["winner_role"],
        "promoted": promoted,
        "revision_beat_initial": result["revision_beat_initial"],
        "candidates": [
            {"id": candidate_id,
             "slots": replacement["slots"],
             "provenance": replacement["provenance"],
             "texts": replacement["texts"],
             "qualified": candidate_id in qualified}
            for candidate_id, replacement in burst["replacements"].items()],
        "blocked_revisions": blocked,
        "non_qualified_revisions": non_qualified,
        "elite_guard": result["elite_guard"],
        "matchups": len(result["matchups"]),
    }
    state["evolution"] = list(state.get("evolution") or []) + [evolution]

    lineage = None
    if lineage_path is not None:
        lineage = _write_burst_lineage(lineage_path, result["task_id"], burst,
                                       result, evolution)

    return {
        "schema": FINALIZE_SCHEMA,
        "task_id": result["task_id"],
        "form": result["form"],
        "winner_id": winner_id,
        "winner_role": result["winner_role"],
        "winner_text": result["winner_text"],
        "promoted": promoted,
        "revision_beat_initial": result["revision_beat_initial"],
        "elite_guard": result["elite_guard"],
        "standings": result["standings"],
        "matchups": result["matchups"],
        "inter_reviewer_agreement": result["inter_reviewer_agreement"],
        "evolution": evolution,
        "lineage": lineage,
        "state": state,
    }


# ---------------------------------------------------------------------------
# L4 人机共创：swap_slot
# ---------------------------------------------------------------------------

def _next_human_draft_id(state, slot):
    sequence = 1
    while "H%d_slot_%d" % (sequence, slot) in state["drafts"]:
        sequence += 1
    return "H%d_slot_%d" % (sequence, slot)


def swap_slot(assembled_state, slot, new_text_or_drawer_index, provenance="USER_SEED"):
    """把一个句位换成抽屉第 N 条备选，或用户自己新想的一句。

    ``new_text_or_drawer_index``：整数为抽屉序号（从 1 起），字符串为新句。
    换抽屉句时若沿用默认 ``provenance``，自动采用抽屉条目的真实溯源标签。
    换句后立即重跑 ``form/check.py`` + ``form/lint.py`` 并返回反馈；不因
    体检不合而丢弃用户的选择。
    """
    state = normalize_state(assembled_state)
    base = selected_draft(state)
    if isinstance(slot, bool) or not isinstance(slot, int):
        raise ValueError("slot 必须是正整数。")
    slot_count = len(base["lines"])
    if not 1 <= slot <= slot_count:
        raise ValueError("slot 超出全篇句数 %d：%s" % (slot_count, slot))

    drawers = state.get("slot_drawers") or {}
    entry = None
    if isinstance(new_text_or_drawer_index, bool):
        raise ValueError("抽屉序号必须是从 1 起的整数。")
    if isinstance(new_text_or_drawer_index, int):
        entries = drawers.get(str(slot)) or []
        if not 1 <= new_text_or_drawer_index <= len(entries):
            raise ValueError("第 %d 句只有 %d 条抽屉备选。" % (slot, len(entries)))
        entry = entries[new_text_or_drawer_index - 1]
        text = entry["text"]
        final_provenance = (entry.get("provenance")
                            if provenance == "USER_SEED" else provenance)
        axis = entry.get("axis") or "抽屉备选"
        source_ref = entry.get("source_ref") or ""
        note = entry.get("note") or ""
    elif isinstance(new_text_or_drawer_index, str):
        text = assembler._normalise_line(new_text_or_drawer_index, "第 %d 句新句" % slot)
        final_provenance = provenance
        axis = "用户手改"
        source_ref = ""
        note = ""
    else:
        raise ValueError("换句内容须为抽屉序号（整数）或新句（字符串）。")
    if final_provenance not in ALLOWED_PROVENANCE:
        raise ValueError("provenance 非法：%r；可用 %s。"
                         % (final_provenance, "、".join(ALLOWED_PROVENANCE)))

    lines = [dict(line) for line in base["lines"]]
    old_line = lines[slot - 1]
    new_line = dict(old_line)
    draft_id = _next_human_draft_id(state, slot)
    new_line.update({
        "text": text,
        "id": "SWAP-%d" % slot,
        "candidate_id": "SWAP-%d" % slot,
        "provenance": final_provenance,
        "axis": axis,
        "source_ref": source_ref,
        "note": note or "真人换句",
        "locked": bool(old_line.get("locked")) or final_provenance == "USER_SEED",
    })
    lines[slot - 1] = new_line
    text_all = _join_text(lines)

    probe = dict(base, id=draft_id, lines=lines)
    audit = _audit_text(state, probe, text_all)
    draft = _make_draft(draft_id, lines, origin="swap", parent_id=base["id"],
                        variant=base.get("variant"), audit=audit,
                        role="真人换句 · 第%d句" % slot, text=text_all)
    state["drafts"][draft_id] = draft
    state["selected"] = draft_id

    slot_drawer = state.setdefault("slot_drawers", {}).setdefault(str(slot), [])
    matched = next((item for item in slot_drawer if item.get("text") == text), None)
    if matched is None:
        slot_drawer.insert(0, {
            "id": "SWAP-%d" % slot,
            "candidate_id": "SWAP-%d" % slot,
            "text": text,
            "provenance": final_provenance,
            "axis": axis,
            "source_ref": source_ref,
            "note": "真人换句新增",
            "locked": new_line["locked"],
            "poems": 0,
            "selected_in": [draft_id],
            "count": 0,
        })
    else:
        matched.setdefault("selected_in", [])
        if draft_id not in matched["selected_in"]:
            matched["selected_in"].append(draft_id)

    feedback = dict(audit)
    feedback["slot"] = slot
    feedback["text"] = text
    feedback["width_ok"] = len(text) == len(old_line.get("text", ""))
    if not feedback["width_ok"]:
        feedback.setdefault("reasons", []).append(
            "句长变了：原第%d句 %d 字，新句 %d 字。" % (
                slot, len(old_line.get("text", "")), len(text)))
    return {**state, "feedback": feedback,
            "swap": {"slot": slot, "text": text, "provenance": final_provenance,
                     "draft_id": draft_id, "parent_id": base["id"]}}


# ---------------------------------------------------------------------------
# L4 诗云共创卡片
# ---------------------------------------------------------------------------

def _normalise_evolution(value):
    if value is None:
        return []
    data = _read_json(value, "演化记录")
    if isinstance(data, dict):
        data = data.get("evolution")
    if not isinstance(data, list):
        raise ValueError("演化记录须为数组或含 evolution 数组的对象。")
    return data


def _num(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return format(value, ",")
    return str(value)


def _audit_summary(audit):
    prosody = audit.get("prosody") or {}
    lint = audit.get("lint") or {}
    pieces = []
    status = prosody.get("status") or "未检"
    if prosody.get("variant"):
        pieces.append("form/check.py：%s（%s）" % (status, prosody["variant"]))
    else:
        pieces.append("form/check.py：%s" % status)
    if lint:
        pieces.append("form/lint.py：high %d · 提示 %d · 词面多样度 %.2f" % (
            lint.get("high_total", 0), lint.get("advisory_count", 0),
            lint.get("lexical_diversity", 0.0)))
    forbidden = audit.get("forbidden") or {}
    if forbidden.get("chars") or forbidden.get("terms"):
        pieces.append("禁字禁词：命中 " + "、".join(
            list(forbidden.get("chars") or []) + list(forbidden.get("terms") or [])))
    else:
        pieces.append("禁字禁词：无")
    return "；".join(pieces)


def render_cloud_card(assembled_state, evolution_history=None):
    """渲染 Markdown「诗云共创卡片」。"""
    state = normalize_state(assembled_state)
    drafts = state.get("drafts") or {}
    if not drafts:
        raise ValueError("诗云状态中没有可用初稿。")
    base = selected_draft(state)
    evolution = (_normalise_evolution(evolution_history)
                 if evolution_history is not None else state.get("evolution") or [])

    form = state.get("resolved_form") or state.get("form") or "未指定体式"
    variant = base.get("variant") or state.get("variant")
    book = state.get("rhyme_book") or "—"
    header = ["# 诗云共创卡片", ""]
    meta = ["**体式**：%s" % form]
    if variant and variant != form:
        meta.append("**谱式**：%s" % variant)
    meta.append("**韵书**：%s" % book)
    if state.get("task_id"):
        meta.append("**任务**：`%s`" % state["task_id"])
    header.append("　".join(meta))
    header.append("")

    # 一、终稿
    base_audit = base.get("audit") or _audit_text(state, base, base["text"])
    block = ["## 一、收敛终稿（%s）" % base.get("id", "—"), ""]
    block.append("| 句位 | 诗句 | 溯源 | 备注 |")
    block.append("|:--:|:--|:--|:--|")
    for line in base["lines"]:
        note = "锁定" if line.get("locked") else (line.get("axis") or "—")
        block.append("| %d | %s | %s | %s |" % (
            line["slot"], line["text"], _tag(line.get("provenance")), note))
    block.append("")
    block.append("**体检**：" + _audit_summary(base_audit))
    block.append("")
    header.extend(block)

    # 二、三条路线与漏斗
    route_ids = [draft_id for draft_id, draft in drafts.items()
                 if draft.get("origin") == "assembler"]
    if not route_ids:
        route_ids = list(drafts)[:3]
    routes = ["## 二、三条立意路线初稿（%s）" % " / ".join(route_ids), ""]
    for draft_id in route_ids:
        draft = drafts[draft_id]
        mix = _draft_provenance_mix(draft["lines"])
        mix_text = "、".join("%s %d" % (tag, count)
                            for tag, count in ((_tag(key), value)
                                               for key, value in mix.items()) if count)
        mark = " ★当前" if draft_id == state.get("selected") else ""
        routes.append("**%s**%s" % (draft_id, mark))
        routes.append("")
        routes.append("> " + "，".join(line["text"] for line in draft["lines"]))
        routes.append("")
        routes.append("溯源构成：%s" % (mix_text or "—"))
        routes.append("")
    theory = state.get("theoretical_combinations")
    if theory is not None:
        funnel = ["理论组合数 %s" % _num(theory)]
        if state.get("available_combinations") is not None:
            funnel.append("可达 %s" % _num(state["available_combinations"]))
        if state.get("evaluated_combinations") is not None:
            funnel.append("束内评估 %s" % _num(state["evaluated_combinations"]))
        if state.get("hard_passed_count") is not None:
            funnel.append("硬筛通过 %s" % _num(state["hard_passed_count"]))
        funnel.append("互异初稿 %d" % len(route_ids))
        routes.append("**筛选漏斗**：" + " → ".join(funnel))
        routes.append("")
    header.extend(routes)

    # 三、演化谱系
    lines_out = ["## 三、局部演化谱系", ""]
    if not evolution:
        lines_out.append("尚无局部演化记录；可先运行 `cloud burst-prepare`，"
                         "评审后 `cloud burst-finalize`。")
        lines_out.append("")
    else:
        lines_out.append("| 轮次 | 目标句位 | 胜者 | 结果 |")
        lines_out.append("|:--:|:--:|:--|:--|")
        for record in evolution:
            slots = record.get("target_slots") or []
            verdict = "晋升（击败 D0 原全篇）" if record.get("promoted") \
                else "守住原稿（精英守卫拦截，零退化）"
            lines_out.append("| 第%s轮 | %s | %s | %s |" % (
                record.get("round", "?"),
                "、".join("第%d句" % slot for slot in slots) or "—",
                record.get("winner_id") or "—", verdict))
        lines_out.append("")
        for record in evolution:
            names = record.get("candidates") or []
            if not names:
                continue
            summary = "、".join(
                "%s%s" % (item.get("id"), "（合格）" if item.get("qualified") else "（未过守卫）")
                for item in names)
            lines_out.append("- 第%s轮候选：%s" % (record.get("round", "?"), summary))
            if record.get("blocked_revisions"):
                lines_out.append("- 被拦截的退化改稿：%s"
                                 % "、".join(record["blocked_revisions"]))
        lines_out.append("")
    header.extend(lines_out)

    # 四、句云抽屉
    drawers = state.get("slot_drawers") or {}
    drawer_block = ["## 四、精品句云抽屉（已验平仄与重字）", ""]
    any_drawer = False
    for slot_key in sorted(drawers, key=lambda key: int(key) if str(key).isdigit() else 0):
        entries = (drawers.get(slot_key) or [])[:5]
        if not entries:
            continue
        any_drawer = True
        drawer_block.append("### 第 %s 句" % slot_key)
        drawer_block.append("")
        for index, entry in enumerate(entries, 1):
            selected_in = entry.get("selected_in") or []
            suffix = ""
            if selected_in:
                suffix = " · 见于 " + "、".join(selected_in)
            drawer_block.append("%d. %s %s%s" % (
                index, entry.get("text", ""), _tag(entry.get("provenance")), suffix))
        drawer_block.append("")
    if not any_drawer:
        drawer_block.append("（本状态没有句云抽屉；可用 `cloud assemble` 重新生成。）")
        drawer_block.append("")
    drawer_block.append("> 换句指令：`python -X utf8 poetry-cloud/cli.py cloud swap "
                        "--state <state.json> --slot N --drawer-index K`；"
                        "自拟新句用 `--text \"……\"`。")
    header.extend(drawer_block)
    return "\n".join(header).rstrip() + "\n"


# ---------------------------------------------------------------------------
# L1/L2 桥接：miner brief → 定稿池 → assembler 输出
# ---------------------------------------------------------------------------

def pool_from_brief(brief, lines_per_slot=None):
    """把 ``cloud_miner.mine_cloud`` 的 brief 转成 ``assemble_cloud`` 的定稿池。"""
    data = _read_json(brief, "素材云 brief")
    if not isinstance(data, dict):
        raise ValueError("素材云 brief 必须是对象。")
    blueprint = data.get("blueprint") if "blueprint" in data else data
    if not isinstance(blueprint, dict):
        raise ValueError("素材云 brief 缺少 blueprint。")
    cloud = data.get("corpus_line_cloud") or {}
    slot_payloads = cloud.get("slots") or {}
    candidates = {}
    for slot in blueprint.get("slots") or []:
        slot_key = str(slot.get("slot"))
        payload = slot_payloads.get(slot_key) or {}
        items = []
        for index, line in enumerate(payload.get("lines") or [], 1):
            if lines_per_slot is not None and index > lines_per_slot:
                break
            source = ""
            if line.get("author") or line.get("title"):
                source = "%s《%s》" % (line.get("author", ""), line.get("title", ""))
            items.append({
                "id": "S%s-%d" % (slot_key, index),
                "text": line["text"],
                "provenance": "VERBATIM_CORPUS",
                "axis": "古句召回",
                "source_ref": source,
            })
        if items:
            candidates[slot_key] = items
    pool = {
        "task_id": data.get("task_id") or "cloud-%s" % blueprint.get("form", "poem"),
        "form": blueprint.get("form"),
        "variant": blueprint.get("variant"),
        "rhyme_book": blueprint.get("book"),
        "forbidden_chars": blueprint.get("forbidden_chars") or [],
        "forbidden_terms": blueprint.get("forbidden_terms") or [],
        "cues": blueprint.get("cues"),
        "user_seed_lines": [
            {"slot": entry["slot"], "text": entry["text"],
             "lock_mode": entry.get("lock_mode", "exact")}
            for entry in blueprint.get("user_seed_lines") or []],
        "slot_candidates": candidates,
    }
    return pool


def assemble_pool(pool, top_k=3, beam_width=64, max_lint_high=0):
    """调用 ``assemble_cloud`` 并补齐状态所需的约束字段（禁字禁词/线索）。"""
    result = assembler.assemble_cloud(
        pool, top_k=top_k, beam_width=beam_width, max_lint_high=max_lint_high)
    result.setdefault("forbidden_chars", sorted(
        assembler._normalise_forbidden_chars(pool.get("forbidden_chars"))))
    result.setdefault("forbidden_terms", list(
        assembler._normalise_forbidden_terms(pool.get("forbidden_terms"))))
    if "cues" in pool:
        result.setdefault("cues", copy.deepcopy(pool.get("cues")))
    if "user_seed_lines" in pool:
        result.setdefault("user_seed_lines", copy.deepcopy(pool.get("user_seed_lines")))
    return result
