"""End-to-end tests for poetry-cloud/cloud_evolve.py (L3 引爆 + L4 共创卡片).

Run from the repository root::

    python -X utf8 -B -m unittest discover -s poetry-cloud \
        -p "test_cloud_evolve.py" -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import cloud_evolve as evolve  # noqa: E402
import cloud_miner  # noqa: E402


def line(candidate_id, text, provenance="VERBATIM_CORPUS", axis="写实白描", **extra):
    return {"id": candidate_id, "text": text, "provenance": provenance,
            "axis": axis, **extra}


def synthetic_pool():
    """五绝定稿池：6×6×6×6 = 1296 组合，含硬筛与互异择优。"""
    return {
        "task_id": "T-5JUE-1296",
        "form": "五绝",
        "rhyme_book": "平水韵",
        "forbidden_chars": ["花"],
        "slot_candidates": {
            "1": [line("S1-1", "白日依山尽"), line("S1-2", "空山新雨后", axis="意象通感"),
                  line("S1-3", "明月松间照"), line("S1-4", "青山横北郭", "DERIVED_ORIGINAL"),
                  line("S1-5", "春眠不觉晓", axis="视角反转"), line("S1-6", "花落知多少", "ADAPTED_SYNTAX")],
            "2": [line("S2-1", "黄河入海流"), line("S2-2", "天气晚来秋"),
                  line("S2-3", "清泉石上流"), line("S2-4", "莲动下渔舟"),
                  line("S2-5", "江清月近人"), line("S2-6", "春风花草香")],
            "3": [line("S3-1", "欲穷千里目"), line("S3-2", "明月松间照"),
                  line("S3-3", "竹喧归浣女"), line("S3-4", "客路青山外"),
                  line("S3-5", "独钓寒江雪"), line("S3-6", "黄河入海流")],
            "4": [line("S4-1", "更上一层楼"), line("S4-2", "清泉石上流"),
                  line("S4-3", "王孙自可留"), line("S4-4", "江清月近人"),
                  line("S4-5", "春风花草香"), line("S4-6", "更上一层楼外")],
        },
    }


def seeded_pool():
    """带 exact USER_SEED 的五绝池：第 1 句锁定“明月松间照”。"""
    pool = synthetic_pool()
    pool["task_id"] = "T-5JUE-SEED"
    pool["user_seed_lines"] = [{"slot": 1, "text": "明月松间照", "lock_mode": "exact"}]
    return pool


def write_json(path, payload):
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
    return Path(path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def verdict_for(key_path, winner_id):
    """构造让指定候选整体获胜的匿名裁决。"""
    key = read_json(key_path)
    entries = []
    for matchup in key["matchups"]:
        if matchup["alpha_id"] == winner_id:
            entries.append({"matchup_id": matchup["matchup_id"], "winner": "Alpha"})
        elif matchup["beta_id"] == winner_id:
            entries.append({"matchup_id": matchup["matchup_id"], "winner": "Beta"})
        else:
            entries.append({"matchup_id": matchup["matchup_id"], "winner": "Tie"})
    return {"reviewer": "unit-judge", "matchups": entries}


class EvolveEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembled = evolve.assemble_pool(synthetic_pool(), top_k=3)
        cls.state = evolve.normalize_state(cls.assembled)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def lineage_path(self, name):
        handle, path = tempfile.mkstemp(prefix=name, suffix=".jsonl", dir=str(HERE))
        os.close(handle)
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))
        return Path(path)

    # -- L0/L1/L2 衔接 -----------------------------------------------------

    def test_assembler_output_normalises_to_state(self):
        self.assertTrue(self.assembled["feasible"])
        self.assertEqual([item["id"] for item in self.assembled["trajectories"]],
                         ["T1", "T2", "T3"])
        self.assertEqual(self.state["schema"], evolve.STATE_SCHEMA)
        self.assertEqual(self.state["selected"], "T1")
        self.assertEqual(self.state["slot_count"], 4)
        self.assertEqual(self.state["forbidden_chars"], ["花"])
        self.assertEqual(set(self.state["slot_drawers"]), {"1", "2", "3", "4"})
        self.assertIn("T1", self.state["drafts"])

    @unittest.skipUnless((ROOT / "concordance" / "concordance.sqlite3").exists(),
                         "Requires rebuilt concordance/concordance.sqlite3")
    def test_miner_to_pool_to_assembler(self):
        seed = {"form": "五绝", "scene": "秋夜独行", "emotion": "孤寂",
                "cues": "秋,月,江,舟",
                "user_seed_lines": [{"slot": 1, "text": "黄河入海流",
                                     "lock_mode": "exact"}]}
        brief = cloud_miner.mine_cloud(seed, lines_per_slot=8)
        pool = evolve.pool_from_brief(brief)
        self.assertEqual(pool["form"], "五绝")
        self.assertEqual(pool["user_seed_lines"][0]["text"], "黄河入海流")
        self.assertTrue(pool["slot_candidates"])
        for items in pool["slot_candidates"].values():
            for item in items:
                self.assertEqual(item["provenance"], "VERBATIM_CORPUS")
                self.assertEqual(len(item["text"]), 5)
        assembled = evolve.assemble_pool(pool, top_k=3)
        self.assertTrue(assembled["feasible"])
        state = evolve.normalize_state(assembled)
        self.assertEqual(state["drafts"]["T1"]["lines"][0]["text"], "黄河入海流")
        self.assertTrue(state["drafts"]["T1"]["lines"][0]["locked"])

    # -- L3 prepare ---------------------------------------------------------

    def test_prepare_protects_exact_user_seed(self):
        assembled = evolve.assemble_pool(seeded_pool(), top_k=3)
        state = evolve.normalize_state(assembled)
        self.assertTrue(state["drafts"]["T1"]["lines"][0]["locked"])
        with self.assertRaisesRegex(ValueError, "USER_SEED"):
            evolve.prepare_local_burst(
                state, [1], [{"text": "白日依山尽"}],
                blind_out=self.dir / "b.json", key_out=self.dir / "k.json")
        # 引爆非锁定句位仍然可行。
        report = evolve.prepare_local_burst(
            state, [3], [{"text": "竹喧归浣女"}],
            blind_out=self.dir / "b.json", key_out=self.dir / "k.json")
        self.assertEqual(report["candidates_passed"], 1)

    @unittest.skipUnless((ROOT / "concordance" / "concordance.sqlite3").exists(),
                         "Requires rebuilt concordance/concordance.sqlite3")
    def test_real_corpus_full_chain_reaches_card(self):
        """真实语料：mine → pool → assemble → burst → finalize → render。"""
        seed = {"form": "五绝", "scene": "秋夜独行", "emotion": "孤寂",
                "cues": "秋,月,江,舟",
                "user_seed_lines": [{"slot": 1, "text": "黄河入海流",
                                     "lock_mode": "exact"}]}
        brief = cloud_miner.mine_cloud(seed, lines_per_slot=12)
        assembled = evolve.assemble_pool(evolve.pool_from_brief(brief), top_k=3)
        state = evolve.normalize_state(assembled)
        candidates = [{"text": entry["text"], "provenance": entry["provenance"]}
                      for entry in state["slot_drawers"]["3"]]
        report = evolve.prepare_local_burst(
            state, [3], candidates,
            blind_out=self.dir / "blind.json", key_out=self.dir / "key.json")
        self.assertGreaterEqual(report["candidates_passed"], 1)
        self.assertGreaterEqual(report["matchups"], 1)
        write_json(self.dir / "verdict.json", {
            "reviewer": "real-chain",
            "matchups": [{"matchup_id": item["matchup_id"], "winner": "Alpha"}
                         for item in read_json(self.dir / "blind.json")["matchups"]]})
        finalized = evolve.finalize_local_burst(
            self.dir / "key.json", self.dir / "verdict.json")
        winner = finalized["state"]["drafts"][finalized["state"]["selected"]]
        self.assertEqual(winner["lines"][0]["text"], "黄河入海流")
        self.assertTrue(winner["lines"][0]["locked"])
        card = evolve.render_cloud_card(finalized["state"])
        self.assertIn("## 一、收敛终稿", card)
        self.assertIn("## 三、局部演化谱系", card)

    def test_prepare_filters_and_reports_rejections(self):
        report = evolve.prepare_local_burst(
            self.state, [3],
            [{"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"},
             {"text": "太短"},
             {"text": "花落知多少"}],
            blind_out=self.dir / "blind.json", key_out=self.dir / "key.json")
        self.assertEqual(report["candidates_passed"], 1)
        self.assertEqual(report["candidates_rejected"], 2)
        reasons = "；".join("，".join(item["reasons"]) for item in report["rejected"])
        self.assertIn("句长不符", reasons)
        self.assertIn("禁用字", reasons)
        self.assertEqual(report["target_slots"], [3])
        self.assertEqual(report["held_slots"], [1, 2, 4])
        self.assertEqual(report["matchups"], 1)

    def test_prepare_blind_pack_is_anonymous(self):
        evolve.prepare_local_burst(
            self.state, [3], [{"text": "竹喧归浣女"}],
            blind_out=self.dir / "blind.json", key_out=self.dir / "key.json")
        blind = read_json(self.dir / "blind.json")
        key = read_json(self.dir / "key.json")
        self.assertNotIn("candidates", blind)
        self.assertNotIn("burst", blind)
        for matchup in blind["matchups"]:
            self.assertEqual(set(matchup), {"matchup_id", "alpha", "beta"})
            self.assertEqual(set(matchup["alpha"]), {"text"})
        self.assertNotIn("D0_original", json.dumps(blind, ensure_ascii=False))
        self.assertIn("burst", key)
        self.assertEqual(key["burst"]["schema"], evolve.BURST_KEY_SCHEMA)
        self.assertEqual(key["burst"]["target_slots"], [3])
        self.assertEqual(sorted(key["burst"]["replacements"]), ["R1_slot_3"])

    # -- L3 finalize --------------------------------------------------------

    def test_finalize_promotes_winning_revision(self):
        evolve.prepare_local_burst(
            self.state, [3],
            [{"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"}],
            blind_out=self.dir / "blind.json", key_out=self.dir / "key.json")
        write_json(self.dir / "verdict.json",
                   verdict_for(self.dir / "key.json", "R1_slot_3"))
        lineage = self.lineage_path("evolve-promote")
        result = evolve.finalize_local_burst(
            self.dir / "key.json", self.dir / "verdict.json", lineage_path=lineage)
        self.assertTrue(result["promoted"])
        self.assertEqual(result["winner_id"], "R1_slot_3")
        self.assertTrue(result["revision_beat_initial"])
        self.assertEqual(result["state"]["selected"], "R1_slot_3")
        self.assertEqual(result["state"]["evolution"][-1]["promoted"], True)
        nodes = [json.loads(row) for row in lineage.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(nodes), 3)  # D0 + R1 + select
        self.assertEqual(nodes[0]["draft_id"].split(":")[-1], "D0_original")
        self.assertEqual(nodes[1]["operation"], "revise")
        self.assertEqual(nodes[1]["provenance"]["original_lines"], ["欲穷千里目"])
        self.assertEqual(nodes[1]["provenance"]["replacement_lines"], ["竹喧归浣女"])
        self.assertEqual(nodes[2]["operation"], "select")

    def test_two_round_evolution_appends_lineage(self):
        lineage = self.lineage_path("evolve-rounds")
        first = evolve.prepare_local_burst(
            self.state, [3], [{"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"}],
            blind_out=self.dir / "b1.json", key_out=self.dir / "k1.json")
        write_json(self.dir / "v1.json", verdict_for(self.dir / "k1.json", "R1_slot_3"))
        round1 = evolve.finalize_local_burst(
            self.dir / "k1.json", self.dir / "v1.json", lineage_path=lineage)
        second = evolve.prepare_local_burst(
            round1["state"], [2], [{"text": "黄河入海流", "provenance": "VERBATIM_CORPUS"}],
            blind_out=self.dir / "b2.json", key_out=self.dir / "k2.json")
        self.assertNotEqual(first["task_id"], second["task_id"])
        write_json(self.dir / "v2.json", verdict_for(self.dir / "k2.json", "R1_slot_2"))
        round2 = evolve.finalize_local_burst(
            self.dir / "k2.json", self.dir / "v2.json", lineage_path=lineage)
        self.assertEqual([item["round"] for item in round2["state"]["evolution"]], [1, 2])
        self.assertEqual(round2["state"]["selected"], "R1_slot_2")
        nodes = [json.loads(row) for row in lineage.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(nodes), 6)  # 两轮各 D0 + R + select
        card = evolve.render_cloud_card(round2["state"])
        self.assertIn("第2轮", card)
        self.assertIn("第1轮", card)

    def test_finalize_elite_guard_holds_original(self):
        evolve.prepare_local_burst(
            self.state, [3],
            [{"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"}],
            blind_out=self.dir / "blind.json", key_out=self.dir / "key.json")
        write_json(self.dir / "verdict.json",
                   verdict_for(self.dir / "key.json", "D0_original"))
        lineage = self.lineage_path("evolve-hold")
        result = evolve.finalize_local_burst(
            self.dir / "key.json", self.dir / "verdict.json", lineage_path=lineage)
        self.assertFalse(result["promoted"])
        self.assertEqual(result["winner_id"], "D0_original")
        self.assertFalse(result["revision_beat_initial"])
        self.assertTrue(result["elite_guard"]["elite_fallback_used"])
        self.assertEqual(result["state"]["selected"], "D0_original")
        evolution = result["evolution"]
        self.assertEqual(evolution["non_qualified_revisions"], ["R1_slot_3"])
        self.assertEqual(evolution["winner_id"], "D0_original")
        nodes = [json.loads(row) for row in lineage.read_text(encoding="utf-8").splitlines()]
        revise = [node for node in nodes if node["operation"] == "revise"][0]
        self.assertTrue(json.loads(revise["cost_and_gain"])["blocked_by_elite_guard"])
        # 原稿文本零退化。
        self.assertEqual(result["state"]["drafts"]["D0_original"]["text"],
                         self.state["drafts"]["T1"]["text"])

    # -- L4 swap ------------------------------------------------------------

    def test_swap_from_drawer_and_free_text(self):
        drawer = self.state["slot_drawers"]["3"]
        entry = drawer[2]  # 竹喧归浣女：嵌回当前 T1 合律
        swapped = evolve.swap_slot(self.state, 3, 3)
        self.assertEqual(swapped["selected"], "H1_slot_3")
        draft = swapped["drafts"]["H1_slot_3"]
        self.assertEqual(draft["lines"][2]["text"], entry["text"])
        self.assertEqual(draft["lines"][2]["provenance"], entry["provenance"])
        self.assertTrue(swapped["feedback"]["prosody"]["ok"])
        self.assertEqual(swapped["feedback"]["lint"]["high_total"], 0)
        self.assertEqual(swapped["swap"]["parent_id"], "T1")
        # 用户自拟新句：默认 USER_SEED 并重新体检。
        custom = evolve.swap_slot(self.state, 3, "独钓寒江雪")
        line3 = custom["drafts"][custom["selected"]]["lines"][2]
        self.assertEqual(line3["provenance"], "USER_SEED")
        self.assertTrue(line3["locked"])
        self.assertEqual(custom["feedback"]["slot"], 3)
        # 句长变化不被静默接受：反馈里明确提示。
        wrong = evolve.swap_slot(self.state, 3, "春风又绿江南岸")
        self.assertFalse(wrong["feedback"]["width_ok"])
        self.assertFalse(wrong["feedback"]["prosody"]["ok"])
        # 抽屉序号越界报错，且不修改原状态。
        with self.assertRaises(ValueError):
            evolve.swap_slot(self.state, 3, 99)
        self.assertEqual(self.state["selected"], "T1")

    # -- L4 render ----------------------------------------------------------

    def test_render_card_has_all_sections(self):
        evolve.prepare_local_burst(
            self.state, [3], [{"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"}],
            blind_out=self.dir / "blind.json", key_out=self.dir / "key.json")
        write_json(self.dir / "verdict.json",
                   verdict_for(self.dir / "key.json", "R1_slot_3"))
        finalized = evolve.finalize_local_burst(
            self.dir / "key.json", self.dir / "verdict.json")
        card = evolve.render_cloud_card(finalized["state"])
        for heading in ("# 诗云共创卡片", "## 一、收敛终稿", "## 二、三条立意路线初稿",
                        "## 三、局部演化谱系", "## 四、精品句云抽屉"):
            self.assertIn(heading, card)
        self.assertIn("[古句原引]", card)
        self.assertIn("筛选漏斗", card)
        self.assertIn("晋升", card)
        self.assertIn("--drawer-index", card)
        self.assertIn("T1", card)
        # 无演化史时给出温和提示，而不是空章节。
        plain = evolve.render_cloud_card(self.state)
        self.assertIn("尚无局部演化记录", plain)

    # -- CLI：6 个子命令全部实跑 -------------------------------------------

    def run_cli(self, *args):
        done = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(HERE / "cli.py"), "cloud", *args],
            cwd=str(ROOT), capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def test_cli_cloud_all_six_subcommands(self):
        work = self.dir
        if (ROOT / "concordance" / "concordance.sqlite3").exists():
            seed_path = write_json(work / "seed.json", {
                "form": "五绝", "scene": "秋夜独行", "emotion": "孤寂",
                "cues": "秋,月,江,舟"})
            brief_path = work / "brief.json"
            self.run_cli("mine", "--seed", str(seed_path), "--out", str(brief_path),
                         "--lines-per-slot", "6")
            self.assertIn("corpus_line_cloud", read_json(brief_path))

        pool_path = write_json(work / "pool.json", synthetic_pool())
        assembled_path = work / "assembled.json"
        self.run_cli("assemble", "--pool", str(pool_path), "--out", str(assembled_path),
                     "--top-k", "3")
        assembled = read_json(assembled_path)
        self.assertTrue(assembled["feasible"])
        self.assertEqual(assembled["forbidden_chars"], ["花"])

        request_path = write_json(work / "burst.json", {
            "state": assembled,
            "target_slots": [3],
            "replacement_candidates": [
                {"text": "竹喧归浣女", "provenance": "VERBATIM_CORPUS"}]})
        blind_path = work / "blind.json"
        key_path = work / "key.json"
        self.run_cli("burst-prepare", "--input", str(request_path),
                     "--blind-out", str(blind_path), "--key-out", str(key_path))
        blind = read_json(blind_path)
        self.assertTrue(blind["matchups"])
        verdict_path = write_json(work / "verdict.json", {
            "reviewer": "cli-judge",
            "matchups": [{"matchup_id": item["matchup_id"], "winner": "Alpha"}
                         for item in blind["matchups"]]})

        lineage = self.lineage_path("evolve-cli")
        result_path = work / "result.json"
        self.run_cli("burst-finalize", "--key", str(key_path),
                     "--verdict", str(verdict_path), "--output", str(result_path),
                     "--lineage", str(lineage))
        finalized = read_json(result_path)
        self.assertIn("state", finalized)
        self.assertIn("promoted", finalized)
        self.assertGreaterEqual(len(lineage.read_text(encoding="utf-8").splitlines()), 3)

        swapped_path = work / "swapped.json"
        self.run_cli("swap", "--state", str(assembled_path), "--slot", "3",
                     "--drawer-index", "3", "--out", str(swapped_path))
        swapped = read_json(swapped_path)
        self.assertNotEqual(swapped["selected"], "T1")
        self.assertTrue(swapped["feedback"]["slot"] == 3)

        card_path = work / "card.md"
        self.run_cli("render", "--state", str(swapped_path), "--out", str(card_path))
        card = card_path.read_text(encoding="utf-8")
        self.assertTrue(card.startswith("# 诗云共创卡片"))
        self.assertIn("## 四、精品句云抽屉", card)


if __name__ == "__main__":
    unittest.main()
