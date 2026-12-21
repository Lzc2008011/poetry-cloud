import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from check import PATTERNS
from lint import LAYER, lint_text, resolve_form


HERE = Path(__file__).resolve().parent
LINT = HERE / "lint.py"
PYTHON = sys.executable

DENG_GUAN_QUE_LOU = "白日依山尽，黄河入海流。欲穷千里目，更上一层楼。"
SHAN_JU_QIU_MING = (
    "空山新雨后，天气晚来秋。明月松间照，清泉石上流。"
    "竹喧归浣女，莲动下渔舟。随意春芳歇，王孙自可留。"
)
SHENG_SHENG_MAN = (
    "寻寻觅觅，冷冷清清，凄凄惨惨戚戚。乍暖还寒时候，最难将息。"
    "三杯两盏淡酒，怎敌他晚来风急。雁过也，正伤心却是旧时相识。"
    "满地黄花堆积。憔悴损如今有谁忺摘。守著窗儿，独自怎生得黑。"
    "梧桐更兼细雨，到黄昏点点滴滴。这次第，怎一个愁字了得。"
)
RU_MENG_LING = (
    "常记溪亭日暮，沉醉不知归路。兴尽晚回舟，误入藕花深处。"
    "争渡，争渡。惊起一滩鸥鹭。"
)
SEVEN_LAW = (
    "秋阴不散旧庭柯，残星缺处客梦多。"
    "旧院空阶凝夜露，残灯孤影动寒波。"
    "空怜远信随云断，独对秋风奈老何。"
    "缺月疏桐人未寝，天边雁字又蹉跎。"
)
YOU_COUPLET_LAW = (
    "山城鼓角动寒声，野戍风烟接远程。"
    "犹记孤舟辞旧浦，犹闻断雁过空城。"
    "霜侵短发灯前白，月照归心梦里明。"
    "欲问故园消息事，一江春水向东倾。"
)
LIN_JIANG_XIAN = (
    "玉瓶初汲井梧寒，银瓶悬绠空庭。一痕残月悬疏棂。"
    "露珠悬欲滴，点滴到天明。晓起更阑瓶水冷，檐花细滴寒檠。"
    "旧时月色照人醒。瓶花悬半影，愁眠听雨声。"
)
SHUI_DIAO_GE_TOU = (
    "明月几时有，把酒问青天。不知天上宫阙，今夕是何年。"
    "我欲乘风归去，又恐琼楼玉宇，高处不胜寒。起舞弄清影，何似在云天。"
    "转朱阁，低绮户，照无眠。不应有恨，何事长向别时圆。"
    "人有悲欢离合，月有阴晴圆缺，此事古难全。但愿人长久，千里共婵娟。"
)
HE_ZHANG_WU_LU = (
    "江天初过雨，客舍晚生凉。远岫凝残照，遥汀起暮光。"
    "独鸟归何处，孤帆去渺茫。乡心随月度，一笛满秋霜。"
)
GE_XING = (
    "长安月下少年行，走马章台看落英。东风吹尽柳边雪，一曲琵琶酒半醒。"
    "忽见孤鸿过远汀，故人书断十年情。西风又紧吹残角，独对寒灯月满城。"
    "旧梦如烟不可寻，关山何处是归程。秋风起处客心惊，一夜霜华白发生。"
)


def _by_char(result):
    return {entry["char"]: entry for entry in result["content_char_repeats"]}


