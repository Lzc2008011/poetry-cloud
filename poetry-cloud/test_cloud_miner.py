"""R7-W1 种子蓝图与三源素材云召回的真实数据验收。

运行：
    python -X utf8 -B -m unittest discover -s poetry-cloud -p "test_cloud_miner.py" -v

全部只读真实库，不生成 fixture，不改写任何数据库或语料文件。
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cloud_miner as cm
import common

CONCORDANCE = cm.ROOT / "concordance" / "concordance.sqlite3"
KNOWLEDGE = cm.ROOT / "round4" / "mining" / "wenxin_knowledge.sqlite3"


def _db_snapshot(path):
    stat = Path(path).stat()
    return (stat.st_size, stat.st_mtime_ns)


class BlueprintTests(unittest.TestCase):
    def test_wujue_locked_first_line_infers_rhyme(self):
        seed = {
            "form": "五绝",
            "user_seed_lines": [{"slot": 1, "text": "黄河入海流", "lock_mode": "exact"}],
        }
        brief = cm.build_blueprint(seed)
        self.assertEqual(brief["form"], "五绝")
        self.assertEqual(brief["book"], "平水韵")
        # 首句入韵的谱式被种子平仄选中。
        self.assertEqual(brief["variant"], "平起首句入韵")
        self.assertEqual(brief["line_count"], 4)
        slots = brief["slots"]
        self.assertEqual([slot["unit_label"] for slot in slots], ["起", "承", "转", "结"])
        self.assertTrue(all(slot["char_len"] == 5 for slot in slots))
        self.assertTrue(slots[0]["is_rhyme"])
        self.assertEqual(slots[0]["rhyme_group_idx"], 1)
        self.assertEqual(slots[0]["locked_seed"]["text"], "黄河入海流")
        self.assertIsNone(slots[1]["locked_seed"])
        # 末字「流」自动推断出平水韵「十一尤」。
        self.assertEqual(brief["inferred_rhyme_groups"], {"1": ["十一尤"]})
        self.assertEqual(brief["effective_rhyme_groups"], {"1": ["十一尤"]})
        self.assertTrue(all(slot["is_rhyme"] for slot in (slots[0], slots[1], slots[3])))
        self.assertFalse(slots[2]["is_rhyme"])

    def test_qilu_middle_two_couplets(self):
        brief = cm.build_blueprint({"form": "七律"})
        slots = brief["slots"]
        self.assertEqual(brief["line_count"], 8)
        self.assertEqual([s["unit_label"] for s in slots],
                         ["首联上", "首联下", "颔联上", "颔联下",
                          "颈联上", "颈联下", "尾联上", "尾联下"])
        self.assertTrue(all(s["char_len"] == 7 for s in slots))
        # 默认仄/平起首句不入韵：偶数句押韵，且同属第 1 韵组。
        self.assertEqual([s["slot"] for s in slots if s["is_rhyme"]], [2, 4, 6, 8])
        self.assertEqual({s["rhyme_group_idx"] for s in slots if s["is_rhyme"]}, {1})
        # 中二联即颔联/颈联四句。
        self.assertEqual([s["unit_label"] for s in slots[2:6]],
                         ["颔联上", "颔联下", "颈联上", "颈联下"])

    def test_linjiangxian_hezhuti_blueprint(self):
        brief = cm.build_blueprint({"form": "临江仙", "variant": "贺铸体"})
        self.assertEqual(brief["form"], "临江仙/贺铸体")
        self.assertEqual(brief["variant_short"], "贺铸体")
        self.assertEqual(brief["book"], "词林正韵")
        slots = brief["slots"]
        self.assertEqual(brief["line_count"], 10)
        self.assertEqual(slots[5]["unit_label"], "过片")
        self.assertEqual(slots[0]["unit_label"], "上片第1句")
        self.assertEqual(slots[9]["unit_label"], "下片第5句")
        self.assertEqual([s["slot"] for s in slots if s["is_rhyme"]],
                         [2, 3, 5, 7, 8, 10])

    def test_qingyuan_hezhuti_blueprint(self):
        brief = cm.build_blueprint({"form": "青玉案", "variant": "贺铸体"})
        self.assertEqual(brief["form"], "青玉案/贺铸体")
        slots = brief["slots"]
        self.assertEqual(brief["line_count"], 12)
        self.assertEqual(slots[6]["unit_label"], "过片")
        self.assertEqual([s["slot"] for s in slots if s["is_rhyme"]],
                         [1, 2, 3, 6, 7, 8, 9, 12])

    def test_gexing_blueprint(self):
        brief = cm.build_blueprint({"form": "歌行"})
        self.assertTrue(brief["is_gexing"])
        self.assertEqual(brief["line_count"], cm.GEXING_LINES)
        slots = brief["slots"]
        self.assertTrue(all(s["char_len"] == cm.GEXING_CHAR_LEN for s in slots))
        self.assertTrue(all(s["unit_label"].startswith("歌行第") for s in slots))
        self.assertEqual([s["slot"] for s in slots if s["is_rhyme"]],
                         list(range(2, cm.GEXING_LINES + 1, 2)))
        # 歌行换韵：每个偶句自成一韵组。
        self.assertEqual([s["rhyme_group_idx"] for s in slots if s["is_rhyme"]],
                         list(range(1, cm.GEXING_LINES // 2 + 1)))

    def test_repeat_slot_records_source(self):
        brief = cm.build_blueprint({"form": "如梦令", "variant": "后唐庄宗体"})
        slots = brief["slots"]
        self.assertEqual(slots[5]["repeat_of"], 5)
        self.assertIsNone(slots[4]["repeat_of"])

    def test_invalid_seed_inputs(self):
        with self.assertRaises(ValueError):
            cm.build_blueprint({"form": "五绝",
                                "user_seed_lines": [{"slot": 2, "text": "六字句子不合长",
                                                     "lock_mode": "exact"}]})
        with self.assertRaises(ValueError):
            cm.build_blueprint({"form": "五绝", "user_seed_lines": [{"slot": 9, "text": "白日依山尽"}]})
        with self.assertRaises(ValueError):
            cm.build_blueprint({"form": "五绝", "rhyme_group": "不存在的韵"})
        with self.assertRaises(ValueError):
            cm.build_blueprint({"form": "五绝", "mode": "unknown-mode"})
        with self.assertRaises(ValueError):
            cm.build_blueprint({"form": "不存在的体式"})


@unittest.skipUnless(CONCORDANCE.exists(), "Requires rebuilt concordance/concordance.sqlite3")
class RecallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = (_db_snapshot(CONCORDANCE), _db_snapshot(KNOWLEDGE))
        cls.seed = {
            "form": "五绝",
            "scene": "秋夜独行",
            "emotion": "孤寂",
            "cues": "秋,月,江,舟",
            "user_seed_lines": [{"slot": 1, "text": "黄河入海流", "lock_mode": "exact"}],
        }
        started = time.perf_counter()
        cls.brief = cm.mine_cloud(cls.seed, lines_per_slot=8)
        cls.elapsed = time.perf_counter() - started

    def test_runs_under_five_seconds(self):
        self.assertLess(self.elapsed, 5.0)
        self.assertGreaterEqual(self.brief["elapsed_seconds"], 0.0)

    def test_top_level_shape_and_json(self):
        for key in ("blueprint", "corpus_line_cloud", "mining_hints",
                    "knowledge_cards", "elapsed_seconds", "provenance_policy"):
            self.assertIn(key, self.brief)
        self.assertEqual(self.brief["engine"], cm.ENGINE)
        # 可无损序列化为 UTF-8 JSON。
        encoded = json.dumps(self.brief, ensure_ascii=False)
        self.assertEqual(json.loads(encoded), self.brief)
        self.assertEqual(self.brief["provenance_policy"]["corpus"],
                         cm.PROVENANCE_POLICY["corpus"])

    def test_corpus_cloud_is_verbatim_real_corpus(self):
        cloud = self.brief["corpus_line_cloud"]
        self.assertEqual(cloud["provenance"], "VERBATIM_CORPUS")
        slots = cloud["slots"]
        self.assertTrue(slots["1"]["locked"])
        self.assertEqual(slots["1"]["lines"], [])
        total = 0
        db = common.open_readonly(CONCORDANCE)
        try:
            for slot_key, payload in slots.items():
                self.assertIn("unit_label", payload)
                for line in payload["lines"]:
                    total += 1
                    self.assertEqual(line["provenance"], "VERBATIM_CORPUS")
                    self.assertIsInstance(line["meter_fit"], (bool, type(None)))
                    self.assertIsInstance(line["cue_hits"], int)
                    self.assertEqual(len(line["text"]), payload["char_len"])
                    row = db.execute("SELECT text FROM lines WHERE id=?", (line["line_id"],)).fetchone()
                    self.assertIsNotNone(row)
                    # 原句逐字未改：数据库文本与召回文本完全一致。
                    self.assertEqual(row["text"], line["text"])
                    self.assertTrue(line["author"])
                    self.assertTrue(line["title"])
        finally:
            db.close()
        self.assertGreater(total, 0)
        self.assertEqual(total, cloud["total_lines"])
        # 韵位优先同韵部：首句推断为「十一尤」，第 2/4 句韵脚应落在同部。
        for slot_key in ("2", "4"):
            for line in slots[slot_key]["lines"]:
                self.assertIs(line["rhyme_match"], True, line)

    def test_corpus_has_three_million_lines(self):
        db = common.open_readonly(CONCORDANCE)
        try:
            count = db.execute("SELECT COUNT(*) FROM lines").fetchone()[0]
        finally:
            db.close()
        self.assertGreaterEqual(count, 3_000_000)

    def test_mining_hints_real(self):
        hints = self.brief["mining_hints"]
        self.assertEqual(hints["layer"], "STATISTICAL_HINT")
        self.assertIsNotNone(hints["cliche"])
        self.assertIn("warnings", hints["cliche"])
        self.assertIn("recommendations", hints["cliche"])
        self.assertEqual(hints["cliche"]["notice"], hints["notice"])
        # 五绝补 pivot 句位枢纽线索。
        self.assertIsNotNone(hints["pivot"])
        self.assertIn("distributions", hints["pivot"])

    def test_style_author_returns_real_examples(self):
        seed = {"form": "七律", "scene": "秋日登高", "emotion": "羁旅",
                "cues": "秋,山,江", "style_author": "杜甫"}
        brief = cm.mine_cloud(seed, lines_per_slot=4)
        author = brief["mining_hints"]["author"]
        self.assertIsNotNone(author)
        self.assertEqual(author["requested_name"], "杜甫")
        self.assertTrue(author["representative_examples"])
        for example in author["representative_examples"][:3]:
            self.assertTrue(example["sentence"])
            self.assertTrue(example["author"])

    def test_knowledge_card_and_register_guard(self):
        cards = self.brief["knowledge_cards"]
        self.assertEqual(cards["gate"], "CARD_TRIGGERED")
        self.assertTrue(cards["selected"])
        self.assertIsNotNone(cards["card"])
        self.assertTrue(cards["card"]["key_points"])
        self.assertIsInstance(cards["register_guard"], str)
        self.assertTrue(cards["register_guard"].strip())
        # 透明保留候选与门控分数。
        self.assertIn("top_score", cards)
        self.assertTrue(cards["candidates"])

    def test_linjiangxian_real_recall(self):
        seed = {"form": "临江仙", "variant": "贺铸体",
                "scene": "春江花月", "emotion": "别后相思", "cues": "春,花,江,月"}
        started = time.perf_counter()
        brief = cm.mine_cloud(seed, lines_per_slot=5)
        self.assertLess(time.perf_counter() - started, 5.0)
        slots = brief["corpus_line_cloud"]["slots"]
        # 每句位召回句长须与谱式一致。
        for payload in slots.values():
            for line in payload["lines"]:
                self.assertEqual(len(line["text"]), payload["char_len"])
        self.assertEqual(brief["knowledge_cards"]["gate"], "CARD_TRIGGERED")
        self.assertTrue(brief["knowledge_cards"]["register_guard"])

    def test_databases_untouched(self):
        after = (_db_snapshot(CONCORDANCE), _db_snapshot(KNOWLEDGE))
        self.assertEqual(self.before, after)


@unittest.skipUnless(CONCORDANCE.exists(), "Requires rebuilt concordance/concordance.sqlite3")
class CliTests(unittest.TestCase):
    def _run(self, args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-B", str(HERE / "cloud_miner.py"), *args],
            capture_output=True, cwd=str(cm.ROOT), check=False)

    def test_cli_writes_utf8_json_file(self):
        seed = {"form": "五绝", "cues": "秋,月"}
        with tempfile.TemporaryDirectory() as tmp:
            seed_path = Path(tmp) / "seed.json"
            out_path = Path(tmp) / "brief.json"
            seed_path.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
            result = self._run(["--seed", str(seed_path), "--out", str(out_path),
                                "--lines-per-slot", "4"])
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
            self.assertTrue(out_path.exists())
            brief = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(brief["blueprint"]["form"], "五绝")
            self.assertIn("corpus_line_cloud", brief)

    def test_cli_stdout_is_valid_utf8_json(self):
        seed = {"form": "歌行", "scene": "秋风", "cues": "秋,风"}
        with tempfile.TemporaryDirectory() as tmp:
            seed_path = Path(tmp) / "seed.json"
            seed_path.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
            result = self._run(["--seed", str(seed_path), "--lines-per-slot", "3"])
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
            payload = json.loads(result.stdout.decode("utf-8"))
            self.assertEqual(payload["blueprint"]["form"], "歌行")
            self.assertIn("秋", result.stdout.decode("utf-8"))

    def test_cli_reports_bad_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed_path = Path(tmp) / "seed.json"
            seed_path.write_text("[]", encoding="utf-8")
            result = self._run(["--seed", str(seed_path)])
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
