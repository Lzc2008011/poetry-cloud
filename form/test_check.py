import unittest

from check import BOOKS, PATTERNS, Reading, check, layouts, lookup_readings, shortlist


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


class TraditionalLookupTests(unittest.TestCase):
    """繁简只读回退：原字未收时只借对应字形取音，不回写正文，也不扩充韵书。"""

    def test_traditional_masterpieces_lookup_without_mutation(self):
        cases = (
            (
                "王之涣《登鹳雀楼》繁体",
                "五绝",
                "白日依山盡，黃河入海流。欲窮千里目，更上一層樓。",
                ["白日依山盡", "黃河入海流", "欲窮千里目", "更上一層樓"],
                [
                    (1, 5, "盡", "尽"),
                    (2, 1, "黃", "黄"),
                    (3, 2, "窮", "穷"),
                    (4, 4, "層", "层"),
                    (4, 5, "樓", "楼"),
                ],
                ("流樓", "十一尤"),
            ),
            (
                "張繼《楓橋夜泊》繁体",
                "七绝",
                "月落烏啼霜滿天，江楓漁父對愁眠。姑蘇城外寒山寺，夜半鐘聲到客船。",
                ["月落烏啼霜滿天", "江楓漁父對愁眠", "姑蘇城外寒山寺", "夜半鐘聲到客船"],
                [
                    (1, 3, "烏", "乌"),
                    (1, 6, "滿", "满"),
                    (2, 2, "楓", "枫"),
                    (2, 3, "漁", "渔"),
                    (2, 5, "對", "对"),
                    (3, 2, "蘇", "苏"),
                    (4, 3, "鐘", "钟"),
                    (4, 4, "聲", "声"),
                ],
                ("天眠船", "一先"),
            ),
        )
        targets = "乌满尽钟声黄穷层楼"
        for char in targets:
            self.assertTrue(BOOKS["平水韵"][char])
        before = {char: set(BOOKS["平水韵"][char]) for char in targets}
        self.assertIsNone(lookup_readings("平水韵", "啼")[1])
        self.assertIn(Reading("上平声", "八齐"), lookup_readings("平水韵", "啼")[0])

        for label, form, body, expected_lines, expected_lookups, (rhyme_chars, rhyme_group) in cases:
            with self.subTest(poem=label):
                result = check(form, body)
                self.assertEqual(result["book"], "平水韵")
                self.assertEqual(result["lines"], expected_lines)
                self.assertEqual("".join(result["lines"]),
                                 "".join(char for char in body if char not in "，。"))
                self.assertIn("variant_lookups", result)
                self.assertEqual(
                    [(row["line"], row["column"], row["char"], row["mapped"])
                     for row in result["variant_lookups"]],
                    expected_lookups,
                )
                missing = {item.get("char") for candidate in result["candidates"]
                           for item in candidate["review"] if item["type"] == "字未收"}
                self.assertFalse(missing & {"烏", "啼", "滿", "盡", "鐘", "聲"})
                rhymes = [rhyme for candidate in result["candidates"]
                          for rhyme in candidate["rhymes"]
                          if "".join(rhyme["chars"]) == rhyme_chars]
                self.assertTrue(rhymes)
                self.assertEqual(
                    [(shared["polarity"], shared["group"]) for shared in rhymes[0]["shared"]],
                    [("平", rhyme_group)],
                )
                for char in "烏滿盡鐘聲黃窮層樓楓漁對蘇":
                    self.assertNotIn(char, BOOKS["平水韵"])

        after = {char: set(BOOKS["平水韵"][char]) for char in targets}
        self.assertEqual(before, after)


