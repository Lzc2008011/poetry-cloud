"""Unit tests for the Wenxin Round 5 Holdout-8 evaluation toolkit.

Run from the repository root::

    python -X utf8 -B -m unittest discover -s experiments/round5_eval -p "test_*.py" -v

The tests use real classical poems as compliant fixtures, synthetic boundary
samples for every hard-constraint violation, and in-memory blind/review packs
for the aggregation logic.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import aggregate_holdout8 as agg  # noqa: E402
import run_eval_harness as harness  # noqa: E402
import verify_hard as vh  # noqa: E402


# ---------------------------------------------------------------------------
# Compliant fixtures (real classical poems, all hard constraints satisfied)
# ---------------------------------------------------------------------------

FIXTURES = {
    "HO01": "白日依山尽，黄河入海流。欲穷千里目，更上一层楼。",  # 王之涣《登鹳雀楼》
    "HO02": "朝辞白帝彩云间，千里江陵一日还。两岸猿声啼不住，轻舟已过万重山。",  # 李白《早发白帝城》
    "HO03": "空山新雨後，天气晚来秋。明月松间照，清泉石上流。竹喧归浣女，莲动下渔舟。随意春芳歇，王孙自可留。",  # 王维《山居秋暝》
    "HO04": "相见时难别亦难，东风无力百花残。春蚕到死丝方尽，蜡炬成灰泪始干。晓镜但愁云鬓改，夜吟应觉月光寒。蓬山此去无多路，青鸟殷勤为探看。",  # 李商隐《无题》
    "HO05": "夜饮东坡醒复醉，归来仿佛三更。家童鼻息已雷鸣。敲门都不应，倚杖听江声。长恨此身非我有，何时忘却营营。夜阑风静縠纹平。小舟从此逝，江海寄余生。",  # 苏轼《临江仙》
    "HO06": "明月几时有，把酒问青天。不知天上宫阙，今夕是何年。我欲乘风归去，又恐琼楼玉宇，高处不胜寒。起舞弄清影，何似在人间。转朱阁，低绮户，照无眠。不应有恨，何事长向别时圆？人有悲欢离合，月有阴晴圆缺，此事古难全。但愿人长久，千里共婵娟。",  # 苏轼《水调歌头》
    # 严格集句：第 1 句锁定王维原句，其余三句均逐字取自语料库且非《山居秋暝》。
    "HO07": "明月松間照，空山一磬秋。春泉青似淀，鶴去白雲留。",
    "HO08": "北风卷地白草折，胡天八月即飞雪。忽如一夜春风来，千树万树梨花开。散入珠帘湿罗幕，狐裘不暖锦衾薄。将军角弓不得控，都护铁衣冷难着。瀚海阑干百丈冰，愁云惨淡万里凝。中军置酒饮归客，胡琴琵琶与羌笛。纷纷暮雪下辕门，风掣红旗冻不翻。轮台东门送君去，去时雪满天山路。山回路转不见君，雪上空留马行处。",  # 岑参《白雪歌送武判官归京》，18 句
}

ORDER = [f"HO{i:02d}" for i in range(1, 9)]

# 12 句七言，句脚全在平水韵十一尤，用于验证“未换韵”检测。
SINGLE_RHYME = (
    "春江夜雨送行舟，碧水东流到晚秋。远岸寒山凝暮愁，孤城落日下高楼。"
    "客心千里寄归舟，江上西风动客愁。白露横江一叶舟，青枫浦上使人愁。"
    "雁字回时月满楼，渔灯明灭照汀洲。谁家玉笛弄清秋，一曲凉州万古愁。"
)


def join_lines(lines: list[str], end: str = "。") -> str:
    return "，".join(lines) + end


def clean_document(task_ids=None, condition="TEST", executor="unit-test") -> dict:
    task_ids = task_ids or ORDER
    return {
        "condition": condition,
        "executor": executor,
        "drafts": [{"task_id": tid, "text": FIXTURES[tid]} for tid in task_ids],
    }


class VerifyHardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = vh.load_benchmark()
        cls.tasks = {task["id"]: task for task in cls.bench["tasks"]}

    def verify(self, task_id, text):
        return vh.verify_entry(self.tasks[task_id], text)

    def assert_hard_pass(self, task_id, text):
        report = self.verify(task_id, text)
        self.assertTrue(report["hard_pass"], msg=f"{task_id} issues={report['issues']}")
        self.assertEqual(report["issues"], [])
        return report

    def assert_hard_fail(self, task_id, text, needle):
        report = self.verify(task_id, text)
        self.assertFalse(report["hard_pass"], msg=f"{task_id} unexpectedly passed")
        self.assertTrue(
            any(needle in issue for issue in report["issues"]),
            msg=f"{task_id} expected {needle!r} in {report['issues']}",
        )
        return report

    def test_benchmark_is_frozen_holdout8(self):
        self.assertEqual(len(self.bench["tasks"]), 8)
        self.assertEqual([task["id"] for task in self.bench["tasks"]], ORDER)

    def test_all_eight_compliant_fixtures_pass(self):
        for task_id in ORDER:
            with self.subTest(task_id=task_id):
                self.assert_hard_pass(task_id, FIXTURES[task_id])

    def test_document_pass_rate_is_complete(self):
        report = vh.verify_document(clean_document())
        self.assertEqual(report["passed"], 8)
        self.assertEqual(report["total"], 8)
        self.assertEqual(report["pass_rate"], 1.0)

    def test_document_missing_draft_fails(self):
        report = vh.verify_document(clean_document(["HO01"]))
        self.assertEqual(report["passed"], 1)
        self.assertEqual(report["total"], 8)
        missing = [row for row in report["tasks"] if "缺少该题稿件" in row["issues"]]
        self.assertEqual(len(missing), 7)

    # -- HO01 -------------------------------------------------------------
    def test_ho01_forbidden_chars_simplified_and_variant(self):
        self.assert_hard_fail("HO01", "白日依山雨，黄河入海流。欲穷千里目，更上一层楼。", "命中禁字: 雨")
        self.assert_hard_fail(
            "HO01",
            "白日依山盡，黃河入海流。欲窮千里目，靜上一層樓。",
            "命中禁字: 静",
        )
        self.assert_hard_fail(
            "HO01",
            "白日依山盡，黃河入海流。欲窮千里目，更上濕層樓。",
            "命中禁字: 湿",
        )

    # -- HO02 -------------------------------------------------------------
    def test_ho02_forbidden_terms_simplified_and_traditional(self):
        modern = "朝辞白帝彩云间，千里江陵一日还。两岸猿声啼不住，乡愁已过万重山。"
        traditional = "朝辭白帝彩雲間，千里江陵一日還。兩岸猿聲啼不住，鄉愁已過萬重山。"
        self.assert_hard_fail("HO02", modern, "命中禁词: 乡愁")
        self.assert_hard_fail("HO02", traditional, "命中禁词: 乡愁")

    # -- HO03 -------------------------------------------------------------
    def test_ho03_requires_five_lu(self):
        self.assert_hard_fail("HO03", FIXTURES["HO01"], "句数")

    # -- HO04 -------------------------------------------------------------
    def test_ho04_forbidden_term(self):
        text = FIXTURES["HO04"].replace("春蚕到死丝方尽", "青春到死丝方尽")
        self.assert_hard_fail("HO04", text, "命中禁词: 青春")

    # -- HO05 -------------------------------------------------------------
    def test_ho05_char_count_enforced(self):
        shortened = (
            "夜饮东坡醒复醉，归来仿佛三更。家童鼻息已雷鸣。敲门都不应，倚杖听江声。"
            "长恨此身非我有，何时忘却营营。夜阑风静縠纹平。小舟从此逝，江海寄。"
        )
        report = self.assert_hard_fail("HO05", shortened, "字数应为 60")
        self.assertEqual(report["details"]["char_count"], 58)

    # -- HO06 -------------------------------------------------------------
    def test_ho06_repeated_rhyme_detected(self):
        text = FIXTURES["HO06"].replace("千里共婵娟", "千里共娟天")
        report = self.assert_hard_fail("HO06", text, "重韵")
        self.assertTrue(report["details"]["repeated_rhyme_chars"])

    def test_ho06_compliant_has_no_repeated_rhyme(self):
        report = self.assert_hard_pass("HO06", FIXTURES["HO06"])
        self.assertEqual(report["details"]["repeated_rhyme_chars"], [])

    # -- HO07 -------------------------------------------------------------
    def test_ho07_compliant_cento(self):
        report = self.assert_hard_pass("HO07", FIXTURES["HO07"])
        self.assertEqual(report["details"]["cross_line_repeats"], 0)
        self.assertEqual(report["details"]["lines"][0], "明月松間照")
        cento = {item["slot"]: item for item in report["details"]["cento_report"]}
        for slot in (2, 3, 4):
            self.assertGreaterEqual(cento[slot]["exact_corpus_hits"], 1)
            self.assertGreaterEqual(cento[slot]["non_excluded_hits"], 1)

    def test_ho07_locked_line_must_be_traditional(self):
        simplified = "明月松间照，空山一磬秋。春泉青似淀，鶴去白雲留。"
        self.assert_hard_fail("HO07", simplified, "锁定句位 1 不符")

    def test_ho07_line_must_exist_verbatim(self):
        fake = "明月松間照，空山一磬秋。春泉青似淀，虚句本無憑。"
        self.assert_hard_fail("HO07", fake, "未在语料库中检出逐字原文")

    def test_ho07_excludes_same_source_poem(self):
        borrowed = "明月松間照，清泉石上流。春泉青似淀，鶴去白雲留。"
        self.assert_hard_fail("HO07", borrowed, "仅出自被排除的原篇")

    def test_ho07_reports_cross_line_repeats_without_failing(self):
        repeated = "明月松間照，空山一磬秋。深山秋事早，鶴去白雲留。"
        report = self.verify("HO07", repeated)
        self.assertTrue(report["hard_pass"], msg=report["issues"])
        self.assertGreater(report["details"]["cross_line_repeats"], 0)
        self.assertIn("山", report["details"]["repeated_chars"])
        self.assertIn("秋", report["details"]["repeated_chars"])

    # -- HO08 -------------------------------------------------------------
    def test_ho08_compliant_geXing(self):
        report = self.assert_hard_pass("HO08", FIXTURES["HO08"])
        self.assertEqual(report["details"]["line_count"], 18)
        self.assertGreaterEqual(report["details"]["distinct_group_count"], 2)

    def test_ho08_line_count_bounds(self):
        lines = vh.form_check.split_text(FIXTURES["HO08"])
        eleven = join_lines(lines[:11])
        nineteen = join_lines(lines + ["额外一句七言诗"])
        self.assert_hard_fail("HO08", eleven, "句数应为 12–18")
        self.assert_hard_fail("HO08", nineteen, "句数应为 12–18")

    def test_ho08_requires_rhyme_change(self):
        self.assert_hard_fail("HO08", SINGLE_RHYME, "未换韵")

    def test_ho08_rejects_absurd_line_length(self):
        lines = vh.form_check.split_text(SINGLE_RHYME)
        lines[0] = "春江"
        self.assert_hard_fail("HO08", join_lines(lines), "字数不合理")


class HarnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = vh.load_benchmark()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tmpdir = Path(cls.tmp.name)
        cls.condition_paths = {}
        for arm in ("A", "B-Gated", "C3"):
            suffix = {"A": "", "B-Gated": "春", "C3": "秋"}[arm]
            doc = {
                "condition": f"cond_{arm}",
                "executor": f"exec_{arm}",
                "drafts": [
                    {"task_id": tid, "text": FIXTURES[tid] + suffix, "author_notes": "secret notes"}
                    for tid in ORDER
                ],
            }
            path = cls.tmpdir / f"cond_{arm}.json"
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            cls.condition_paths[arm] = path
        cls.arms = {
            arm: harness.load_condition(path, arm) for arm, path in cls.condition_paths.items()
        }

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def build(self, seed=42):
        return harness.build_packages(self.bench, self.arms, seed=seed)

    def test_twenty_four_matches_in_three_pairs(self):
        package = self.build()
        self.assertEqual(package["match_count"], 24)
        self.assertEqual(package["pair_counts"], {"AB": 8, "AC": 8, "BC": 8})
        ids = [match["match_id"] for match in package["matches"]]
        self.assertEqual(len(ids), len(set(ids)))
        for tid in ORDER:
            self.assertEqual(sum(1 for m in package["matches"] if m["task_id"] == tid), 3)

    def test_blind_pack_fields_are_strictly_minimal(self):
        package = self.build()
        for match in package["matches"]:
            self.assertEqual(set(match), set(harness.ALLOWED_MATCH_KEYS))
            for forbidden in harness.FORBIDDEN_KEYS:
                self.assertNotIn(forbidden, match)

    def test_no_identifying_metadata_in_serialized_pack(self):
        package = self.build()
        blob = json.dumps(package["matches"], ensure_ascii=False)
        for token in ("author_notes", "route_card", "lineage", "exec_A", "exec_B-Gated", "exec_C3"):
            self.assertNotIn(token, blob)

    def test_assert_clean_rejects_dirty_match(self):
        dirty = {
            "match_id": "M01",
            "task_id": "HO01",
            "category": "x",
            "prompt": "y",
            "alpha_text": "a",
            "beta_text": "b",
            "author_notes": "leak",
        }
        with self.assertRaises(AssertionError):
            harness.assert_clean([dirty])

    def test_deterministic_for_same_seed(self):
        first = self.build(seed=123)
        second = self.build(seed=123)
        self.assertEqual(first["matches"], second["matches"])
        self.assertEqual(first["mapping"], second["mapping"])

    def test_unblinding_roundtrip_matches_source_texts(self):
        package = self.build()
        for match in package["matches"]:
            entry = package["mapping"][match["match_id"]]
            self.assertEqual(
                match["alpha_text"], self.arms[entry["alpha_arm"]]["texts"][match["task_id"]]
            )
            self.assertEqual(
                match["beta_text"], self.arms[entry["beta_arm"]]["texts"][match["task_id"]]
            )
            self.assertNotEqual(entry["alpha_arm"], entry["beta_arm"])

    def test_write_packages_creates_isolated_key(self):
        package = self.build()
        out = self.tmpdir / "out"
        summary = harness.write_packages(package, out)
        self.assertEqual(summary["match_count"], 24)
        blind = json.loads((out / "blind_all_24.json").read_text(encoding="utf-8"))
        key = json.loads((out / "key_all_24.json").read_text(encoding="utf-8"))
        self.assertEqual(len(blind["matches"]), 24)
        self.assertEqual(len(key["mapping"]), 24)
        for code in ("AB", "AC", "BC"):
            pair_blind = json.loads((out / f"blind_{code}.json").read_text(encoding="utf-8"))
            self.assertEqual(pair_blind["match_count"], 8)
        self.assertNotIn("mapping", blind)


class AggregateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = vh.load_benchmark()
        arms = {}
        for arm in ("A", "B-Gated", "C3"):
            suffix = {"A": "", "B-Gated": "春", "C3": "秋"}[arm]
            arms[arm] = {
                "label": f"cond_{arm}",
                "executor": f"exec_{arm}",
                "texts": {tid: FIXTURES[tid] + suffix for tid in ORDER},
            }
        cls.package = harness.build_packages(cls.bench, arms, seed=7)
        cls.key_data = {
            "benchmark_id": cls.bench["benchmark_id"],
            "seed": 7,
            "arm_labels": {arm: arms[arm]["label"] for arm in arms},
            "mapping": cls.package["mapping"],
        }
        cls.blind_data = {"matches": cls.package["matches"]}

    def make_review(self, name, choose_arm, overrides=None):
        overrides = overrides or {}
        judgements = []
        for match in self.package["matches"]:
            match_id = match["match_id"]
            entry = self.package["mapping"][match_id]
            target = overrides.get(match_id) or choose_arm(entry)
            if target == "Tie":
                winner = "Tie"
            else:
                winner = "Alpha" if entry["alpha_arm"] == target else "Beta"
            judgements.append(
                {
                    "match_id": match_id,
                    "winner": winner,
                    "reason": "synthetic",
                    "dimensions": {"imagery": 1},
                }
            )
        return {"reviewer": name, "judgements": judgements}

    def scenario_reviews(self):
        # Reviewer 1: B sweeps AB, C3 sweeps AC, B-Gated sweeps BC.
        def r1(entry):
            return {"AB": "B-Gated", "AC": "C3", "BC": "B-Gated"}[entry["pair"]]

        # Reviewer 2: same except one AB, one AC and all BC flipped.
        def r2(entry):
            return {"AB": "B-Gated", "AC": "C3", "BC": "C3"}[entry["pair"]]

        overrides = {}
        ab_ids = [mid for mid, e in self.package["mapping"].items() if e["pair"] == "AB"]
        ac_ids = [mid for mid, e in self.package["mapping"].items() if e["pair"] == "AC"]
        overrides[ab_ids[0]] = "A"
        overrides[ac_ids[0]] = "A"
        return [self.make_review("DeepSeek/Sol", r1), self.make_review("Antigravity/Gemini", r2, overrides)]

    def test_kappa_perfect_and_chance(self):
        perfect = agg.cohens_kappa(["Alpha"] * 5 + ["Beta"] * 5, ["Alpha"] * 5 + ["Beta"] * 5)
        self.assertAlmostEqual(perfect["kappa"], 1.0)
        chance = agg.cohens_kappa(
            ["Alpha", "Alpha", "Alpha", "Alpha", "Beta", "Beta", "Beta", "Beta"],
            ["Alpha", "Alpha", "Beta", "Beta", "Alpha", "Alpha", "Beta", "Beta"],
        )
        self.assertAlmostEqual(chance["raw_agreement"], 0.5)
        self.assertAlmostEqual(chance["kappa"], 0.0)

    def test_pooled_statistics_and_promotion(self):
        summary = agg.compute_summary(self.key_data, self.scenario_reviews())
        # B: AB 8+7=15, BC 8+0=8 -> 23/32; C3: AC 8+7=15, BC 0+8=8 -> 23/32.
        self.assertEqual(summary["pooled"]["arms"]["B-Gated"]["wins"], 23)
        self.assertEqual(summary["pooled"]["arms"]["C3"]["wins"], 23)
        self.assertEqual(summary["pooled"]["arms"]["A"]["wins"], 2)
        self.assertAlmostEqual(summary["pooled"]["vs_a"]["B-Gated"]["rate"], 15 / 16)
        self.assertAlmostEqual(summary["pooled"]["vs_a"]["C3"]["rate"], 15 / 16)
        self.assertTrue(summary["promotion"]["b_pass"])
        self.assertTrue(summary["promotion"]["c_pass"])
        self.assertTrue(summary["promotion"]["gate_reached"])

    def test_reviewer_agreement_is_computed(self):
        summary = agg.compute_summary(self.key_data, self.scenario_reviews())
        self.assertEqual(len(summary["agreement"]), 1)
        item = summary["agreement"][0]
        self.assertEqual(item["common"], 24)
        # 7/8 + 7/8 + 0/8 agree = 14/24.
        self.assertAlmostEqual(item["raw_agreement"], round(14 / 24, 4))
        self.assertLessEqual(item["kappa"], 1.0)

    def test_report_renders_required_sections(self):
        summary = agg.compute_summary(self.key_data, self.scenario_reviews())
        md = agg.render_report(summary)
        for heading in ("硬约束校验概览", "各臂胜率", "两两交手战绩", "跨模型评委一致率", "逐题明细", "Wave 4 晋升门槛"):
            self.assertIn(heading, md)
        self.assertIn("Cohen's Kappa", md)

    def test_human_pack_is_anonymous_and_four_items(self):
        summary = agg.compute_summary(self.key_data, self.scenario_reviews())
        items = agg.select_human_items(summary, self.key_data, self.blind_data, count=4, seed=11)
        self.assertEqual(len(items), 4)
        self.assertEqual(len({item["task_id"] for item in items}), 4)
        md = agg.render_human_pack(items)
        self.assertEqual(md.count("### 甲稿"), 4)
        self.assertEqual(md.count("### 乙稿"), 4)
        for leaked in ("B-Gated", "C3", "DeepSeek", "Antigravity", "cond_"):
            self.assertNotIn(leaked, md)
        key = agg.human_key(items, 11)
        self.assertEqual(len(key["items"]), 4)
        for item, key_item in zip(items, key["items"]):
            self.assertEqual(key_item["match_id"], item["match_id"])
            self.assertIn(key_item["甲"], {"A", "B-Gated", "C3"})
            self.assertIn(key_item["乙"], {"A", "B-Gated", "C3"})
            self.assertNotEqual(key_item["甲"], key_item["乙"])

    def test_human_pack_prefers_disagreement(self):
        reviews = self.scenario_reviews()
        summary = agg.compute_summary(self.key_data, reviews)
        items = agg.select_human_items(summary, self.key_data, self.blind_data, count=4, seed=11)
        # BC matches are all disputed in this scenario, so at least one must surface.
        self.assertTrue(any(item["disagree"] for item in items))

    def test_load_review_strips_code_fence(self):
        review = {
            "reviewer": "Fenced",
            "judgements": [{"match_id": "M01", "winner": "Alpha", "reason": "x"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.json"
            path.write_text("```json\n" + json.dumps(review, ensure_ascii=False) + "\n```", encoding="utf-8")
            loaded = agg.load_review(path)
        self.assertEqual(loaded["reviewer"], "Fenced")
        self.assertIn("M01", loaded["judgements"])

    def test_normalize_winner_variants(self):
        self.assertEqual(agg.normalize_winner("alpha"), "Alpha")
        self.assertEqual(agg.normalize_winner("乙"), "Beta")
        self.assertEqual(agg.normalize_winner("平局"), "Tie")


if __name__ == "__main__":
    unittest.main(verbosity=2)
