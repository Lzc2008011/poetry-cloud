"""Stage 1: Run L0+L1 cloud mine across all 6 tasks in Holdout-Cloud-6."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BM_PATH = ROOT / "experiments" / "round7_cloud_eval" / "cloud6.json"
OUT_DIR = ROOT / "experiments" / "round7_cloud_eval" / "cloud_runs"

CUES_MAP = {
    "C701": ["冬", "夜", "灯", "窗", "寒", "树", "风", "书"],
    "C702": ["秋", "江", "灯", "舟", "渡", "暮", "客", "水"],
    "C703": ["春", "雨", "书", "纸", "叶", "诗", "旧", "风"],
    "C704": ["暮", "叶", "秋", "路", "风", "轻", "归", "灯"],
    "C705": ["秋", "湖", "荷", "风", "晚", "灯", "水", "波"],
    "C706": ["冬", "夜", "风", "灯", "寒", "月", "霜", "别"],
}


def main() -> int:
    bm = json.loads(BM_PATH.read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for task in bm["tasks"]:
        tid = task["id"]
        hc = task["hard_constraints"]
        seed = {
            "task_id": tid,
            "mode": task["mode"],
            "form": task["form"],
            "scene_emotion": task["prompt"],
            "cues": CUES_MAP[tid],
            "user_seed_lines": task.get("user_seed_lines", []),
            "rhyme_book": hc.get("rhyme_book", "平水韵"),
            "rhyme_group": hc.get("rhyme_group"),
            "forbidden_chars": hc.get("forbidden_chars", []),
            "forbidden_terms": hc.get("forbidden_terms", []),
        }
        sp = OUT_DIR / f"{tid}_seed.json"
        bp = OUT_DIR / f"{tid}_brief.json"
        sp.write_text(json.dumps(seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        res = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(ROOT / "poetry-cloud" / "cli.py"),
             "cloud", "mine", "--seed", str(sp), "--out", str(bp), "--lines-per-slot", "20"],
            capture_output=True, text=True, encoding="utf-8",
        )
        if res.returncode != 0:
            print(f"FAIL {tid}:\n{res.stderr}")
            return 1
        brief = json.loads(bp.read_text(encoding="utf-8"))
        slots = brief.get("blueprint", {}).get("slots", [])
        c_lines = sum(len(g.get("lines", [])) for g in brief.get("corpus_cloud", {}).get("groups", []))
        kc = brief.get("knowledge_cloud", {})
        gate = kc.get("gate_decision", kc.get("decision", "?"))
        cards = [c.get("id") for c in kc.get("cards", [])]
        elapsed = brief.get("elapsed_seconds", brief.get("meta", {}).get("elapsed_seconds", "?"))
        print(f"{tid} ({task['form']}): {len(slots)} slots | corpus_lines={c_lines} | gate={gate} cards={cards} | {elapsed}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
