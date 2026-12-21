"""Unit tests for poetry-cloud/cloud_assembler.py (0-Token L2 assembler).

Run from the repository root::

    python -X utf8 -B -m unittest discover -s poetry-cloud \
        -p "test_cloud_assembler.py" -v
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cloud_assembler as assembler  # noqa: E402


def line(candidate_id, text, provenance="VERBATIM_CORPUS",
         axis="写实白描", **extra):
    return {"id": candidate_id, "text": text,
            "provenance": provenance, "axis": axis, **extra}


def pair(candidate_id, lines, provenance="VERBATIM_CORPUS",
         axis="意象通感", **extra):
    return {"id": candidate_id, "lines": lines,
            "provenance": provenance, "axis": axis, **extra}


def provenance_map(pool):
    """Every input (slot, candidate id) -> expected provenance."""
    mapping = {}
    for slot, items in (pool.get("slot_candidates") or {}).items():
        for item in items:
            mapping[(int(slot), item["id"])] = item["provenance"]
    for key, items in (pool.get("couplet_candidates") or {}).items():
        start = int(str(key).split("-")[0])
        for item in items:
            provs = item["provenance"]
            if not isinstance(provs, (list, tuple)):
                provs = [provs, provs]
            for offset in range(2):
                mapping[(start + offset, item["id"])] = provs[offset]
    return mapping


class AssemblerContracts(unittest.TestCase):
    def assert_provenance_integrity(self, result, pool):
        mapping = provenance_map(pool)
        for trajectory in result["trajectories"]:
            self.assertEqual(
                sum(trajectory["features"]["provenance_mix"].values()),
                len(trajectory["lines"]))
            for item in trajectory["lines"]:
                self.assertIn(item["provenance"], assembler.ALLOWED_PROVENANCE)
                if item["candidate_id"].startswith("SEED-"):
                    self.assertEqual(item["provenance"], "USER_SEED")
                    self.assertTrue(item["locked"])
                else:
                    expected = mapping[(item["slot"], item["candidate_id"])]
                    self.assertEqual(item["provenance"], expected)
            self.assertEqual(
                len({item["text"] for item in trajectory["lines"]}),
                len(trajectory["lines"]))

    def assert_drawer_shape(self, result, slot_count):
        self.assertEqual(set(result["slot_drawers"]),
                         {str(slot) for slot in range(1, slot_count + 1)})
        for entries in result["slot_drawers"].values():
            self.assertLessEqual(len(entries), 5)
            for entry in entries:
                self.assertGreaterEqual(entry["poems"], 1)
                self.assertIn(entry["provenance"], assembler.ALLOWED_PROVENANCE)
                self.assertIsInstance(entry["selected_in"], list)


class FiveJueThousandCombinations(AssemblerContracts):
    def pool(self):
        return {
            "task_id": "T-5JUE-1296",
            "form": "五绝",
            "rhyme_book": "平水韵",
            "forbidden_chars": ["花"],
            "slot_candidates": {
                "1": [
                    line("S1-1", "白日依山尽"),
                    line("S1-2", "空山新雨后", axis="意象通感"),
                    line("S1-3", "明月松间照"),
                    line("S1-4", "青山横北郭", "DERIVED_ORIGINAL"),
                    line("S1-5", "春眠不觉晓", axis="视角反转"),
                    line("S1-6", "花落知多少", "ADAPTED_SYNTAX"),
                ],
                "2": [
                    line("S2-1", "黄河入海流"),
                    line("S2-2", "天气晚来秋"),
                    line("S2-3", "清泉石上流"),
                    line("S2-4", "莲动下渔舟"),
                    line("S2-5", "江清月近人"),
                    line("S2-6", "春风花草香"),
                ],
                "3": [
                    line("S3-1", "欲穷千里目"),
                    line("S3-2", "明月松间照"),
                    line("S3-3", "竹喧归浣女"),
                    line("S3-4", "客路青山外"),
                    line("S3-5", "独钓寒江雪"),
                    line("S3-6", "黄河入海流"),
                ],
                "4": [
                    line("S4-1", "更上一层楼"),
                    line("S4-2", "清泉石上流"),
                    line("S4-3", "王孙自可留"),
                    line("S4-4", "江清月近人"),
                    line("S4-5", "春风花草香"),
                    line("S4-6", "更上一层楼外"),
                ],
            },
        }

    def test_thousand_combinations_are_filtered_and_diverse(self):
        pool = self.pool()
        result = assembler.assemble_cloud(pool, top_k=3, beam_width=64)

        self.assertTrue(result["feasible"])
        self.assertEqual(result["theoretical_combinations"], 6 ** 4)
        self.assertLessEqual(result["available_combinations"],
                             result["theoretical_combinations"])
        self.assertLessEqual(result["evaluated_combinations"],
                             result["available_combinations"])
        self.assertGreaterEqual(result["hard_passed_count"],
                                len(result["trajectories"]))
        self.assertFalse(result["lint_relaxed"])
        self.assertEqual(result["strict_hard_passed_count"],
                         result["hard_passed_count"])
        self.assertIsInstance(result["elapsed_seconds"], float)
        self.assertLess(result["elapsed_seconds"], 1.0)
        self.assertEqual(len(result["trajectories"]), 3)

        stats = result["filter_stats"]
        self.assertGreaterEqual(stats["forbidden_rejected"], 1)
        self.assertGreaterEqual(stats["width_rejected"], 1)
        self.assertGreaterEqual(stats["prosody_line_rejected"], 1)
        self.assertGreaterEqual(stats["season_time_pruned"], 1)
        self.assertGreaterEqual(stats["lint_strict_rejected"], 1)

        texts = {tuple(item["text"] for item in trajectory["lines"])
                 for trajectory in result["trajectories"]}
        self.assertEqual(len(texts), len(result["trajectories"]))

        for trajectory in result["trajectories"]:
            lines = trajectory["lines"]
            self.assertEqual(len(lines), 4)
            self.assertNotEqual(trajectory["status"], "不合所选谱")
            self.assertIn(trajectory["variant"], {
                "仄起首句不入韵", "仄起首句入韵",
                "平起首句不入韵", "平起首句入韵",
            })
            self.assertEqual(trajectory["lint"]["high_total"], 0)
            self.assertIsInstance(
                trajectory["features"]["lint_advisory_count"], int)
            joined = {item["text"] for item in lines}
            self.assertNotIn("花落知多少", joined)
            self.assertNotIn("春风花草香", joined)
            self.assertNotIn("更上一层楼外", joined)
            self.assertNotIn("江清月近人", joined)
            self.assertFalse({"春眠不觉晓", "独钓寒江雪"} <= joined,
                             "季节冲突组合不应进入初稿")
            self.assertFalse({"青山横北郭", "客路青山外"} <= joined,
                             "high 级实词重字组合不应进入初稿")
            for item in lines:
                self.assertEqual(len(item["text"]), 5)

        self.assertTrue(result["diversity"]["diversity_satisfied"])
        for item in result["diversity"]["pairwise"]:
            self.assertGreaterEqual(item["ratio"], 0.5)
        self.assertGreaterEqual(
            result["diversity"]["min_open_slot_difference"], 0.5)

        self.assert_drawer_shape(result, 4)
        selected = {trajectory["id"] for trajectory in result["trajectories"]}
        seen_selected = {tid for entries in result["slot_drawers"].values()
                         for entry in entries for tid in entry["selected_in"]}
        self.assertEqual(seen_selected, selected)
        self.assert_provenance_integrity(result, pool)


class UserSeedLock(AssemblerContracts):
    def test_exact_seed_is_preserved_in_every_trajectory(self):
        pool = {
            "task_id": "T-SEED",
            "form": "五绝",
            "rhyme_book": "平水韵",
            "user_seed_lines": [
                {"slot": 1, "text": "白日依山望", "lock_mode": "exact"},
            ],
            "slot_candidates": {
                "1": [line("S1-1", "白日依山尽")],
                "2": [line("S2-1", "黄河入海流"),
                      line("S2-2", "天气晚来秋"),
                      line("S2-3", "清泉石上流")],
                "3": [line("S3-1", "欲穷千里目"),
                      line("S3-2", "明月松间照"),
                      line("S3-3", "竹喧归浣女")],
                "4": [line("S4-1", "更上一层楼"),
                      line("S4-2", "清泉石上流"),
                      line("S4-3", "王孙自可留")],
            },
        }
        result = assembler.assemble_cloud(pool, top_k=3)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["theoretical_combinations"], 1 * 3 * 3 * 3)
        self.assertGreaterEqual(len(result["trajectories"]), 3)
        for trajectory in result["trajectories"]:
            locked = trajectory["lines"][0]
            self.assertEqual(locked["slot"], 1)
            self.assertEqual(locked["text"], "白日依山望")
            self.assertEqual(locked["provenance"], "USER_SEED")
            self.assertEqual(locked["candidate_id"], "SEED-1")
            self.assertTrue(locked["locked"])
            self.assertEqual(trajectory["features"]["provenance_mix"]["USER_SEED"], 1)
            self.assertEqual(trajectory["locked_slots"], [1])
        self.assertEqual(result["slot_drawers"]["1"][0]["text"], "白日依山望")
        self.assertEqual(result["slot_drawers"]["1"][0]["provenance"], "USER_SEED")
        self.assert_provenance_integrity(result, pool)

    def test_conflicting_exact_seeds_raise(self):
        pool = {
            "task_id": "T-SEED-CONFLICT",
            "form": "五绝",
            "user_seed_lines": [
                {"slot": 1, "text": "白日依山望", "lock_mode": "exact"},
                {"slot": 1, "text": "明月松间照", "lock_mode": "exact"},
            ],
            "slot_candidates": {
                "1": [line("S1-1", "白日依山尽")],
                "2": [line("S2-1", "黄河入海流")],
                "3": [line("S3-1", "欲穷千里目")],
                "4": [line("S4-1", "更上一层楼")],
            },
        }
        with self.assertRaises(ValueError):
            assembler.assemble_cloud(pool)

    def test_unknown_provenance_is_rejected(self):
        pool = {
            "task_id": "T-BAD-PROV",
            "form": "五绝",
            "slot_candidates": {
                "1": [line("S1-1", "白日依山尽", "VERBATIM")],
                "2": [line("S2-1", "黄河入海流")],
                "3": [line("S3-1", "欲穷千里目")],
                "4": [line("S4-1", "更上一层楼")],
            },
        }
        with self.assertRaises(ValueError):
            assembler.assemble_cloud(pool)


class FiveLvCouplets(AssemblerContracts):
    def pool(self):
        return {
            "task_id": "T-5LV",
            "form": "五律",
            "rhyme_book": "平水韵",
            "slot_candidates": {
                "1": [line("S1-1", "空山新雨后"),
                      line("S1-2", "白日依山尽")],
                "2": [line("S2-1", "天气晚来秋"),
                      line("S2-2", "黄河入海流")],
                "7": [line("S7-1", "随意春芳歇")],
                "8": [line("S8-1", "王孙自可留")],
            },
            "couplet_candidates": {
                "3-4": [
                    pair("C34-1", ["明月松间照", "清泉石上流"],
                         provenance=["VERBATIM_CORPUS", "ADAPTED_SYNTAX"]),
                    pair("C34-2", ["黄河入海流", "更上一层楼"]),
                ],
                "5-6": [
                    pair("C56-1", ["竹喧归浣女", "莲动下渔舟"]),
                    pair("C56-2", ["黄河入海流", "更上一层楼"]),
                ],
            },
        }

    def test_couplet_units_keep_both_coupled_lines(self):
        pool = self.pool()
        result = assembler.assemble_cloud(pool, top_k=3)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["theoretical_combinations"], 2 * 2 * 2 * 2)
        self.assertGreaterEqual(len(result["trajectories"]), 1)
        for trajectory in result["trajectories"]:
            texts = [item["text"] for item in trajectory["lines"]]
            self.assertEqual(texts[2:4], ["明月松间照", "清泉石上流"])
            self.assertEqual(texts[4:6], ["竹喧归浣女", "莲动下渔舟"])
            self.assertEqual(trajectory["pair_units"], [
                {"slots": [3, 4], "candidate_id": "C34-1"},
                {"slots": [5, 6], "candidate_id": "C56-1"},
            ])
            self.assertEqual(trajectory["lines"][2]["candidate_id"], "C34-1")
            self.assertEqual(trajectory["lines"][3]["candidate_id"], "C34-1")
            self.assertEqual(trajectory["lines"][4]["candidate_id"], "C56-1")
            self.assertEqual(trajectory["lines"][5]["candidate_id"], "C56-1")
            self.assertEqual(trajectory["lint"]["high_total"], 0)
        self.assertGreaterEqual(result["filter_stats"]["prosody_line_rejected"], 1)
        drawer = result["slot_drawers"]["3"]
        self.assertTrue(any(entry["candidate_id"] == "C34-1"
                            and entry["text"] == "明月松间照"
                            for entry in drawer))
        self.assert_provenance_integrity(result, pool)

    def test_couplets_on_quatrain_are_rejected(self):
        pool = {
            "task_id": "T-5JUE-COUPLET",
            "form": "五绝",
            "slot_candidates": {
                "1": [line("S1-1", "白日依山尽")],
                "2": [line("S2-1", "黄河入海流")],
                "3": [line("S3-1", "欲穷千里目")],
                "4": [line("S4-1", "更上一层楼")],
            },
            "couplet_candidates": {
                "3-4": [pair("C34-1", ["欲穷千里目", "更上一层楼"])],
            },
        }
        with self.assertRaises(ValueError):
            assembler.assemble_cloud(pool)


class LinjiangxianAssembly(AssemblerContracts):
    def pool(self):
        return {
            "task_id": "T-LJX",
            "form": "临江仙",
            "variant": "贺铸体",
            "rhyme_book": "词林正韵",
            "slot_candidates": {
                "1": [line("S1-1", "夜饮东坡醒复醉"),
                      line("S1-2", "长恨此身非我有", "ADAPTED_SYNTAX",
                           "写实白描")],
                "2": [line("S2-1", "归来仿佛三更"),
                      line("S2-2", "清风明月三更", "DERIVED_ORIGINAL",
                           "写实白描")],
                "3": [line("S3-1", "家童鼻息已雷鸣")],
                "4": [line("S4-1", "敲门都不应"),
                      line("S4-2", "小舟从此逝", "DERIVED_ORIGINAL",
                           "视角反转")],
                "5": [line("S5-1", "倚杖听江声"),
                      line("S5-2", "山色有无中", "DERIVED_ORIGINAL")],
                "6": [line("S6-1", "长恨此身非我有")],
                "7": [line("S7-1", "何时忘却营营"),
                      line("S7-2", "清风明月三更", "DERIVED_ORIGINAL",
                           "写实白描")],
                "8": [line("S8-1", "夜阑风静縠纹平")],
                "9": [line("S9-1", "小舟从此逝")],
                "10": [line("S10-1", "江海寄余生")],
            },
        }

    def test_tune_assembly_and_no_rhyme_repeat(self):
        pool = self.pool()
        result = assembler.assemble_cloud(pool, top_k=3, beam_width=64)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["resolved_form"], "临江仙/贺铸体")
        expected = 1
        for items in pool["slot_candidates"].values():
            expected *= len(items)
        self.assertEqual(result["theoretical_combinations"], expected)
        self.assertFalse(result["lint_relaxed"])
        self.assertGreaterEqual(len(result["trajectories"]), 1)
        widths = [7, 6, 7, 5, 5, 7, 6, 7, 5, 5]
        rhyme_slots = [2, 3, 5, 7, 8, 10]
        for trajectory in result["trajectories"]:
            self.assertEqual(len(trajectory["lines"]), 10)
            self.assertEqual([len(item["text"]) for item in trajectory["lines"]],
                             widths)
            finals = [trajectory["lines"][number - 1]["text"][-1]
                      for number in rhyme_slots]
            self.assertEqual(len(set(finals)), len(finals),
                             "同一韵组内不得重韵")
            for final in finals:
                readings = assembler.PROSODY.lookup_readings(
                    "词林正韵", final)[0]
                self.assertIn("第十一部",
                              {reading.group for reading in readings})
            self.assertEqual(trajectory["lint"]["rhyme_repeats"], 0)
            joined = {item["text"] for item in trajectory["lines"]}
            self.assertNotIn("山色有无中", joined)
            self.assertNotIn("两个黄鹂鸣翠柳", joined)
            self.assertNotIn("黄河入海流", joined)
        self.assertGreaterEqual(result["filter_stats"]["variant_rhyme_pruned"], 1)
        self.assertTrue(any(
            trajectory["features"]["provenance_mix"]["DERIVED_ORIGINAL"] > 0
            for trajectory in result["trajectories"]))
        self.assert_provenance_integrity(result, pool)
        self.assert_drawer_shape(result, 10)
        self.assertFalse(any(entry["text"] == "山色有无中"
                             for entry in result["slot_drawers"]["5"]))


class CleanlinessAndFilters(AssemblerContracts):
    def test_lint_relaxation_keeps_exact_seeds(self):
        pool = {
            "task_id": "T-LINT-RELAX",
            "form": "五绝",
            "rhyme_book": "平水韵",
            "user_seed_lines": [
                {"slot": 1, "text": "青山横北郭", "lock_mode": "exact"},
                {"slot": 3, "text": "客路青山外", "lock_mode": "exact"},
            ],
            "slot_candidates": {
                "2": [line("S2-1", "天气晚来秋"),
                      line("S2-2", "清泉石上流")],
                "4": [line("S4-1", "清泉石上流"),
                      line("S4-2", "王孙自可留")],
            },
        }
        result = assembler.assemble_cloud(pool, top_k=2)
        self.assertTrue(result["feasible"])
        self.assertTrue(result["lint_relaxed"])
        self.assertGreaterEqual(result["lint_threshold_used"], 1)
        self.assertEqual(result["strict_hard_passed_count"], 0)
        self.assertGreaterEqual(result["hard_passed_count"], 1)
        self.assertTrue(any("回退" in warning for warning in result["warnings"]))
        for trajectory in result["trajectories"]:
            self.assertEqual(trajectory["lines"][0]["text"], "青山横北郭")
            self.assertEqual(trajectory["lines"][2]["text"], "客路青山外")
            self.assertEqual(trajectory["lines"][0]["provenance"], "USER_SEED")
            self.assertGreaterEqual(trajectory["lint"]["high_total"], 1)
        self.assert_provenance_integrity(result, pool)

    def test_forbidden_variant_equivalence(self):
        pool = {
            "task_id": "T-FORBIDDEN",
            "form": "五绝",
            "rhyme_book": "平水韵",
            "forbidden_chars": ["風"],
            "slot_candidates": {
                "1": [line("S1-1", "客路青山外")],
                "2": [line("S2-1", "行舟绿水前")],
                "3": [line("S3-1", "乡书何处达")],
                "4": [line("S4-1", "风正一帆悬"),
                      line("S4-2", "归雁洛阳边")],
            },
        }
        result = assembler.assemble_cloud(pool)
        self.assertTrue(result["feasible"])
        self.assertGreaterEqual(result["filter_stats"]["forbidden_rejected"], 1)
        for trajectory in result["trajectories"]:
            self.assertNotIn("风正一帆悬",
                             {item["text"] for item in trajectory["lines"]})
            self.assertEqual(trajectory["lines"][3]["text"], "归雁洛阳边")

    def test_cross_line_season_conflict_is_pruned(self):
        pool = {
            "task_id": "T-SEASON",
            "form": "五绝",
            "slot_candidates": {
                "1": [line("S1-1", "空山新雨后"),
                      line("S1-2", "春眠不觉晓")],
                "2": [line("S2-1", "天气晚来秋")],
                "3": [line("S3-1", "明月松间照"),
                      line("S3-2", "独钓寒江雪")],
                "4": [line("S4-1", "清泉石上流")],
            },
        }
        result = assembler.assemble_cloud(pool, top_k=6)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["theoretical_combinations"], 4)
        self.assertEqual(result["hard_passed_count"], 3)
        self.assertGreaterEqual(result["filter_stats"]["season_time_pruned"], 1)
        for trajectory in result["trajectories"]:
            joined = {item["text"] for item in trajectory["lines"]}
            self.assertFalse({"春眠不觉晓", "独钓寒江雪"} <= joined)


class GehangAssembly(unittest.TestCase):
    def build(self, last):
        return {
            "task_id": "T-GEHANG",
            "form": "歌行",
            "line_count": 4,
            "rhyme_book": "平水韵",
            "slot_candidates": {
                "1": [line("S1", "空山新雨后")],
                "2": [line("S2", "天气晚来秋")],
                "3": [line("S3", "明月松间照")],
                "4": [line("S4", last)],
            },
        }

    def test_rhyme_change_is_required(self):
        changed = assembler.assemble_cloud(self.build("江清月近人"))
        self.assertTrue(changed["feasible"])
        self.assertEqual(changed["hard_passed_count"], 1)
        self.assertEqual(changed["trajectories"][0]["status"], "歌行自检符合")
        unchanged = assembler.assemble_cloud(self.build("清泉石上流"))
        self.assertFalse(unchanged["feasible"])
        self.assertEqual(unchanged["hard_passed_count"], 0)
        self.assertTrue(any("格律" in warning for warning in unchanged["warnings"]))


class CliContract(unittest.TestCase):
    def test_cli_reads_and_writes_utf8_json(self):
        pool = {
            "task_id": "T-CLI-五绝",
            "form": "五绝",
            "rhyme_book": "平水韵",
            "slot_candidates": {
                "1": [line("S1-1", "空山新雨后"),
                      line("S1-2", "春眠不觉晓")],
                "2": [line("S2-1", "天气晚来秋")],
                "3": [line("S3-1", "明月松间照"),
                      line("S3-2", "独钓寒江雪")],
                "4": [line("S4-1", "清泉石上流")],
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = Path(tmp) / "pool.json"
            out_path = Path(tmp) / "assembled.json"
            pool_path.write_text(
                json.dumps(pool, ensure_ascii=False), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-X", "utf8", "-B",
                 str(HERE / "cloud_assembler.py"),
                 "--pool", str(pool_path),
                 "--out", str(out_path),
                 "--top-k", "2", "--beam-width", "32"],
                capture_output=True, text=True, encoding="utf-8",
                cwd=str(HERE.parent),
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            stdout = json.loads(completed.stdout)
            self.assertEqual(stdout["task_id"], "T-CLI-五绝")
            self.assertIn("trajectories", stdout)
            self.assertLessEqual(len(stdout["trajectories"]), 2)
            self.assertEqual(stdout["top_k"], 2)
            self.assertEqual(stdout["beam_width"], 32)
            raw = out_path.read_text(encoding="utf-8")
            self.assertIn("五绝", raw)
            self.assertNotIn("\\u4e94", raw)
            saved = json.loads(raw)
            self.assertEqual(saved["task_id"], "T-CLI-五绝")
            self.assertEqual(saved["form"], "五绝")
            self.assertIsInstance(saved["elapsed_seconds"], float)


if __name__ == "__main__":
    unittest.main()