class LintClassicTests(unittest.TestCase):
    """经典名作不因叠词、必叠句或常见虚字误报。"""

    def test_deng_guan_que_lou_is_clean(self):
        result = lint_text(DENG_GUAN_QUE_LOU, "五绝")
        self.assertEqual(result["layer"], LAYER)
        self.assertTrue(result["advisory_only"])
        self.assertEqual(result["form"], "五绝")
        self.assertEqual(result["form_kind"], "近体诗")
        self.assertEqual(result["book"], "平水韵")
        self.assertEqual(result["lines"],
                         ["白日依山尽", "黄河入海流", "欲穷千里目", "更上一层楼"])
        self.assertEqual(result["total_chars"], 20)
        self.assertEqual(result["unique_chars"], 20)
        self.assertEqual(result["lexical_diversity"], 1.0)
        self.assertEqual(result["content_char_repeats"], [])
        self.assertEqual(result["function_word_repeats"], [])
        self.assertEqual(result["rhyme_repeats"], [])
        self.assertEqual(result["duplications"], [])
        self.assertEqual(result["advisories"], [])
        self.assertFalse(result["couplet_checks"]["applicable"])

    def test_wang_wei_shan_ju_qiu_ming_is_clean(self):
        result = lint_text(SHAN_JU_QIU_MING, "五律")
        self.assertEqual(result["total_chars"], 40)
        self.assertEqual(result["unique_chars"], 40)
        self.assertEqual(result["lexical_diversity"], 1.0)
        self.assertEqual(result["content_char_repeats"], [])
        self.assertEqual(result["function_word_repeats"], [])
        self.assertEqual(result["rhyme_repeats"], [])
        self.assertEqual(result["duplications"], [])
        self.assertEqual(result["advisories"], [])
        self.assertTrue(result["couplet_checks"]["applicable"])
        self.assertEqual([row["name"] for row in result["couplet_checks"]["couplets"]],
                         ["颔联", "颈联"])
        self.assertEqual(result["couplet_checks"]["findings"], [])

    def test_sheng_sheng_man_reduplication_units_are_exempt(self):
        result = lint_text(SHENG_SHENG_MAN, "声声慢/李清照体")
        self.assertEqual(result["total_chars"], 97)
        self.assertFalse(result["short_form"])
        self.assertEqual(result["repeat_threshold"], 3)
        self.assertEqual(result["content_char_repeats"], [])
        self.assertEqual(result["function_word_repeats"], [])
        self.assertEqual(result["rhyme_repeats"], [])
        self.assertEqual(result["exempt_lines"], [])
        self.assertEqual(result["advisories"], [])
        self.assertEqual(len(result["duplications"]), 9)
        self.assertEqual(
            {(row["line"], row["col"], row["text"]) for row in result["duplications"]},
            {
                (1, 1, "寻寻"), (1, 3, "觅觅"), (2, 1, "冷冷"), (2, 3, "清清"),
                (3, 1, "凄凄"), (3, 3, "惨惨"), (3, 5, "戚戚"),
                (15, 4, "点点"), (15, 6, "滴滴"),
            },
        )

    def test_ru_meng_ling_mandatory_repetition_is_exempt(self):
        result = lint_text(RU_MENG_LING, "如梦令/后唐庄宗体")
        self.assertEqual(result["exempt_lines"], [5, 6])
        self.assertEqual(result["content_char_repeats"], [])
        self.assertEqual(result["function_word_repeats"], [])
        self.assertEqual(result["rhyme_repeats"], [])
        self.assertEqual(result["advisories"], [])
        free = lint_text(RU_MENG_LING)
        self.assertIsNone(free["form"])
        self.assertEqual({entry["char"] for entry in free["content_char_repeats"]},
                         {"争", "渡"})
        self.assertTrue(all(entry["count"] == 2
                            for entry in free["content_char_repeats"]))


