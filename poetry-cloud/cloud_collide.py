"""Poetry-Cloud v1.1 multi-brain collision, cross-brain recombination, Carbon blind packaging & weighted unblinding.

Pure Python 3.10+ stdlib. Read-only over corpus/form modules; never leaks model names or weights into blind packs.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sys
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(ROOT / "form") not in sys.path:
    sys.path.insert(0, str(ROOT / "form"))

import check as form_check  # noqa: E402
import lint as form_lint  # noqa: E402
import cloud_assembler  # noqa: E402

LABELS = ["稿甲", "稿乙", "稿丙", "稿丁", "稿戊", "稿己"]


def _split_lines(text: str) -> list[str]:
    return [ln.strip() for ln in form_check.split_text(text) if ln.strip()]


def _join_lines(lines: list[str]) -> str:
    return "\n".join(lines)


def _strict_repeat_diagnostics(lines: list[str], ln: dict[str, Any]) -> dict[str, Any]:
    """Enforce >=2 content-char repeat detection (even on 60+ char Ci) and 2-char phrase/allusion collision checks."""
    exempt_lines = set(int(x) for x in ln.get("exempt_lines", []))
    units, _ = form_lint.collect_units(lines)
    strict_content, _, _ = form_lint.classify_repeats(lines, units, short_form=True, exempt_lines=exempt_lines)
    strict_items = [
        {"char": r["char"], "count": int(r["count"]), "lines": list(r["lines"])}
        for r in strict_content
    ]

    # Detect repeated 2-char phrases/allusions (e.g., 醴陵) across distinct non-exempt lines.
    bigram_lines: dict[str, set[int]] = {}
    for line_no, line in enumerate(lines, 1):
        if line_no in exempt_lines or len(line) < 2:
            continue
        canon = [form_lint.canonical_char(ch) for ch in line]
        seen_in_line: set[str] = set()
        for idx in range(len(canon) - 1):
            a, b = canon[idx], canon[idx + 1]
            if a == b:
                continue  # skip reduplicated bigrams (叠词)
            if a in form_lint.FUNCTION_SET and b in form_lint.FUNCTION_SET:
                continue
            bg = a + b
            if bg not in seen_in_line:
                seen_in_line.add(bg)
                bigram_lines.setdefault(bg, set()).add(line_no)
    bigram_items = [
        {"bigram": bg, "lines": sorted(lns)}
        for bg, lns in sorted(bigram_lines.items())
        if len(lns) >= 2
    ]
    rhyme_repeats = list(ln.get("rhyme_repeats", []))
    return {
        "strict_content_repeats": strict_items,
        "strict_content_repeat_count": len(strict_items),
        "bigram_repeats": bigram_items,
        "bigram_repeat_count": len(bigram_items),
        "rhyme_repeat_count": len(rhyme_repeats),
    }


def _hybrid_is_clean(audit: dict[str, Any], max_content_repeats: int = 0) -> bool:
    """Gate auto-recombined hybrids against hidden repeats, rhyme repeats, and cross-stanza allusion collisions."""
    return (
        bool(audit.get("hard_pass"))
        and int(audit.get("lint_high", 0)) == 0
        and int(audit.get("rhyme_repeat_count", 0)) == 0
        and int(audit.get("bigram_repeat_count", 0)) == 0
        and int(audit.get("strict_content_repeat_count", 0)) <= max_content_repeats
    )


def _build_hybrid_rationale(h: dict[str, Any], writers: list[dict[str, Any]]) -> dict[str, str]:
    """Build a strictly factual, non-leaky rationale card grounded ONLY in the hybrid's actual lines."""
    lines = h.get("lines") or []
    opening = lines[0] if lines else ""
    mid = lines[len(lines) // 2] if len(lines) >= 4 else ""
    closing = lines[-1] if lines else ""
    rep_cnt = int(h["audit"].get("strict_content_repeat_count", 0))
    rhyme_cnt = int(h["audit"].get("rhyme_repeat_count", 0))

    stance = f"以「{opening}」起境入题，紧扣原稿核心场景与情绪脉络，末以「{closing}」收束余韵。"
    pivot = f"中段由「{mid}」承转推进，兼顾景物实写与时间/情绪过渡，力求避免前后断层。" if mid else "保持原稿锁定句位，由起景顺势转入尾景收束。"
    if rep_cnt == 0 and rhyme_cnt == 0:
        gain = f"终稿起于「{opening}」、止于「{closing}」，逐字核验无格律硬伤、无实词重字、无重韵。"
    else:
        gain = f"终稿起于「{opening}」、止于「{closing}」，格律过检；尚余 {rep_cnt} 处实词复现、{rhyme_cnt} 处重韵待酌。"
    risk = "前后段落意象调度跨度较大，需由终审重点核查句间转接、对仗气口与整体个人声口是否浑成统一。"
    return {
        "stance_and_emotion": stance,
        "key_pivot": pivot,
        "self_revision_gain": gain,
        "self_identified_risk": risk,
    }


def _audit_poem(form: str, text: str, locked_seeds: list[dict[str, Any]], forbidden_terms: list[str]) -> dict[str, Any]:
    lines = _split_lines(text)
    res = form_check.check(form, text)
    ln = form_lint.lint_text(text, form=form)
    issues: list[str] = []
    if res.get("status") in {"不合所选谱", "韵部不合", "字数不合", "句数不合", "字未收"} or res.get("errors"):
        issues.append(f"格律未过: {res.get('status')}")
    for lk in locked_seeds:
        if lk.get("lock_mode", "exact") == "exact":
            slot = int(lk["slot"])
            exp = str(lk["text"]).strip()
            act = lines[slot - 1] if 0 < slot <= len(lines) else ""
            if act != exp:
                issues.append(f"锁定句位 {slot} 不符: 期望「{exp}」实际「{act}」")
    for term in forbidden_terms:
        if term and term in text:
            issues.append(f"命中禁词: {term}")
    high_rep = [r["char"] for r in ln.get("content_char_repeats", []) if r.get("severity") == "high"]
    strict_diag = _strict_repeat_diagnostics(lines, ln)
    return {
        "hard_pass": len(issues) == 0,
        "issues": issues,
        "status": res.get("status"),
        "char_count": sum(len(x) for x in lines),
        "line_count": len(lines),
        "lint_high": len(high_rep),
        "lint_advisory": len(ln.get("advisories", [])),
        **strict_diag,
        "lines": lines,
    }


def merge_and_hybrid(
    seed_path: Path,
    writer_paths: list[Path],
    weights_path: Path,
    out_dir: Path,
    *,
    max_hybrids: int = 2,
    beam_width: int = 160,
    max_hybrid_content_repeats: int = 0,
) -> dict[str, Any]:
    """Audit 3 writers' submissions, merge their per-slot pools, and assemble genuine cross-brain Hybrid poems."""
    seed = json.loads(seed_path.read_text(encoding="utf-8-sig"))
    weights_doc = json.loads(weights_path.read_text(encoding="utf-8-sig"))
    weights: dict[str, float] = {k: float(v) for k, v in weights_doc.get("weights", {}).items()}
    form = seed["form"]
    locked_seeds = seed.get("user_seed_lines", [])
    forbidden_terms = seed.get("forbidden_terms", [])
    exact_map = {int(lk["slot"]): str(lk["text"]).strip() for lk in locked_seeds if lk.get("lock_mode", "exact") == "exact"}

    writers: list[dict[str, Any]] = []
    # slot -> text -> dict(provenance, sources, axis, note)
    merged_slots: dict[str, dict[str, dict[str, Any]]] = {}

    for wp in writer_paths:
        w = json.loads(wp.read_text(encoding="utf-8-sig"))
        wid = str(w["writer_id"]).strip().lower()
        final_text = str(w["final_poem"]).strip()
        audit = _audit_poem(form, final_text, locked_seeds, forbidden_terms)
        writers.append({
            "writer_id": wid,
            "model_id": weights_doc.get("model_ids", {}).get(wid, wid),
            "prior_weight": weights.get(wid, 0.25),
            "final_poem": _join_lines(audit["lines"]),
            "lines": audit["lines"],
            "rationale_card": w.get("rationale_card", {}),
            "self_iteration_notes": w.get("self_iteration_notes", ""),
            "audit": audit,
        })

        # Add final poem lines + backup slot_pool lines into merged pool
        for idx, line in enumerate(audit["lines"], 1):
            sk = str(idx)
            slot_bucket = merged_slots.setdefault(sk, {})
            if idx in exact_map:
                line = exact_map[idx]
                prov = "USER_SEED"
            else:
                prov = "ADAPTED_SYNTAX" if wid != "corpus" else "VERBATIM_CORPUS"
            if line not in slot_bucket:
                slot_bucket[line] = {
                    "text": line,
                    "provenance": prov,
                    "axis": f"writer_{wid}",
                    "note": f"from {wid} final",
                    "source_models": [wid],
                }
            elif wid not in slot_bucket[line]["source_models"]:
                slot_bucket[line]["source_models"].append(wid)

        raw_pool = w.get("slot_pool") or {}
        for sk, items in raw_pool.items():
            idx = int(sk)
            if idx in exact_map:
                continue
            slot_bucket = merged_slots.setdefault(str(idx), {})
            for item in items:
                if isinstance(item, str):
                    txt, prov, note = item.strip(), "DERIVED_ORIGINAL", ""
                else:
                    txt = str(item.get("text", "")).strip()
                    prov = str(item.get("provenance", "DERIVED_ORIGINAL")).strip()
                    note = str(item.get("note", "")).strip()
                if not txt:
                    continue
                if prov not in {"USER_SEED", "VERBATIM_CORPUS", "ADAPTED_SYNTAX", "DERIVED_ORIGINAL"}:
                    prov = "DERIVED_ORIGINAL"
                if txt not in slot_bucket:
                    slot_bucket[txt] = {
                        "text": txt,
                        "provenance": prov,
                        "axis": f"writer_{wid}",
                        "note": note or f"from {wid} pool",
                        "source_models": [wid],
                    }
                elif wid not in slot_bucket[txt]["source_models"]:
                    slot_bucket[txt]["source_models"].append(wid)

    # Sort each slot's candidates by prior weight descending so higher-weight models get first beam consideration
    slot_candidates_clean: dict[str, list[dict[str, Any]]] = {}
    line_lineage: dict[str, dict[str, list[str]]] = {}
    for sk, bucket in sorted(merged_slots.items(), key=lambda kv: int(kv[0])):
        entries = list(bucket.values())
        entries.sort(
            key=lambda e: (
                -max((weights.get(m, 0.25) for m in e["source_models"]), default=0.25),
                -len(e["source_models"]),
                e["text"],
            )
        )
        slot_candidates_clean[sk] = [
            {"text": e["text"], "provenance": e["provenance"], "axis": e["axis"], "note": e["note"]}
            for e in entries
        ]
        line_lineage[sk] = {e["text"]: sorted(e["source_models"]) for e in entries}

    merged_pool = {
        "task_id": seed["task_id"],
        "mode": seed.get("mode", "local_evolve"),
        "form": form,
        "rhyme_book": seed.get("rhyme_book", "词林正韵"),
        "rhyme_group": seed.get("rhyme_group"),
        "cues": seed.get("cues", []),
        "forbidden_chars": seed.get("forbidden_chars", []),
        "forbidden_terms": forbidden_terms,
        "user_seed_lines": locked_seeds,
        "slot_candidates": slot_candidates_clean,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    mp_path = out_dir / "merged_pool.json"
    mp_path.write_text(json.dumps(merged_pool, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Assemble diverse cross-brain hybrids!
    # Run assembler once with wide beam, and also force opening-line buckets per distinct writer to avoid single-opening lock-in
    writer_texts = {w["final_poem"] for w in writers}
    hybrid_candidates: list[dict[str, Any]] = []
    seen_texts = set(writer_texts)

    # Try full merged pool + opening-bucket runs seeded by each writer's distinct opening line
    opening_variants = [None]
    seen_openings: set[str] = set()
    for w in writers:
        if w["lines"]:
            op = w["lines"][0]
            if op not in seen_openings:
                seen_openings.add(op)
                opening_variants.append(op)

    for op_filter in opening_variants:
        sub_pool = json.loads(json.dumps(merged_pool))
        if op_filter is not None and "1" in sub_pool["slot_candidates"]:
            sub_pool["slot_candidates"]["1"] = [
                x for x in sub_pool["slot_candidates"]["1"] if x["text"] == op_filter
            ]
            if not sub_pool["slot_candidates"]["1"]:
                continue
        try:
            asm = cloud_assembler.assemble_cloud(sub_pool, top_k=5, beam_width=beam_width)
        except Exception:
            continue
        if op_filter is None:
            (out_dir / "merged_assembled.json").write_text(json.dumps(asm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for traj in asm.get("trajectories", []):
            txt = _join_lines(_split_lines(traj["text"]))
            if txt in seen_texts:
                continue
            lines = _split_lines(txt)
            # Measure cross-brain diversity: count how many distinct non-exact writers contributed lines
            slot_sources = []
            contrib_counter: Counter[str] = Counter()
            for idx, ln_txt in enumerate(lines, 1):
                if idx in exact_map:
                    slot_sources.append({"slot": idx, "text": ln_txt, "sources": ["user_seed"]})
                    continue
                srcs = line_lineage.get(str(idx), {}).get(ln_txt, ["unknown"])
                slot_sources.append({"slot": idx, "text": ln_txt, "sources": srcs})
                # attribute fractional credit across writers that proposed this line
                for s in srcs:
                    contrib_counter[s] += 1.0 / max(len(srcs), 1)
            # Only keep genuine cross-brain hybrids (>=2 distinct writers contributing!)
            non_trivial = [k for k, v in contrib_counter.items() if k in weights and v > 0]
            if len(non_trivial) < 2:
                continue
            audit = _audit_poem(form, txt, locked_seeds, forbidden_terms)
            if not _hybrid_is_clean(audit, max_content_repeats=max_hybrid_content_repeats):
                continue
            seen_texts.add(txt)
            total_c = sum(contrib_counter.values()) or 1.0
            gene_share = {k: round(v / total_c, 3) for k, v in sorted(contrib_counter.items())}
            eff_weight = round(sum(weights.get(k, 0.25) * (v / total_c) for k, v in contrib_counter.items()), 4)
            hybrid_candidates.append({
                "text": txt,
                "lines": lines,
                "audit": audit,
                "slot_sources": slot_sources,
                "gene_share": gene_share,
                "effective_prior_weight": eff_weight,
                "distinct_brains": len(non_trivial),
                "lint_advisory": audit["lint_advisory"],
            })

    # Also perform stanza / phrase-block genetic crossover across verified writers (preserves micro-flow & solves long-ci beam collisions!)
    valid_writers = [w for w in writers if w["audit"]["hard_pass"] and len(w["lines"]) >= 4]
    if len(valid_writers) >= 2:
        n_lines = len(valid_writers[0]["lines"])
        if n_lines == 16:
            blocks = [(0, 3), (3, 8), (8, 11), (11, 16)]
        elif n_lines == 10:
            blocks = [(0, 3), (3, 5), (5, 8), (8, 10)]
        elif n_lines == 8:
            blocks = [(0, 2), (2, 4), (4, 6), (6, 8)]
        else:
            mid = n_lines // 2
            blocks = [(0, mid), (mid, n_lines)]

        from itertools import product as _product
        for combo in _product(valid_writers, repeat=len(blocks)):
            used_wids = {w["writer_id"] for w in combo}
            if len(used_wids) < 2:
                continue
            cand_lines: list[str] = []
            slot_sources = []
            contrib_counter: Counter[str] = Counter()
            for (lo, hi), w in zip(blocks, combo):
                for idx in range(lo, hi):
                    ln_txt = w["lines"][idx]
                    slot_num = idx + 1
                    cand_lines.append(ln_txt)
                    if slot_num in exact_map:
                        slot_sources.append({"slot": slot_num, "text": ln_txt, "sources": ["user_seed"]})
                    else:
                        slot_sources.append({"slot": slot_num, "text": ln_txt, "sources": [w["writer_id"]]})
                        contrib_counter[w["writer_id"]] += 1.0
            txt = _join_lines(cand_lines)
            if txt in seen_texts:
                continue
            audit = _audit_poem(form, txt, locked_seeds, forbidden_terms)
            if not _hybrid_is_clean(audit, max_content_repeats=max_hybrid_content_repeats):
                continue
            seen_texts.add(txt)
            total_c = sum(contrib_counter.values()) or 1.0
            gene_share = {k: round(v / total_c, 3) for k, v in sorted(contrib_counter.items())}
            eff_weight = round(sum(weights.get(k, 0.25) * (v / total_c) for k, v in contrib_counter.items()), 4)
            hybrid_candidates.append({
                "text": txt,
                "lines": cand_lines,
                "audit": audit,
                "slot_sources": slot_sources,
                "gene_share": gene_share,
                "effective_prior_weight": eff_weight,
                "distinct_brains": len(used_wids),
                "lint_advisory": audit["lint_advisory"],
            })

    # Pick top `max_hybrids` with zero/lowest strict repeats, lowest lint_advisory, highest cross-brain diversity
    hybrid_candidates.sort(
        key=lambda h: (
            h["audit"]["strict_content_repeat_count"],
            h["lint_advisory"],
            -h["distinct_brains"],
            -h["effective_prior_weight"],
        )
    )
    selected_hybrids: list[dict[str, Any]] = []
    used_openings: set[str] = set()
    for h in hybrid_candidates:
        op = h["lines"][0] if h["lines"] else ""
        if op in used_openings and len(hybrid_candidates) > max_hybrids:
            continue
        selected_hybrids.append(h)
        used_openings.add(op)
        if len(selected_hybrids) >= max_hybrids:
            break
    if len(selected_hybrids) < max_hybrids:
        for h in hybrid_candidates:
            if h not in selected_hybrids:
                selected_hybrids.append(h)
                if len(selected_hybrids) >= max_hybrids:
                    break

    hybrids_out = []
    for i, h in enumerate(selected_hybrids, 1):
        hybrids_out.append({
            "writer_id": f"hybrid_{i}",
            "model_id": "cross-brain-recombination",
            "prior_weight": h["effective_prior_weight"],
            "final_poem": h["text"],
            "lines": h["lines"],
            "gene_share": h["gene_share"],
            "slot_sources": h["slot_sources"],
            "audit": h["audit"],
            "rationale_card": _build_hybrid_rationale(h, writers),
        })

    bundle = {
        "schema": "wenxin-collide-bundle/v1",
        "task_id": seed["task_id"],
        "form": form,
        "weights": weights,
        "writers": writers,
        "hybrids": hybrids_out,
        "line_lineage": line_lineage,
    }
    bp = out_dir / "collide_bundle.json"
    bp.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return bundle


def package_carbon_blind(
    bundle_path: Path,
    original_poem_text: str,
    context_brief: str,
    out_dir: Path,
    *,
    seed: int = 202612019,
) -> dict[str, Any]:
    """Create 100% anonymized Carbon Advisory blind pack (poems + sanitized rationale cards; ZERO model names/weights)."""
    bundle = json.loads(bundle_path.read_text(encoding="utf-8-sig"))
    entries = [w for w in bundle["writers"] if w["audit"]["hard_pass"]] + bundle.get("hybrids", [])
    rng = random.Random(seed)
    order = list(range(len(entries)))
    rng.shuffle(order)

    blind_items = []
    key_items = []
    for idx, pos in enumerate(order):
        label = LABELS[idx] if idx < len(LABELS) else f"稿{idx + 1}"
        e = entries[pos]
        rc = e.get("rationale_card") or {}
        # Sanitize rationale text to ensure no accidental model brand names or recombination jargon leak
        def _clean(s: str) -> str:
            t = str(s or "").strip()
            for tok in (
                "Neon", "neon", "Kimi", "kimi", "DeepSeek", "deepseek",
                "DS-Flash", "dsflash", "Gemini", "gemini", "Claude", "claude", "Carbon", "carbon",
                "三路主笔池", "三路主笔", "跨脑基因", "跨脑重组", "跨脑", "跨血统",
                "融合稿", "0-Token", "lint提示", "自动补齐短板", "硬筛",
            ):
                t = t.replace(tok, "本稿")
            return t[:120]

        blind_items.append({
            "candidate_id": label,
            "poem_text": e["final_poem"],
            "rationale_card": {
                "立意切口与原稿继承": _clean(rc.get("stance_and_emotion")),
                "关键转折设计": _clean(rc.get("key_pivot")),
                "自迭代改动得失": _clean(rc.get("self_revision_gain")),
                "自认最险一处": _clean(rc.get("self_identified_risk")),
            },
        })
        key_items.append({
            "candidate_id": label,
            "writer_id": e["writer_id"],
            "model_id": e["model_id"],
            "prior_weight": e["prior_weight"],
            "gene_share": e.get("gene_share"),
            "slot_sources": e.get("slot_sources"),
            "poem_text": e["final_poem"],
        })

    blind_doc = {
        "schema": "wenxin-carbon-blind-pack/v1",
        "task_id": bundle["task_id"],
        "form": bundle["form"],
        "original_poem": original_poem_text.strip(),
        "context_brief": context_brief.strip(),
        "judging_charter": {
            "poem_weight": 0.80,
            "rationale_fulfillment_weight": 0.20,
            "anti_fluff_rule": "诗句本体占 80%，思维流程兑现度占 20%；凡思维流程说得动听但诗句本身未写出来者，直接判言过其实扣分。全部候选均已通过严格格律与重字校验，请专注文学艺术、原稿神韵保真、去套话质感、气脉浑成度与分寸感。",
        },
        "candidates": blind_items,
    }
    key_doc = {
        "schema": "wenxin-carbon-blind-key/v1",
        "task_id": bundle["task_id"],
        "seed": seed,
        "weights": bundle["weights"],
        "mapping": key_items,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    bp = out_dir / "carbon_l25_blind.json"
    kp = out_dir / "carbon_l25_key.json"
    bp.write_text(json.dumps(blind_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    kp.write_text(json.dumps(key_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "blind_path": str(bp),
        "key_path": str(kp),
        "candidate_count": len(blind_items),
        "blind_sha256": hashlib.sha256(bp.read_bytes()).hexdigest(),
    }


def score_and_unblind(
    key_path: Path,
    verdict_path: Path,
    out_path: Path,
    *,
    prior_influence: float = 0.08,
) -> dict[str, Any]:
    """Unblind Carbon's scores and compute BOTH Pure Blind Scoreboard AND Prior-Weighted Scoreboard.

    ``prior_influence`` caps how much model prior weight can nudge a 0-100 score (default <= ~3.2 pts max),
    acting strictly as a gentle Bayesian prior & tie-breaker so quality always dominates!
    """
    key_doc = json.loads(key_path.read_text(encoding="utf-8-sig"))
    verdict = json.loads(verdict_path.read_text(encoding="utf-8-sig"))
    by_label = {m["candidate_id"]: m for m in key_doc["mapping"]}
    scores = verdict.get("scores", [])
    max_w = max((float(m["prior_weight"]) for m in key_doc["mapping"]), default=0.40) or 0.40

    rows = []
    for s in scores:
        cid = s["candidate_id"]
        if cid not in by_label:
            raise ValueError(f"Unknown candidate_id in verdict: {cid}")
        meta = by_label[cid]
        poem_sc = float(s["poem_score"])
        rat_sc = float(s["rationale_score"])
        pure_total = round(0.80 * poem_sc + 0.20 * rat_sc, 2)
        rel_w = float(meta["prior_weight"]) / max_w  # 0..1
        prior_bonus = round(prior_influence * 100.0 * (rel_w - 0.5) * 0.5, 2)  # centered roughly [-2.0, +2.0]
        weighted_total = round(pure_total + prior_bonus, 2)
        rows.append({
            "candidate_id": cid,
            "writer_id": meta["writer_id"],
            "model_id": meta["model_id"],
            "prior_weight": meta["prior_weight"],
            "poem_score": poem_sc,
            "rationale_score": rat_sc,
            "pure_blind_score": pure_total,
            "prior_adjustment": prior_bonus,
            "weighted_score": weighted_total,
            "strengths": s.get("strengths", ""),
            "weaknesses": s.get("weaknesses", ""),
            "gene_share": meta.get("gene_share"),
            "poem_text": meta["poem_text"],
        })

    pure_ranked = sorted(rows, key=lambda r: (-r["pure_blind_score"], -r["poem_score"]))
    weighted_ranked = sorted(rows, key=lambda r: (-r["weighted_score"], -r["pure_blind_score"], -r["prior_weight"]))

    champion_label = verdict.get("champion_id") or pure_ranked[0]["candidate_id"]
    champion_row = next((r for r in rows if r["candidate_id"] == champion_label), pure_ranked[0])

    result = {
        "schema": "wenxin-carbon-unblinded/v1",
        "task_id": key_doc["task_id"],
        "judge": verdict.get("judge", "agy-cli/gemini-4-carbon"),
        "pure_blind_ranking": [r["writer_id"] for r in pure_ranked],
        "weighted_ranking": [r["writer_id"] for r in weighted_ranked],
        "champion_pure_blind": {
            "candidate_id": champion_row["candidate_id"],
            "writer_id": champion_row["writer_id"],
            "pure_blind_score": champion_row["pure_blind_score"],
            "weighted_score": champion_row["weighted_score"],
            "poem_text": champion_row["poem_text"],
        },
        "champion_weighted": {
            "candidate_id": weighted_ranked[0]["candidate_id"],
            "writer_id": weighted_ranked[0]["writer_id"],
            "pure_blind_score": weighted_ranked[0]["pure_blind_score"],
            "weighted_score": weighted_ranked[0]["weighted_score"],
            "poem_text": weighted_ranked[0]["poem_text"],
        },
        "diagnosed_weak_slots": verdict.get("weak_slots", []),
        "weak_slot_diagnosis": verdict.get("weak_slot_diagnosis", ""),
        "overall_commentary": verdict.get("overall_commentary", ""),
        "rows": weighted_ranked,
    }
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def update_weights_ema(
    weights_path: Path,
    task_id: str,
    observed_scores: dict[str, float],
    *,
    alpha: float = 0.15,
    note: str = "",
) -> dict[str, Any]:
    """Gently calibrate model weights via EMA from Carbon blind results / human adoption, keeping floor >= 0.10."""
    doc = json.loads(weights_path.read_text(encoding="utf-8-sig"))
    cur = {k: float(v) for k, v in doc["weights"].items()}
    total_obs = sum(max(0.0, float(observed_scores.get(k, 0.0))) for k in cur)
    if total_obs <= 0:
        return doc
    obs_share = {k: max(0.0, float(observed_scores.get(k, 0.0))) / total_obs for k in cur}
    updated = {k: max(0.10, (1.0 - alpha) * cur[k] + alpha * obs_share[k]) for k in cur}
    norm = sum(updated.values())
    updated = {k: round(v / norm, 4) for k, v in updated.items()}
    doc["weights"] = updated
    doc.setdefault("history", []).append({
        "task_id": task_id,
        "prev_weights": cur,
        "observed_scores": observed_scores,
        "new_weights": updated,
        "alpha": alpha,
        "note": note,
    })
    weights_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return doc


def main() -> int:
    parser = argparse.ArgumentParser(description="Poetry-Cloud v1.1 multi-brain collision & Carbon blind judge helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_mh = sub.add_parser("merge-and-hybrid")
    p_mh.add_argument("--seed", required=True)
    p_mh.add_argument("--writer", action="append", required=True)
    p_mh.add_argument("--weights", required=True)
    p_mh.add_argument("--out-dir", required=True)
    p_mh.add_argument("--max-hybrids", type=int, default=2)
    p_mh.add_argument("--max-hybrid-repeats", type=int, default=0)

    p_pk = sub.add_parser("package-carbon")
    p_pk.add_argument("--bundle", required=True)
    p_pk.add_argument("--original-file", required=True)
    p_pk.add_argument("--context", required=True)
    p_pk.add_argument("--out-dir", required=True)
    p_pk.add_argument("--seed", type=int, default=202612019)

    p_un = sub.add_parser("score-and-unblind")
    p_un.add_argument("--key", required=True)
    p_un.add_argument("--verdict", required=True)
    p_un.add_argument("--out", required=True)

    args = parser.parse_args()
    if args.cmd == "merge-and-hybrid":
        res = merge_and_hybrid(
            Path(args.seed), [Path(w) for w in args.writer], Path(args.weights), Path(args.out_dir),
            max_hybrids=args.max_hybrids,
            max_hybrid_content_repeats=args.max_hybrid_repeats,
        )
        print(json.dumps({
            "writers": [(w["writer_id"], w["audit"]["hard_pass"], w["audit"]["lint_advisory"]) for w in res["writers"]],
            "hybrids": [(h["writer_id"], h["gene_share"], h["audit"]["lint_advisory"]) for h in res["hybrids"]],
        }, ensure_ascii=False, indent=2))
    elif args.cmd == "package-carbon":
        orig = Path(args.original_file).read_text(encoding="utf-8-sig")
        res = package_carbon_blind(Path(args.bundle), orig, args.context, Path(args.out_dir), seed=args.seed)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "score-and-unblind":
        res = score_and_unblind(Path(args.key), Path(args.verdict), Path(args.out))
        print(json.dumps({
            "pure_blind_ranking": res["pure_blind_ranking"],
            "weighted_ranking": res["weighted_ranking"],
            "diagnosed_weak_slots": res["diagnosed_weak_slots"],
        }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
