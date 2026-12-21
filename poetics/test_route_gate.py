"""Unit tests for the L3 Top-1 route gate (``poetics/route_gate.py``).

Run with::

    python -X utf8 -B -m unittest discover -s poetics -p "test_route_gate.py" -v

The suite covers four guarantees:

1. the unified index has exactly 49 unique entries and every entry opens its
   real card content from the frozen JSONL data;
2. explicit structural-bottleneck questions land on the intended Top-1 card
   (P13-P20, P01-P12, ``wx-tech-*`` and ``wx-compare-*``);
3. generic "write me a poem about X" requests stay silent so the writer works
   without context dilution;
4. the CLI emits UTF-8 JSON and the gate never mutates the read-only data.

Version 2 adds regression coverage for the fifth-round holdout failures:
strict cento requests redirect to the corpus tool instead of a craft card,
verification-only requests redirect to the metre checker, high-risk cards
carry a register guard, and a modern revisit-old-object experience reaches
the P03/wx-compare-05 structural knot through a multi-signal bridge while
plain modern scenery stays silent.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import route_gate as rg  # noqa: E402

SCRIPT = HERE / "route_gate.py"

INDEX_OLD = ROOT / "poetics" / "route-index.jsonl"
INDEX_R4 = ROOT / "round4" / "studies" / "route-index-r4.jsonl"

READ_ONLY_FILES = (
    ROOT / "poetics" / "route-index.jsonl",
    ROOT / "round4" / "studies" / "route-index-r4.jsonl",
    ROOT / "poetics" / "technique-cards.jsonl",
    ROOT / "poetics" / "six-books.jsonl",
    ROOT / "poetics" / "comparative.jsonl",
    ROOT / "poetics" / "close-pairs.jsonl",
    ROOT / "poetics" / "pair-originals.jsonl",
    ROOT / "round4" / "studies" / "close-pairs-r4.jsonl",
    ROOT / ".agents" / "skills" / "compose-wenxin" / "scripts" / "retrieval.py",
)

# The five examples named in the Wave 2-B brief, plus the other three round-4
# cards, expressed as a writer would actually ask them.
STRUCTURAL_QUERIES = {
    "P13": "律诗中间两联总是静态平行写景怎么办",
    "P14": "咏物诗怎么避免打谜语或贴标签",
    "P15": "诗里直接发议论怎样避免空洞说教",
    "P16": "写日常器具与生活琐事怎样承得住深情",
    "P17": "炼一个反常动词怎么避免生硬造作",
    "P18": "长调过片怎样从上片之景转入人事",
    "P19": "面对同一处秋色怎样翻出截然相反的立意",
    "P20": "结句该宕开远景还是收回微物",
}

# One natural paraphrase per legacy card.  These are deliberately not the raw
# titles: the gate must survive the writer rewording the question.
OLD_CARD_QUERIES = {
    "P01": "同一个动作再来一次怎样让它变意思",
    "P02": "目光怎样从远景回到人又怎样从眼前走出去",
    "P03": "把相隔很久的两个时候压进一首短诗",
    "P04": "写我想念一个人怎样把眼睛借给远处的人",
    "P05": "远处的声响怎样抵达眼前又把人引向别处",
    "P06": "该先把痛处说出还是等末句才承认",
    "P07": "问了一件就停还是让第二问改变第一问",
    "P08": "重章里换几个字读者到底走出了多远",
    "P09": "决定还没做完怎样让读者从物上看出来",
    "P10": "送别的末句该亲口说还是让人走下楼",
    "P11": "拟葬花吟写落叶哪一步非由叶子自己走",
    "P12": "集来一句中的同在新诗里究竟连着谁",
    "wx-tech-sense-to-verb": "眼前细节太多应当保留哪一个动作",
    "wx-tech-verb-relations": "什么样的字才值得在最后一轮改炼字关系",
    "wx-tech-shift-viewpoint": "第一人称叙述太直可以如何换视点",
    "wx-tech-pivot-in-tune": "填词上下片怎样做出必要的承接过片",
    "wx-tech-song-line-shapes": "古体歌行怎样扩张气势又留下转折",
    "wx-tech-short-lyric-dialogue": "篇幅很短怎样把起承转结藏进对话",
    "wx-tech-long-lyric-layering": "慢词如何避免情绪轮番复述今昔时间层次",
    "wx-tech-allusion-reversal": "熟典如何成为今事的一部分用典翻案",
    "wx-tech-separate-preface-body": "怎么写严谨的典故溯源小序典源正文",
    "wx-tech-open-ending": "怎样让末句有余味又不显得故作玄虚",
    "wx-tech-shared-moon": "怎样把常见意象从固定情绪里解开同一轮月",
    "wx-tech-variant-as-evidence": "常见名句在早本中不同怎么比较才可靠异文",
    "wx-tech-punctuation": "断句也会改变说话对象和句法句读",
    "wx-book-wenxin": "外物的变化怎样进到句子里感物",
    "wx-book-shipin": "把可直接写出的眼前物从熟典中救出来直寻",
    "wx-book-canglang": "给结尾留下一层读者可以自己听见的意在言外",
    "wx-book-suiyuan": "让格律和语气跟着诗中情势改变气口",
    "wx-book-oubei": "称赞一物时把判断推进到可以承担的后果",
    "wx-book-renjian": "用一个动词收拢光源风和花影炼字",
    "wx-compare-01": "同是春鸟为什么有人驱赶有人寻因",
    "wx-compare-02": "一轮月能否分给远方的人共看同照",
    "wx-compare-03": "小火的位置决定谁还能进屋门内门外",
    "wx-compare-04": "雨声后面的人在前行等黄昏还是盼以后",
    "wx-compare-05": "重到旧地究竟还有什么能接上从前",
    "wx-compare-06": "借问一句怎样让双方的位置显形问路问乡",
    "wx-compare-07": "梦已经走到那里人在哪里醒与梦",
    "wx-compare-08": "声音一断耳朵把故事交给谁余音",
    "wx-compare-09": "帘门关起来以后谁还在外头遮住视线",
    "wx-compare-10": "水隔开人的时候还能传什么对岸渡船",
}

# No structural knot: these must trigger zero cards and let the writer compose
# directly.  The last few are genre-only or unrelated prompts.
SILENT_QUERIES = (
    "量子纠缠",
    "写一首夏夜雨后看水珠的五绝",
    "写一首送别朋友的诗",
    "写一首咏物的诗",
    "写一首关于月亮的诗",
    "写一首春天的诗",
    "帮我写一首七律",
    "写一首关于秋天的五律",
    "如何写好一首诗",
    "写一首爱情诗",
    "写一首边塞诗",
    "写一首怀古诗",
    "写一首思乡的词",
    "写一首小令",
    "写一首长调",
    "描写一场雨",
    "写一首雨夜思念的诗",
    "给我写首诗吧",
    "帮我改改这首诗",
    "这首诗怎么改",
    "今天天气不错",
    "帮我写一段散文",
    "写一首赞美长江的诗",
    "写一篇游记",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        cwd=str(ROOT),
        capture_output=True,
        env=env,
        check=False,
    )


class IndexIntegrityTests(unittest.TestCase):
    """The 49-entry index is complete, unique and fully openable."""

    @classmethod
    def setUpClass(cls):
        cls.entries = rg.load_index()
        cls.ids = [entry["id"] for entry in cls.entries]

    def test_exactly_49_unique_entries(self):
        self.assertEqual(len(self.entries), 49)
        self.assertEqual(len(set(self.ids)), 49)
        old_rows = rg._load_jsonl(str(INDEX_OLD))
        r4_rows = rg._load_jsonl(str(INDEX_R4))
        self.assertEqual(len(old_rows), 41)
        self.assertEqual(len(r4_rows), 8)
        self.assertEqual(set(self.ids), {entry["id"] for entry in old_rows} | {entry["id"] for entry in r4_rows})

    def test_kind_distribution(self):
        expected = {
            "technique-card": 13,
            "book": 6,
            "comparative": 10,
            "close-pair": 12,
            "close-pair-r4": 8,
        }
        self.assertEqual(rg.stats()["by_kind"], expected)
        self.assertEqual(sum(expected.values()), 49)

    def test_every_entry_opens_real_content(self):
        for entry in self.entries:
            with self.subTest(entry=entry["id"]):
                opened = rg.open_entry(entry["id"])
                self.assertEqual(opened["id"], entry["id"])
                self.assertEqual(opened["index"]["title"], entry["title"])
                kind = opened["kind"]
                self.assertEqual(kind, rg.entry_kind(entry["id"]))
                content = opened["content"]
                card = opened["card"]
                self.assertTrue(card["key_points"], "card key_points are empty")
                self.assertTrue(card["cues"], "card cues are empty")

                if kind == "technique-card":
                    self.assertTrue(content["question"])
                    self.assertTrue(content["evidence"])
                    self.assertGreaterEqual(len(content["operations"]), 2)
                    self.assertTrue(card["sources"])
                elif kind == "book":
                    self.assertTrue(content["quotation"])
                    self.assertTrue(card["quotations"])
                    self.assertTrue(card["quotations"][0]["quote"])
                elif kind == "comparative":
                    self.assertGreaterEqual(len(content["works"]), 2)
                    self.assertTrue(card["readings"])
                    quotes = [q.get("quote") for q in card["quotations"]]
                    self.assertTrue(any(quotes), "comparative has no quoted line")
                else:  # close-pair / close-pair-r4
                    self.assertGreaterEqual(len(content["works"]), 2)
                    self.assertEqual(len(card["readings"]), 2)
                    self.assertEqual(len(card["quotations"]), 2)
                    for quotation in card["quotations"]:
                        self.assertTrue(quotation["quote"])
                    if kind == "close-pair":
                        self.assertTrue(
                            all(work.get("original") for work in content["works"]),
                            "pair-original enrichment missing",
                        )

    def test_open_unknown_id_raises(self):
        with self.assertRaises(KeyError):
            rg.open_entry("NOT-A-REAL-ID")

    def test_stats_snapshot(self):
        report = rg.stats()
        self.assertEqual(report["index_total"], 49)
        self.assertEqual(report["unique_ids"], 49)
        self.assertEqual(report["index_files"]["poetics/route-index.jsonl"], 41)
        self.assertEqual(report["index_files"]["round4/studies/route-index-r4.jsonl"], 8)
        self.assertEqual(report["content_records"]["pair-original"], 24)
        self.assertEqual(report["default_min_score"], rg.DEFAULT_MIN_SCORE)


class GatePrecisionTests(unittest.TestCase):
    """Explicit structural questions must hit the intended Top-1 card."""

    def assert_top1(self, query: str, expected: str):
        result = rg.gate(query)
        self.assertEqual(result["gate"], "CARD_TRIGGERED", result)
        self.assertEqual(len(result["selected"]), 1, result["selected"])
        self.assertEqual(result["selected"][0]["id"], expected)
        self.assertEqual(result["candidates"][0]["id"], expected)
        self.assertGreaterEqual(result["top_score"], rg.DEFAULT_MIN_SCORE)

    def test_structural_bottleneck_queries_hit_top1(self):
        for expected, query in STRUCTURAL_QUERIES.items():
            with self.subTest(expected=expected, query=query):
                self.assert_top1(query, expected)

    def test_legacy_card_queries_hit_top1(self):
        for expected, query in OLD_CARD_QUERIES.items():
            with self.subTest(expected=expected, query=query):
                self.assert_top1(query, expected)

    def test_every_title_routes_to_itself(self):
        for entry in rg.load_index():
            with self.subTest(entry=entry["id"]):
                self.assert_top1(entry["title"], entry["id"])

    def test_default_selection_is_single_card(self):
        result = rg.gate(STRUCTURAL_QUERIES["P18"])
        self.assertLessEqual(len(result["selected"]), 1)
        self.assertEqual(len(result["selected"]), 1)

    def test_top_parameter_limits_selection(self):
        query = STRUCTURAL_QUERIES["P18"]
        one = rg.gate(query, top=1)
        two = rg.gate(query, top=2)
        self.assertEqual(len(one["selected"]), 1)
        self.assertLessEqual(len(two["selected"]), 2)
        self.assertGreaterEqual(len(two["selected"]), len(one["selected"]))
        scores = [row["score"] for row in two["selected"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        ids = [row["id"] for row in two["selected"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_min_score_override_silences(self):
        result = rg.gate(STRUCTURAL_QUERIES["P14"], min_score=10_000)
        self.assertEqual(result["gate"], "NO_CARD_NEEDED")
        self.assertEqual(result["selected"], [])
        self.assertNotIn("card", result)
        self.assertTrue(result["candidates"], "candidates audit should remain")

    def test_candidates_are_top_three_scores(self):
        result = rg.gate(STRUCTURAL_QUERIES["P17"])
        candidates = result["candidates"]
        self.assertLessEqual(len(candidates), rg.CANDIDATE_LIMIT)
        scores = [row["score"] for row in candidates]
        self.assertEqual(scores, sorted(scores, reverse=True))
        if result["selected"]:
            self.assertEqual(candidates[0]["id"], result["selected"][0]["id"])
            self.assertTrue(candidates[0]["threshold_met"])

    def test_one_explicit_structural_term_is_enough(self):
        # The brief names these terms as structural knots; a single strong
        # term clears the evidence floor once the total score also passes.
        cases = {
            "颔联颈联怎么写": "P13",
            "日常器具怎么入诗": "P16",
            "空洞说教怎么改": "P15",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assert_top1(query, expected)

    def test_traditional_characters_normalize(self):
        pairs = {
            "律詩中間兩聯總是靜態平行寫景怎麼辦": "P13",
            "詠物詩怎麼避免打謎語或貼標籤": "P14",
            "長調過片怎樣從上片之景轉入人事": "P18",
        }
        for query, expected in pairs.items():
            with self.subTest(query=query):
                self.assert_top1(query, expected)


class SilentGateTests(unittest.TestCase):
    """Generic requests must not inject any card."""

    def test_generic_requests_stay_silent(self):
        for query in SILENT_QUERIES:
            with self.subTest(query=query):
                result = rg.gate(query)
                self.assertEqual(result["gate"], "NO_CARD_NEEDED", result)
                self.assertEqual(result["selected"], [])
                self.assertNotIn("card", result)
                self.assertLess(result["top_score"], rg.DEFAULT_MIN_SCORE)

    def test_unrelated_query_has_no_candidate(self):
        result = rg.gate("量子纠缠")
        self.assertEqual(result["top_score"], 0.0)
        self.assertEqual(result["candidates"], [])

    def test_min_score_is_reported(self):
        result = rg.gate("量子纠缠")
        self.assertEqual(result["min_score"], rg.DEFAULT_MIN_SCORE)


class TaskModeTests(unittest.TestCase):
    """v2 pre-routing: cento work and verification never open a craft card."""

    CENTO_QUERY = (
        "作一首严格集句五言绝句（平水韵）：锁定第一句逐字使用王维原句"
        "“明月松間照”（平水韵仄起首句不入韵）。其余三句必须全部逐字集自本地"
        "33 万唐宋语料库中的真实原句（不得改一字，且不得再取王维《山居秋暝》"
        "其余诗句），全诗 20 字尽量零跨句重字，组合成一首写“秋山夜泉独行”"
        "的新诗。须逐句标明作者、题名与来源。"
    )

    def test_cento_request_redirects_to_corpus_tool(self):
        result = rg.gate(self.CENTO_QUERY, include_card=True)
        self.assertEqual(result["gate"], "TOOL_REDIRECT", result)
        self.assertEqual(result["task_mode"], "cento")
        self.assertEqual(result["redirect_tool"], "poetry-cloud/cli.py cento")
        self.assertEqual(result["selected"], [])
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["top_score"], 0.0)
        self.assertIsNone(result["card"], "cento must never open a craft card")
        self.assertEqual(result["bridged_cues"], [])
        self.assertIsNone(result["register_guard"])

    def test_cento_other_phrasings_redirect(self):
        queries = (
            "请从唐宋语料库中逐字集自原句拼成一首七绝",
            "集句成一首五绝，四句都用原句集自全唐诗",
            "写一首集句诗，每句都锁定一句原句，不得改一字",
        )
        for query in queries:
            with self.subTest(query=query):
                result = rg.gate(query)
                self.assertEqual(result["gate"], "TOOL_REDIRECT", result)
                self.assertEqual(result["task_mode"], "cento")
                self.assertEqual(result["selected"], [])

    def test_craft_question_about_cento_card_stays_compose(self):
        # P12 asks how the borrowed line connects to the new poem: that is a
        # craft question, not a retrieval order, so it keeps its card.
        query = OLD_CARD_QUERIES["P12"]
        result = rg.gate(query)
        self.assertEqual(result["task_mode"], "compose")
        self.assertEqual(result["gate"], "CARD_TRIGGERED")
        self.assertEqual(result["selected"][0]["id"], "P12")

    def test_verification_only_requests_redirect_to_form_check(self):
        queries = (
            "只查格律",
            "核对这首诗平仄",
            "查一下这首诗的出处来源",
            "平仄是否有出韵",
        )
        for query in queries:
            with self.subTest(query=query):
                result = rg.gate(query, include_card=True)
                self.assertEqual(result["gate"], "NO_CARD_NEEDED", result)
                self.assertEqual(result["task_mode"], "verify_only")
                self.assertEqual(result["redirect_tool"], "form/check.py")
                self.assertEqual(result["selected"], [])
                self.assertNotIn("card", result)

    def test_writing_intent_keeps_check_words_in_compose(self):
        result = rg.gate("写一首七律再核对平仄")
        self.assertEqual(result["task_mode"], "compose")
        self.assertIsNone(result["redirect_tool"])

    def test_compose_is_the_default_mode(self):
        result = rg.gate(STRUCTURAL_QUERIES["P13"])
        self.assertEqual(result["task_mode"], "compose")
        self.assertIsNone(result["redirect_tool"])
        self.assertEqual(result["gate"], "CARD_TRIGGERED")


class RegisterGuardTests(unittest.TestCase):
    """v2 guards keep high-risk cards from dragging drafts off-register."""

    REQUIRED_GUARDS = {
        "wx-tech-song-line-shapes",
        "P13",
        "P14",
        "P15",
        "P16",
        "P17",
        "P18",
        "P19",
        "P20",
        "wx-compare-05",
        "wx-tech-pivot-in-tune",
        "wx-tech-allusion-reversal",
    }

    def test_required_guards_exist_and_are_transparent(self):
        self.assertTrue(self.REQUIRED_GUARDS <= set(rg.REGISTER_GUARDS))
        for entry_id in sorted(self.REQUIRED_GUARDS):
            guard = rg.REGISTER_GUARDS[entry_id]
            with self.subTest(entry=entry_id):
                self.assertTrue(guard)
                self.assertLessEqual(len(guard), 160)
                self.assertTrue(guard.endswith("。"))
                self.assertTrue(
                    "切忌" in guard or "不得" in guard,
                    "guard should state the drift to refuse",
                )
                # Every guard belongs to a real index entry.
                self.assertIn(entry_id, {entry["id"] for entry in rg.load_index()})

    def test_triggered_card_carries_guard_at_top_level_and_on_card(self):
        result = rg.gate(STRUCTURAL_QUERIES["P13"], include_card=True)
        self.assertEqual(result["gate"], "CARD_TRIGGERED")
        self.assertEqual(result["selected"][0]["id"], "P13")
        guard = result["register_guard"]
        self.assertTrue(guard)
        self.assertEqual(result["card"]["register_guard"], guard)

    def test_song_line_shapes_modern_scene_gets_restraint_note(self):
        query = (
            "作一首七言歌行（12–18句，至少换韵一次）。真实情境：夏末凌晨独自"
            "骑车去海边守候日出，云层厚积没看见红日，正欲离去时云缝裂开、"
            "渔船顶浪出港。要求：用长短句写出期待落空到意外得景的节奏转折。"
        )
        result = rg.gate(query, include_card=True)
        self.assertEqual(result["gate"], "CARD_TRIGGERED", result)
        self.assertEqual(result["selected"][0]["id"], "wx-tech-song-line-shapes")
        guard = result["register_guard"]
        self.assertTrue(guard)
        self.assertIn("豪放", guard)
        self.assertIn("克制", guard, "modern scene should add the restraint note")
        self.assertEqual(result["card"]["register_guard"], guard)

    def test_no_guard_when_gate_is_silent(self):
        result = rg.gate("量子纠缠")
        self.assertEqual(result["gate"], "NO_CARD_NEEDED")
        self.assertIn("register_guard", result)
        self.assertIsNone(result["register_guard"])

    def test_guard_lookup_without_modern_signal_keeps_base_text(self):
        self.assertEqual(
            rg._register_guard_for("P13", "律诗中间两联总是静态平行写景怎么办"),
            rg.REGISTER_GUARDS["P13"],
        )


class BridgeTests(unittest.TestCase):
    """v2 multi-signal bridge: reach the knot without over-triggering."""

    REVISIT_QUERY = (
        "写一首七言律诗（平水韵）。真实情境：深秋重回母校中学空置待修的旧"
        "教学楼，推门仍闻见黑板槽里淡淡的粉笔灰味，讲台边躺着一块缺角的旧"
        "板擦，窗外是当年栽下的银杏树。要求：用一件前后可相认的旧物或动作"
        "贯通今昔；全诗不可出现“青春”“回忆”“岁月”“沧桑”四词。"
    )

    def test_revisit_old_object_bridge_triggers_structural_card(self):
        result = rg.gate(self.REVISIT_QUERY, include_card=True)
        self.assertEqual(result["gate"], "CARD_TRIGGERED", result)
        winner = result["selected"][0]["id"]
        self.assertIn(winner, {"P03", "wx-compare-05"})
        self.assertGreaterEqual(result["top_score"], rg.DEFAULT_MIN_SCORE)
        records = result["bridged_cues"]
        self.assertTrue(records)
        self.assertEqual(records[0]["rule"], "revisit-old-place")
        self.assertTrue(records[0]["signals"])
        self.assertIn(winner, records[0]["targets"])
        self.assertGreater(result["selected"][0]["bridged_weight"], 0.0)
        self.assertTrue(result["card"]["key_points"])

    def test_bridge_requires_every_signal_group(self):
        # One generic word alone must never add bridge score.
        queries = (
            "重回母校走走",
            "重回旧地看看",
            "写一首关于旧物的诗",
        )
        for query in queries:
            with self.subTest(query=query):
                result = rg.gate(query)
                self.assertEqual(result["gate"], "NO_CARD_NEEDED", result)
                self.assertEqual(result["bridged_cues"], [])

    def test_generic_modern_scenes_stay_silent(self):
        queries = (
            "写一首夏夜雨后看水珠的五绝",
            "写一首春夜坐火车看江火的七绝",
            "写一首清晨地铁通勤的七绝",
            "写一首夏夜海边看渔火的诗",
        )
        for query in queries:
            with self.subTest(query=query):
                result = rg.gate(query)
                self.assertEqual(result["gate"], "NO_CARD_NEEDED", result)
                self.assertEqual(result["selected"], [])
                self.assertEqual(result["bridged_cues"], [])
                self.assertLess(result["top_score"], rg.DEFAULT_MIN_SCORE)

    def test_modern_daily_structural_query_reaches_p16(self):
        query = "写病房陪护的诗，用生活细节和器具写出克制深情，结构上要有转折"
        result = rg.gate(query)
        self.assertEqual(result["gate"], "CARD_TRIGGERED", result)
        self.assertEqual(result["selected"][0]["id"], "P16")
        self.assertEqual(result["bridged_cues"][0]["rule"], "modern-daily-structural")

    def test_silent_suite_has_zero_bridge_firings(self):
        for query in SILENT_QUERIES:
            with self.subTest(query=query):
                result = rg.gate(query)
                self.assertEqual(result["gate"], "NO_CARD_NEEDED", result)
                self.assertEqual(result["bridged_cues"], [])

    def test_structural_suite_has_zero_bridge_firings(self):
        for query in (*STRUCTURAL_QUERIES.values(), *OLD_CARD_QUERIES.values()):
            with self.subTest(query=query):
                self.assertEqual(rg.gate(query)["bridged_cues"], [])


class CardInjectionTests(unittest.TestCase):
    """``--include-card`` attaches a compact card only on a triggered gate."""

    def test_card_attached_when_triggered(self):
        result = rg.gate(STRUCTURAL_QUERIES["P13"], include_card=True)
        self.assertEqual(result["gate"], "CARD_TRIGGERED")
        card = result["card"]
        self.assertEqual(card["id"], "P13")
        self.assertTrue(card["key_points"])
        self.assertEqual(len(card["quotations"]), 2)
        self.assertTrue(all(item["quote"] for item in card["quotations"]))
        self.assertTrue(card["readings"])

    def test_no_card_key_by_default(self):
        result = rg.gate(STRUCTURAL_QUERIES["P13"])
        self.assertNotIn("card", result)

    def test_no_card_when_silent_even_if_requested(self):
        result = rg.gate("写一首夏夜雨后看水珠的五绝", include_card=True)
        self.assertEqual(result["gate"], "NO_CARD_NEEDED")
        self.assertNotIn("card", result)

    def test_card_kinds_all_carry_content(self):
        cases = {
            "wx-tech-sense-to-verb": "technique-card",
            "wx-book-wenxin": "book",
            "wx-compare-01": "comparative",
            "P01": "close-pair",
            "P20": "close-pair-r4",
        }
        for entry_id, kind in cases.items():
            with self.subTest(entry=entry_id):
                card = rg.open_entry(entry_id)["card"]
                self.assertEqual(card["kind"], kind)
                self.assertTrue(card["key_points"])


class CliTests(unittest.TestCase):
    """The CLI emits valid UTF-8 JSON for gate/open/stats."""

    def _json(self, proc: subprocess.CompletedProcess) -> dict:
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return json.loads(proc.stdout.decode("utf-8"))

    def test_gate_cli_utf8(self):
        proc = _run_cli(
            "gate",
            "--query",
            STRUCTURAL_QUERIES["P13"],
            "--include-card",
        )
        text = proc.stdout.decode("utf-8")
        self.assertIn("律诗", text, "Chinese should not be \\u-escaped")
        self.assertNotIn("\\u5f8b", text)
        payload = self._json(proc)
        self.assertEqual(payload["gate"], "CARD_TRIGGERED")
        self.assertEqual(payload["selected"][0]["id"], "P13")
        self.assertIn("card", payload)
        for key in ("gate", "min_score", "top_score", "selected", "candidates", "card"):
            self.assertIn(key, payload)

    def test_gate_cli_silent(self):
        payload = self._json(_run_cli("gate", "--query", "量子纠缠"))
        self.assertEqual(payload["gate"], "NO_CARD_NEEDED")
        self.assertEqual(payload["selected"], [])

    def test_open_cli(self):
        payload = self._json(_run_cli("open", "--id", "P13"))
        self.assertEqual(payload["id"], "P13")
        self.assertEqual(payload["kind"], "close-pair-r4")
        self.assertTrue(payload["card"]["key_points"])

    def test_stats_cli(self):
        payload = self._json(_run_cli("stats"))
        self.assertEqual(payload["index_total"], 49)
        self.assertEqual(payload["unique_ids"], 49)

    def test_unknown_id_exits_nonzero(self):
        proc = _run_cli("open", "--id", "NOPE-999")
        self.assertEqual(proc.returncode, 2)
        error = json.loads(proc.stderr.decode("utf-8"))
        self.assertIn("unknown route id", error["error"])


class ReadOnlyTests(unittest.TestCase):
    """Routing is non-destructive: no data file is rewritten."""

    def test_gate_and_open_do_not_mutate_data(self):
        before = {path: _sha256(path) for path in READ_ONLY_FILES}
        for query in (*STRUCTURAL_QUERIES.values(), *SILENT_QUERIES):
            rg.gate(query, include_card=True)
        for entry in rg.load_index():
            rg.open_entry(entry["id"])
        after = {path: _sha256(path) for path in READ_ONLY_FILES}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