class NewCiPatternTests(unittest.TestCase):
    """16 个新增词牌的经典范作实测；范作用通行本或语料文本，按真实结果断言。"""

    # 语料库个别录文有异文：《卜算子》作「时见」「枫落吴江冷」，
    # 《江城子》作「断肠处」；测试用通行本，未改动原词，也未改动语料库。
    # 《清平乐》用语料所收李白「禁闈秋夜」，钦谱范词首句作「禁闈清夜」。
    CASES = {
        "水调歌头/苏轼体": {
            "label": "苏轼《水调歌头·明月几时有》",
            "body": "明月几时有，把酒问青天。不知天上宫阙，今夕是何年。我欲乘风归去，又恐琼楼玉宇，高处不胜寒。起舞弄清影，何似在人间。转朱阁，低绮户，照无眠。不应有恨，何事长向别时圆。人有悲欢离合，月有阴晴圆缺，此事古难全。但愿人长久，千里共婵娟。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([2, 4, 7, 9, 12, 14, 17, 19], "天年寒间眠圆全娟", [("平", "第七部")])],
        },
        "念奴娇/苏轼体": {
            "label": "苏轼《念奴娇·大江东去》",
            "body": "大江东去，浪淘尽千古风流人物。故垒西边，人道是三国周郎赤壁。乱石穿空，惊涛拍岸，卷起千堆雪。江山如画，一时多少豪杰。遥想公瑾当年，小乔初嫁了，雄姿英发。羽扇纶巾，谈笑间强虏灰飞烟灭。故国神游，多情应笑我，早生华发。人间如梦，一尊还酹江月。",
            "status": "不合所选谱",
            "errors": ["韵部不合"],
            "rhymes": [([2, 4, 7, 9, 12, 14, 17, 19], "物壁雪杰发灭发月", [])],
        },
        "满江红/柳永体": {
            "label": "柳永《满江红·暮雨初收》",
            "body": "暮雨初收，长川静征帆夜落。临岛屿蓼烟疏淡，苇风萧索。几许渔人飞短艇，尽载灯火归村落。遣行客当此念回程，伤漂泊。桐江好，烟漠漠。波似染，山如削。绕严陵滩畔，鹭飞鱼跃。游宦区区成底事，平生况有云泉约。归去来一曲仲宣吟，从军乐。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([2, 4, 6, 8, 10, 12, 14, 16, 18], "落索落泊漠削跃约乐", [("仄", "第十六部")])],
        },
        "八声甘州/柳永体": {
            "label": "柳永《八声甘州·对潇潇暮雨洒江天》",
            "body": "对潇潇暮雨洒江天，一番洗清秋。渐霜风凄惨，关河冷落，残照当楼。是处红衰翠减，苒苒物华休。惟有长江水，无语东流。不忍登高临远，望故乡渺邈，归思难收。叹年来踪迹，何事苦淹留。想佳人妆楼顒望，误几回天际识归舟。争知我倚阑干处，正恁凝愁。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([2, 5, 7, 9, 12, 14, 16, 18], "秋楼休流收留舟愁", [("平", "第十二部")])],
            "variant_lookups": [{"line": 15, "column": 6, "char": "顒", "mapped": "颙"}],
        },
        "临江仙/贺铸体": {
            "label": "苏轼《临江仙·夜饮东坡醒复醉》",
            "body": "夜饮东坡醒复醉，归来仿佛三更。家童鼻息已雷鸣。敲门都不应，倚杖听江声。长恨此身非我有，何时忘却营营。夜阑风静縠纹平。小舟从此逝，江海寄馀生。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([2, 3, 5, 7, 8, 10], "更鸣声营平生", [("平", "第十一部")])],
        },
        "蝶恋花/冯延巳体": {
            "label": "冯延巳《蝶恋花·六曲阑干偎碧树》繁体",
            "body": "六曲闌干偎碧樹，楊柳風輕，展盡黃金縷。誰把鈿箏移玉柱，穿簾海燕雙飛去。滿眼遊絲兼落絮，紅杏開時，一霎清明雨。濃醉覺來鶯亂語，驚殘好夢無尋處。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([1, 3, 4, 5, 6, 8, 9, 10], "樹縷柱去絮雨語處", [("仄", "第四部")])],
            "variant_chars": "闌樹楊風輕盡黃縷誰鈿箏簾雙飛滿遊絲紅開時濃覺來鶯亂語驚殘夢無尋處",
        },
        "鹧鸪天/晏几道体": {
            "label": "晏几道《鹧鸪天·彩袖殷勤捧玉锺》",
            "body": "彩袖殷勤捧玉锺。当年拼却醉颜红。舞低杨柳楼心月，歌尽桃花扇影风。从别后，忆相逢。几回魂梦与君同。今宵剩把银釭照，犹恐相逢是梦中。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([1, 2, 4, 6, 7, 9], "锺红风逢同中", [("平", "第一部")])],
        },
        "卜算子/苏轼体": {
            "label": "苏轼《卜算子·缺月挂疏桐》",
            "body": "缺月挂疏桐，漏断人初静。谁见幽人独往来，缥缈孤鸿影。惊起却回头，有恨无人省。拣尽寒枝不肯栖，寂寞沙洲冷。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([2, 4, 6, 8], "静影省冷", [("仄", "第十一部")])],
        },
        "清平乐/李白体": {
            "label": "李白《清平乐·禁闱秋夜》繁体（钦谱署李白体）",
            "body": "禁闈秋夜，月探金窗罅。玉帳鴛鴦噴蘭麝，時落銀燈香灺。女伴莫話孤眠，六宮羅綺三千。一笑皆生百媚，宸衷教在誰邊。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [
                ([1, 2, 3, 4], "夜罅麝灺", [("仄", "第十部")]),
                ([5, 6, 8], "眠千邊", [("平", "第七部")]),
            ],
            "variant_chars": "闈帳鴛鴦噴蘭時銀燈話宮羅綺誰邊",
        },
        "青玉案/贺铸体": {
            "label": "贺铸《青玉案·凌波不过横塘路》",
            "body": "凌波不过横塘路。但目送芳尘去。锦瑟华年谁与度。月桥花院，琐窗朱户。只有春知处。飞云冉冉蘅皋暮。彩笔新题断肠句。若问闲情都几许。一川烟草，满城风絮。梅子黄时雨。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([1, 2, 3, 6, 7, 8, 9, 12], "路去度处暮句许雨", [("仄", "第四部")])],
        },
        "定风波/苏轼体": {
            "label": "苏轼《定风波·莫听穿林打叶声》",
            "body": "莫听穿林打叶声。何妨吟啸且徐行。竹杖芒鞋轻胜马。谁怕。一蓑烟雨任平生。料峭春风吹酒醒。微冷。山头斜照却相迎。回首向来潇洒处。归去。也无风雨也无晴。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [
                ([1, 2, 5, 8, 11], "声行生迎晴", [("平", "第十一部")]),
                ([3, 4], "马怕", [("仄", "第十部")]),
                ([6, 7], "醒冷", [("仄", "第十一部")]),
                ([9, 10], "处去", [("仄", "第四部")]),
            ],
        },
        "声声慢/李清照体": {
            "label": "李清照《声声慢·寻寻觅觅》",
            "body": "寻寻觅觅，冷冷清清，凄凄惨惨戚戚。乍暖还寒时候，最难将息。三杯两盏淡酒，怎敌他晚来风急。雁过也，正伤心却是旧时相识。满地黄花堆积。憔悴损如今有谁忺摘。守著窗儿，独自怎生得黑。梧桐更兼细雨，到黄昏点点滴滴。这次第，怎一个愁字了得。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([1, 3, 5, 7, 9, 10, 11, 13, 15, 17], "觅戚息急识积摘黑滴得", [("仄", "第十七部")])],
            "missing": ["这"],
        },
        "江城子/苏轼体": {
            "label": "苏轼《江城子·十年生死两茫茫》",
            "body": "十年生死两茫茫。不思量。自难忘。千里孤坟，无处话凄凉。纵使相逢应不识，尘满面，鬓如霜。夜来幽梦忽还乡。小轩窗。正梳妆。相顾无言，惟有泪千行。料得年年肠断处，明月夜，短松冈。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([1, 2, 3, 5, 8, 9, 10, 11, 13, 16], "茫量忘凉霜乡窗妆行冈", [("平", "第二部")])],
        },
        "西江月/柳永体": {
            "label": "柳永《西江月·凤额绣帘高卷》",
            "body": "凤额绣帘高卷，兽环朱户频摇。两竿红日上花梢。春睡厌厌难觉。好梦狂随飞絮，闲愁浓胜香醪。不成雨暮与云朝。又是韶光过了。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [
                ([2, 3, 6, 7], "摇梢醪朝", [("平", "第八部")]),
                ([4, 8], "觉了", [("仄", "第八部")]),
            ],
        },
        "破阵子/晏殊体": {
            "label": "晏殊《破阵子·燕子来时新社》",
            "body": "燕子来时新社，梨花落后清明。池上碧苔三四点，叶底黄鹂一两声。日长飞絮轻。巧笑东邻女伴，采桑径里逢迎。疑怪昨宵春梦好，元是今朝斗草赢。笑从双脸生。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([2, 4, 5, 7, 9, 10], "明声轻迎赢生", [("平", "第十一部")])],
        },
        "永遇乐/苏轼体": {
            "label": "苏轼《永遇乐·明月如霜》",
            "body": "明月如霜，好风如水，清景无限。曲港跳鱼，圆荷泻露，寂寞无人见。紞如三鼓，铿然一叶，黯黯梦云惊断。夜茫茫重寻无处，觉来小园行遍。天涯倦客，山中归路，望断故园心眼。燕子楼空，佳人何在，空锁楼中燕。古今如梦，何曾梦觉，但有旧欢新怨。异时对黄楼夜景，为余浩叹。",
            "status": "待人工辨读",
            "errors": [],
            "rhymes": [([3, 6, 9, 11, 14, 17, 20, 22], "限见断遍眼燕怨叹", [("仄", "第七部")])],
        },
    }

    def test_sixteen_new_patterns_against_classic_lyrics(self):
        self.assertEqual(len(self.CASES), 16)
        self.assertEqual(len(PATTERNS), 22)
        for form, case in self.CASES.items():
            with self.subTest(form=form):
                self.assertIn(form, PATTERNS)
                result = check(form, case["body"])
                self.assertEqual(result["book"], "词林正韵")
                self.assertEqual(len(result["lines"]), len(PATTERNS[form]["patterns"]), case["label"])
                self.assertEqual(result["status"], case["status"], case["label"])
                candidate = result["candidates"][0]
                self.assertEqual([error["type"] for error in candidate["errors"]],
                                 case["errors"], case["label"])
                self.assertEqual(
                    [(group["lines"], "".join(group["chars"]),
                      [(shared["polarity"], shared["group"]) for shared in group["shared"]])
                     for group in candidate["rhymes"]],
                    case["rhymes"], case["label"],
                )
                if "variant_lookups" in case:
                    self.assertEqual(result.get("variant_lookups"), case["variant_lookups"])
                elif "variant_chars" in case:
                    lookups = result.get("variant_lookups") or []
                    self.assertEqual("".join(row["char"] for row in lookups),
                                     case["variant_chars"])
                    for row in lookups:
                        self.assertTrue(lookup_readings("词林正韵", row["mapped"])[0])
                else:
                    self.assertIsNone(result.get("variant_lookups"))
                if "missing" in case:
                    self.assertEqual(
                        sorted({item["char"] for item in candidate["review"]
                                if item["type"] == "字未收"}),
                        case["missing"],
                    )

    def test_niannujiao_entering_tone_loan_rhyme_is_reported(self):
        # 苏轼《念奴娇》「壁」属词林第十七部，其余韵脚属第十八部；
        # 宋词入声通押是原作事实，这里如实记录程序的「韵部不合」，不修改原词。
        result = check("念奴娇/苏轼体", self.CASES["念奴娇/苏轼体"]["body"])
        detail = result["candidates"][0]["rhymes"][0]
        by_char = {char: [reading["group"] for reading in values]
                   for char, values in zip(detail["chars"], detail["by_line"])}
        self.assertEqual(by_char["壁"], ["第十七部"])
        for char, groups in by_char.items():
            if char != "壁":
                self.assertEqual(groups, ["第十八部"])
        self.assertEqual(result["status"], "不合所选谱")
        self.assertEqual([error["type"] for error in result["candidates"][0]["errors"]],
                         ["韵部不合"])


if __name__ == "__main__":
    unittest.main()
