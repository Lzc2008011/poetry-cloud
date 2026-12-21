"""Unit tests for Poetry-Cloud v1.1 multi-brain collision & Carbon blind packaging (cloud_collide.py)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cloud_collide  # noqa: E402


class CloudCollideTests(unittest.TestCase):
    def test_merge_hybrid_package_unblind_and_ema(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            seed = {
                "task_id": "T-COLLIDE-5JUE",
                "mode": "local_evolve",
                "form": "五绝",
                "rhyme_book": "平水韵",
                "cues": ["月", "松", "泉", "楼"],
                "user_seed_lines": [{"slot": 1, "text": "明月松间照", "lock_mode": "exact"}],
                "forbidden_chars": [],
                "forbidden_terms": [],
            }
            weights = {
                "weights": {"kimi": 0.40, "neon": 0.40, "dsflash": 0.20},
                "model_ids": {"kimi": "workbuddy/kimi-k3.1-pro", "neon": "agy-cli/gemini-4-neon", "dsflash": "workbuddy/deepseek-v4.1-flash"},
            }
            w_neon = {
                "writer_id": "neon",
                "final_poem": "明月松间照\n清泉石上流\n竹喧归浣女\n更上一层楼",
                "rationale_card": {"stance_and_emotion": "Neon写清幽", "key_pivot": "转声响", "self_revision_gain": "去重字", "self_identified_risk": "末句偏阔"},
                "slot_pool": {"2": ["清泉石上流"], "3": ["竹喧归浣女"], "4": ["更上一层楼"]},
            }
            w_kimi = {
                "writer_id": "kimi",
                "final_poem": "明月松间照\n黄河入海流\n欲穷千里目\n更上一层楼",
                "rationale_card": {"stance_and_emotion": "Kimi写壮阔", "key_pivot": "望远", "self_revision_gain": "顺声律", "self_identified_risk": "首尾意象跨度大"},
                "slot_pool": {"2": ["黄河入海流"], "3": ["欲穷千里目"], "4": ["更上一层楼"]},
            }
            w_ds = {
                "writer_id": "dsflash",
                "final_poem": "明月松间照\n寒江石上流\n孤舟归远浦\n更上一层楼",
                "rationale_card": {"stance_and_emotion": "DS写寒江", "key_pivot": "孤舟", "self_revision_gain": "守平仄", "self_identified_risk": "偏冷"},
                "slot_pool": {"2": ["清泉石上流"], "3": ["欲穷千里目"], "4": ["更上一层楼"]},
            }
            sp, wp = d / "seed.json", d / "weights.json"
            sp.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
            wp.write_text(json.dumps(weights, ensure_ascii=False), encoding="utf-8")
            wpaths = []
            for name, obj in [("neon", w_neon), ("kimi", w_kimi), ("dsflash", w_ds)]:
                p = d / f"w_{name}.json"
                p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
                wpaths.append(p)

            bundle = cloud_collide.merge_and_hybrid(sp, wpaths, wp, d / "out", max_hybrids=2)
            self.assertEqual(len(bundle["writers"]), 3)
            self.assertGreaterEqual(len(bundle["hybrids"]), 1)

            pkg = cloud_collide.package_carbon_blind(
                d / "out" / "collide_bundle.json", "明月松间照...", "测试情境", d / "out", seed=42
            )
            blind = json.loads(Path(pkg["blind_path"]).read_text(encoding="utf-8"))
            raw_blind = json.dumps(blind, ensure_ascii=False)
            for leaked in ("Neon", "Kimi", "DeepSeek", "dsflash", "kimi", "neon"):
                self.assertNotIn(leaked, raw_blind)

            # Synthetic Carbon verdict
            verdict = {
                "judge": "agy-cli/gemini-4-carbon",
                "champion_id": blind["candidates"][0]["candidate_id"],
                "weak_slots": [3],
                "weak_slot_diagnosis": "第三句可更贴近主题",
                "scores": [
                    {"candidate_id": c["candidate_id"], "poem_score": 90 - i * 3, "rationale_score": 88, "strengths": "好", "weaknesses": "微瑕"}
                    for i, c in enumerate(blind["candidates"])
                ],
            }
            vp = d / "out" / "verdict.json"
            vp.write_text(json.dumps(verdict, ensure_ascii=False), encoding="utf-8")
            res = cloud_collide.score_and_unblind(Path(pkg["key_path"]), vp, d / "out" / "unblinded.json")
            self.assertEqual(len(res["rows"]), len(blind["candidates"]))
            self.assertEqual(res["diagnosed_weak_slots"], [3])

            updated = cloud_collide.update_weights_ema(wp, "T-COLLIDE-5JUE", {"kimi": 92, "neon": 88, "dsflash": 80})
            self.assertAlmostEqual(sum(updated["weights"].values()), 1.0, places=3)

            # Verify hybrid rationale never leaks recombination/tool jargon into blind pack
            for leak in ("三路主笔", "0-Token", "跨脑", "跨血统", "融合稿", "lint提示", "自动补齐短板", "硬筛"):
                self.assertNotIn(leak, raw_blind)

    def test_hybrid_rejects_long_ci_repeat_and_allusion_collision(self):
        """Regression test for ZC-047 bug: 70-char Ci hybrid must reject 2x content repeats & bigram collisions."""
        dirty_poem = (
            "孤灯春水映窗扉\n鸟飞回\n漏声催\n应是今朝\n文曲下烟微\n"
            "试向醴陵赊彩笔\n乘兴去\n锦衣归\n"
            "醴陵笔底蓄春雷\n世情违\n志难灰\n任尔淘沙\n浪底见金辉\n"
            "寸管清词存骨气\n何足畏\n暮云围"
        )
        clean_poem = (
            "半窗春水夕阳西\n鸟飞回\n漏声催\n应是今朝\n文曲下烟微\n"
            "试向醴陵赊彩笔\n乘兴去\n锦衣归\n"
            "纵教骤雨打花稀\n世情违\n志难灰\n任尔淘沙\n浪底见金辉\n"
            "砚畔清光尘外透\n芒自吐\n破云堆"
        )
        seeds = [
            {"slot": 8, "text": "锦衣归", "lock_mode": "exact"},
            {"slot": 12, "text": "任尔淘沙", "lock_mode": "exact"},
        ]
        dirty_audit = cloud_collide._audit_poem("江城子/苏轼体", dirty_poem, seeds, [])
        self.assertTrue(dirty_audit["hard_pass"])
        self.assertGreaterEqual(dirty_audit["strict_content_repeat_count"], 4)
        self.assertGreaterEqual(dirty_audit["bigram_repeat_count"], 1)
        self.assertFalse(cloud_collide._hybrid_is_clean(dirty_audit, max_content_repeats=0))

        clean_audit = cloud_collide._audit_poem("江城子/苏轼体", clean_poem, seeds, [])
        self.assertTrue(clean_audit["hard_pass"])
        self.assertEqual(clean_audit["strict_content_repeat_count"], 0)
        self.assertEqual(clean_audit["bigram_repeat_count"], 0)
        self.assertEqual(clean_audit["rhyme_repeat_count"], 0)
        self.assertTrue(cloud_collide._hybrid_is_clean(clean_audit, max_content_repeats=0))


if __name__ == "__main__":
    unittest.main()