class LintRound5Tests(unittest.TestCase):
    """第五轮双盲评暴露的真实重字、同联重字、重韵与合掌样例。"""

    def test_seven_law_content_repeats_are_located(self):
        result = lint_text(SEVEN_LAW, "七律")
        self.assertEqual(result["total_chars"], 56)
        repeats = _by_char(result)
        self.assertEqual(set(repeats), {"秋", "旧", "残", "缺", "空"})
        for entry in repeats.values():
            self.assertEqual(entry["count"], 2)
            self.assertEqual(entry["severity"], "high")
            self.assertEqual(entry["layer"], LAYER)
        self.assertEqual(repeats["秋"]["positions"],
                         [{"line": 1, "col": 1}, {"line": 6, "col": 3}])
        cross = [finding for finding in result["couplet_checks"]["findings"]
                 if finding["type"] == "cross_couplet_repeat"]
        self.assertEqual([(finding["char"], finding["lines"]) for finding in cross],
                         [("空", [3, 5])])
        self.assertEqual(len(result["advisories"]), 5)
        self.assertEqual(result["advisories"][0]["text"],
                         "第1/6句实词「秋」重复2次，建议保留一处另换时令或物候字。")
        self.assertEqual({item["char"] for item in result["advisories"]},
                         {"秋", "旧", "残", "缺", "空"})

    def test_same_couplet_function_repeat_is_reported(self):
        result = lint_text(YOU_COUPLET_LAW, "七律")
        same = [finding for finding in result["couplet_checks"]["findings"]
                if finding["type"] == "same_couplet_repeat"]
        self.assertEqual(len(same), 1)
        entry = same[0]
        self.assertEqual(entry["char"], "犹")
        self.assertEqual(entry["lines"], [3, 4])
        self.assertEqual(entry["kind"], "function_word")
        self.assertEqual(entry["positions"],
                         [{"line": 3, "col": 1}, {"line": 4, "col": 1}])
        self.assertTrue(entry["advisory"])
        self.assertEqual(entry["layer"], LAYER)
        self.assertTrue(any("同联重字「犹」" in item["text"]
                            for item in result["advisories"]))

    def test_lin_jiang_xian_long_form_threshold(self):
        result = lint_text(LIN_JIANG_XIAN, "临江仙/贺铸体")
        self.assertEqual(result["total_chars"], 60)
        self.assertEqual(result["line_count"], 10)
        self.assertFalse(result["short_form"])
        self.assertEqual(result["repeat_threshold"], 3)
        repeats = _by_char(result)
        self.assertEqual(set(repeats), {"瓶", "悬", "滴"})
        self.assertEqual(repeats["瓶"]["count"], 4)
        self.assertEqual(repeats["瓶"]["severity"], "high")
        self.assertEqual(repeats["悬"]["count"], 4)
        self.assertEqual(repeats["滴"]["count"], 3)
        self.assertEqual(repeats["滴"]["severity"], "medium")
        self.assertEqual(len(result["advisories"]), 3)
        self.assertNotIn("月", repeats)
        self.assertNotIn("寒", repeats)

    def test_shui_diao_ge_tou_rhyme_repeat(self):
        result = lint_text(SHUI_DIAO_GE_TOU, "水调歌头/苏轼体")
        self.assertEqual(len(result["lines"]), 19)
        self.assertEqual(len(result["rhyme_repeats"]), 1)
        entry = result["rhyme_repeats"][0]
        self.assertEqual(entry["char"], "天")
        self.assertEqual(entry["variants"], ["天"])
        self.assertEqual(entry["lines"], [2, 9])
        self.assertEqual(entry["positions"],
                         [{"line": 2, "col": 5}, {"line": 9, "col": 5}])
        self.assertEqual(entry["rhyme_group"], "第1组韵")
        self.assertEqual(entry["layer"], LAYER)
        self.assertEqual(_by_char(result)["天"]["count"], 3)
        self.assertEqual(_by_char(result)["天"]["severity"], "medium")
        self.assertTrue(any("重韵" in item["text"]
                            for item in result["advisories"]))

    def test_possible_he_zhang_pairs(self):
        result = lint_text(HE_ZHANG_WU_LU, "五律")
        self.assertEqual(result["content_char_repeats"], [])
        findings = result["couplet_checks"]["findings"]
        self.assertEqual([finding["type"] for finding in findings],
                         ["possible_he_zhang", "possible_he_zhang"])
        self.assertEqual([finding["chars"] for finding in findings],
                         [["远", "遥"], ["独", "孤"]])
        self.assertEqual([finding["column"] for finding in findings], [1, 1])
        self.assertEqual([finding["couplet"] for finding in findings],
                         ["颔联", "颈联"])
        for finding in findings:
            self.assertTrue(finding["advisory"])
            self.assertEqual(finding["layer"], LAYER)
        self.assertIn("颔联第1字「远/遥」近义对举，疑合掌，建议一侧改具体物象。",
                      [item["text"] for item in result["advisories"]])

    def test_gexing_long_form_threshold(self):
        result = lint_text(GE_XING, "歌行")
        self.assertEqual(result["form_kind"], "古风歌行")
        self.assertIsNone(result["book"])
        self.assertFalse(result["short_form"])
        self.assertEqual(result["repeat_threshold"], 3)
        repeats = _by_char(result)
        self.assertEqual(set(repeats), {"风"})
        self.assertEqual(repeats["风"]["count"], 3)
        self.assertEqual(repeats["风"]["severity"], "medium")
        self.assertNotIn("月", repeats)
        self.assertNotIn("年", repeats)
        free = lint_text(GE_XING)
        self.assertFalse(free["short_form"])
        self.assertEqual({entry["char"] for entry in free["content_char_repeats"]},
                         {"风"})

    def test_regulated_rhyme_repeat(self):
        body = "白日依山尽，黄河入海流。欲穷千里目，更上一层流。"
        result = lint_text(body, "五绝")
        self.assertEqual([(entry["char"], entry["lines"])
                          for entry in result["rhyme_repeats"]],
                         [("流", [2, 4])])
        self.assertEqual(result["rhyme_repeats"][0]["positions"],
                         [{"line": 2, "col": 5}, {"line": 4, "col": 5}])
        self.assertTrue(any("重韵" in item["text"]
                            for item in result["advisories"]))

    def test_traditional_and_simplified_rhyme_are_one(self):
        body = "白日依山尽，黄河入海来。欲穷千里目，更上一层來。"
        result = lint_text(body, "五绝")
        self.assertEqual(len(result["rhyme_repeats"]), 1)
        entry = result["rhyme_repeats"][0]
        self.assertEqual(entry["char"], "来")
        self.assertEqual(entry["variants"], ["來", "来"])
        self.assertEqual(entry["lines"], [2, 4])


