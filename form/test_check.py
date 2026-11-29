import unittest

from check import BOOKS, Reading, check, layouts, shortlist


class FormTests(unittest.TestCase):
    def test_entering_tone_and_missing_upstream_group(self):
        self.assertEqual(BOOKS["平水韵"]["一"], {Reading("入声", "四质")})
        self.assertIn(Reading("上声", "三讲"), BOOKS["平水韵"]["港"])
        self.assertIn(Reading("入声", "第十七部"), BOOKS["词林正韵"]["日"])

    def test_regulated_poetry(self):
        body = "白日依山尽，黄河入海流。欲穷千里目，更上一层楼。"
        match = check("五绝", body)
        self.assertEqual(match["status"], "所检项符合")
        self.assertEqual(match["candidates"][0]["rhymes"][0]["shared"][0]["group"], "十一尤")
        bad = check("五绝", body.replace("楼", "山"))
        self.assertEqual(bad["status"], "不合所选谱")
        self.assertIn("韵部不合", [item["type"] for item in bad["candidates"][0]["errors"]])
        self.assertEqual(len(layouts("七律")[1]), 4)

    def test_ambiguous_reading_needs_evidence(self):
        body = "两个黄鹂鸣翠柳，一行白鹭上青天。窗含西岭千秋雪，门泊东吴万里船。"
        self.assertEqual(check("七绝", body)["status"], "待人工辨读")
        notes = {"2:2": {"tone": "下平声", "group": "七阳", "evidence": "一行，即一列。"}}
        self.assertEqual(check("七绝", body, notes)["status"], "所检项符合")
        notes["2:2"]["group"] = "十一尤"
        with self.assertRaises(ValueError):
            check("七绝", body, notes)

    def test_ci_variants_and_required_repetition(self):
        body = "常记溪亭日暮，沉醉不知归路。兴尽晚回舟，误入藕花深处。争渡，争渡。惊起一滩鸥鹭。"
        match = check("如梦令/后唐庄宗体", body)
        self.assertEqual(match["status"], "所检项符合")
        changed = check("如梦令/后唐庄宗体", body.replace("争渡，争渡", "争渡，归去"))
        self.assertIn("叠句不合", [item["type"] for item in changed["candidates"][0]["errors"]])
        variant = "腊半雪梅初绽，玉屑琼英碎剪。素艳与清香，别有风流堪羡。苞嫩，蕊浅。羞破寿阳人面。"
        issues = check("如梦令/梅苑六韵体", variant)["candidates"][0]["errors"]
        self.assertEqual([issue["type"] for issue in issues], ["韵部不合"])

    def test_merged_ci_rhymes_do_not_prove_change(self):
        body = "平林漠漠烟如织，寒山一带伤心碧。暝色入高楼，有人楼上愁。玉阶空伫立，宿鸟归飞急。何处是归程，长亭更短亭。"
        result = check("菩萨蛮/李白体", body)["candidates"][0]
        self.assertEqual(result["status"], "待人工辨读")
        self.assertIn("换韵待考", [item["type"] for item in result["review"]])

    def test_unknown_char_cannot_pass(self):
        body = "白日依山尽，黄河入海流。欲穷千里目，更上一层龘。"
        result = check("五绝", body)
        self.assertEqual(result["status"], "待人工辨读")
        self.assertIn("字未收", [item["type"] for item in result["candidates"][0]["review"]])

    def test_corpus_slot_preserves_source_and_applies_rhyme(self):
        rows = [
            {"line": "黄河入海流", "author": "王之涣", "title": "登鹳雀楼", "source": "https://zh.wikisource.org/wiki/登鸛雀樓"},
            {"line": "万径人踪灭", "author": "柳宗元", "title": "江雪", "source": "https://zh.wikisource.org/wiki/江雪"},
        ]
        result = shortlist("五绝", "仄起首句不入韵", 2, rows, "十一尤")["results"]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["source"], rows[0]["source"])


if __name__ == "__main__":
    unittest.main()
