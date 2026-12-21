"""Stage 3 finalize: burst-finalize (elite_guard) + render cloud cards + build cond_cloud_v1_r7.json + verify + blind package.

Prints strictly numeric/metadata summaries (ZERO poem texts) to preserve Antigravity double-blind integrity.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "experiments" / "round7_cloud_eval"
RUNS_DIR = EVAL_DIR / "cloud_runs"
CARDS_DIR = EVAL_DIR / "cloud_cards"
CLI = ROOT / "poetry-cloud" / "cli.py"
LINEAGE_PATH = ROOT / "poetry-cloud" / "r7_cloud_evolution_lineage.jsonl"
TIDS = ["C701", "C702", "C703", "C704", "C705", "C706"]


def _run(args: list[str]) -> str:
    res = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(f"CMD FAILED: {' '.join(args)}\nSTDERR:\n{res.stderr}\nSTDOUT:\n{res.stdout}")
    return res.stdout


def main() -> int:
    CARDS_DIR.mkdir(parents=True, exist_ok=True)
    if LINEAGE_PATH.exists():
        LINEAGE_PATH.unlink()

    drafts = []
    for tid in TIDS:
        key_p = RUNS_DIR / f"{tid}_burst_key.json"
        verd_p = RUNS_DIR / f"{tid}_burst_verdict.json"
        res_p = RUNS_DIR / f"{tid}_burst_result.json"
        state_p = RUNS_DIR / f"{tid}_final_state.json"
        card_p = CARDS_DIR / f"{tid}.md"

        _run([
            sys.executable, "-X", "utf8", "-B", str(CLI),
            "cloud", "burst-finalize",
            "--key", str(key_p),
            "--verdict", str(verd_p),
            "--output", str(res_p),
            "--lineage", str(LINEAGE_PATH),
        ])
        fin = json.loads(res_p.read_text(encoding="utf-8"))
        state_p.write_text(json.dumps(fin["state"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        _run([
            sys.executable, "-X", "utf8", "-B", str(CLI),
            "cloud", "render",
            "--state", str(state_p),
            "--out", str(card_p),
        ])

        evo = fin.get("evolution", {})
        print(
            f"{tid}: winner={fin['winner_id']} promoted={fin['promoted']} "
            f"target_slots={evo.get('target_slots')} blocked={len(evo.get('blocked_revisions', []))} "
            f"card_bytes={card_p.stat().st_size}"
        )
        drafts.append({
            "task_id": tid,
            "form": fin["form"],
            "text": fin["winner_text"],
            "winner_id": fin["winner_id"],
            "promoted": fin["promoted"],
            "target_slots": evo.get("target_slots"),
        })

    cond_p = EVAL_DIR / "cond_cloud_v1_r7.json"
    cond_doc = {
        "benchmark_id": "wenxin-cloud6-r7-v1",
        "condition": "Cloud_v1",
        "executor": "claude-cli / workbuddy/deepseek-v4.1-flash (effort=max) + poetry-cloud v1.0",
        "drafts": drafts,
    }
    cond_p.write_text(json.dumps(cond_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Run hard verifier
    verify_p = EVAL_DIR / "verify_cloud_v1_r7.json"
    _run([
        sys.executable, "-X", "utf8", "-B", str(EVAL_DIR / "eval_r7.py"),
        "verify", "--drafts", str(cond_p), "--out", str(verify_p),
    ])
    v = json.loads(verify_p.read_text(encoding="utf-8"))
    print(f"=== VERIFY Cloud_v1: {v['passed']}/{v['total']} (pass_rate={v['pass_rate']}) ===")
    for t in v["tasks"]:
        d = t["details"]
        vh = len(d.get("verbatim_corpus_hits", []))
        print(
            f"  {t['task_id']}: hard_pass={t['hard_pass']} status={d.get('prosody_status')} "
            f"chars={d.get('char_count')} lint_adv={d.get('lint_advisory_count')} "
            f"lint_high={len(d.get('lint_high_repeats', []))} verbatim_hits={vh} issues={t['issues']}"
        )

    if v["passed"] == v["total"]:
        out = _run([
            sys.executable, "-X", "utf8", "-B", str(EVAL_DIR / "eval_r7.py"),
            "package",
            "--arm", f"B_gated={EVAL_DIR / 'cond_bgated_r7.json'}",
            "--arm", f"Cloud_v1={cond_p}",
            "--out-dir", str(EVAL_DIR / "blind_pack"),
        ])
        print("=== BLIND PACK READY ===")
        print(out.strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