class LintInterfaceTests(unittest.TestCase):
    """CLI、UTF-8 JSON、只读与确定性。"""

    def test_cli_text_json_is_utf8(self):
        proc = subprocess.run(
            [PYTHON, "-X", "utf8", "-B", str(LINT),
             "--form", "五绝", "--text", DENG_GUAN_QUE_LOU],
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0,
                         proc.stderr.decode("utf-8", "replace"))
        self.assertIn("白日依山尽".encode("utf-8"), proc.stdout)
        payload = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(payload["layer"], LAYER)
        self.assertEqual(payload["form"], "五绝")
        self.assertEqual(payload["lines"],
                         ["白日依山尽", "黄河入海流", "欲穷千里目", "更上一层楼"])
        self.assertEqual(payload["content_char_repeats"], [])

    def test_cli_file_and_stdin_leave_source_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "poem.txt"
            path.write_bytes(SEVEN_LAW.encode("utf-8"))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            proc = subprocess.run(
                [PYTHON, "-X", "utf8", "-B", str(LINT),
                 "--form", "七律", "--file", str(path)],
                capture_output=True,
            )
            self.assertEqual(proc.returncode, 0,
                             proc.stderr.decode("utf-8", "replace"))
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
            from_file = json.loads(proc.stdout.decode("utf-8"))
            self.assertEqual(len(from_file["content_char_repeats"]), 5)
            proc = subprocess.run(
                [PYTHON, "-X", "utf8", "-B", str(LINT), "--form", "七律"],
                input=SEVEN_LAW.encode("utf-8"),
                capture_output=True,
            )
            self.assertEqual(proc.returncode, 0,
                             proc.stderr.decode("utf-8", "replace"))
            from_stdin = json.loads(proc.stdout.decode("utf-8"))
            self.assertEqual(from_stdin["content_char_repeats"],
                             from_file["content_char_repeats"])
            self.assertEqual(from_stdin["advisories"], from_file["advisories"])

    def test_module_is_deterministic_and_read_only(self):
        snapshot = json.dumps(PATTERNS, ensure_ascii=False, sort_keys=True)
        first = lint_text(SEVEN_LAW, "七律")
        second = lint_text(SEVEN_LAW, "七律")
        self.assertEqual(first, second)
        self.assertEqual(json.dumps(PATTERNS, ensure_ascii=False, sort_keys=True),
                         snapshot)
        self.assertEqual(
            "".join(first["lines"]),
            "".join(char for char in SEVEN_LAW
                    if char not in "，。！？；、,.!?;"),
        )

    def test_form_aliases_and_input_errors(self):
        self.assertEqual(resolve_form("临江仙"), "临江仙/贺铸体")
        self.assertEqual(resolve_form("水调歌头"), "水调歌头/苏轼体")
        self.assertIsNone(resolve_form(None))
        self.assertIsNone(resolve_form("   "))
        with self.assertRaises(ValueError):
            resolve_form("如梦令")
        with self.assertRaises(ValueError):
            resolve_form("不存在的体式")
        with self.assertRaises(ValueError):
            lint_text("白日依山尽", "不存在的体式")
        with self.assertRaises(ValueError):
            lint_text("秋123", "五绝")
        with self.assertRaises(ValueError):
            lint_text("   ", "五绝")
        proc = subprocess.run(
            [PYTHON, "-X", "utf8", "-B", str(LINT),
             "--form", "不存在的体式", "--text", "白日依山尽"],
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 3)


if __name__ == "__main__":
    unittest.main()
