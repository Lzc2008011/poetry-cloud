"""Offline historical-rhyme constraints. Run with Python 3.10+."""

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import product
import json
from pathlib import Path
import re
import sys
import unicodedata


HERE = Path(__file__).resolve().parent
P, Z, W = "平", "仄", "中"
POEMS = {"五绝": (5, 4), "七绝": (7, 4), "五律": (5, 8), "七律": (7, 8)}


@dataclass(frozen=True, order=True)
class Reading:
    tone: str
    group: str

    @property
    def polarity(self):
        return P if "平" in self.tone else Z


def load_books():
    books = defaultdict(lambda: defaultdict(set))
    for row in (HERE / "rhyme.tsv").read_text(encoding="utf-8").splitlines():
        book, tone, group, chars = row.split("\t")
        for char in chars:
            books[book][char].add(Reading(tone, group))
    return books


BOOKS = load_books()
PATTERNS = json.loads((HERE / "patterns.json").read_text(encoding="utf-8"))


def split_text(text):
    lines = []
    for part in re.split(r"[，,。．.!！？?；;、\n]+", text):
        line = "".join(char for char in part if not char.isspace())
        if not line:
            continue
        if any("IDEOGRAPH" not in unicodedata.name(char, "") for char in line):
            raise ValueError("正文只接受汉字与常用句读；请移除题名、括注和其他符号。")
        lines.append(line)
    return lines


def layouts(form):
    if form in PATTERNS:
        return "词林正韵", {form: PATTERNS[form]}
    if form not in POEMS:
        raise ValueError("请选择五绝、七绝、五律、七律或 book 子命令列出的具体词体。")
    width, height = POEMS[form]
    endings = {
        "A": "中仄中平仄",
        "B": "中仄仄平平",
        "C": "平平仄仄平",
        "D": "中平平仄仄",
    }
    profiles = {
        "仄起首句不入韵": "ACDB",
        "仄起首句入韵": "BCDB",
        "平起首句不入韵": "DBAC",
        "平起首句入韵": "CBAC",
    }
    variants = {}
    for name, keys in profiles.items():
        if width == 7:
            name = (P if name[0] == Z else Z) + name[1:]
        base = keys + ("ACDB" if keys[1] == "C" else "DBAC")
        patterns = []
        for key in base[:height]:
            lead = "" if width == 5 else ("中平" if key in "AB" else "中仄")
            tails = [endings[key]]
            if key == "C":
                tails.append("仄平平仄平")
            if key == "D":
                tails.append("平平仄平仄")
            patterns.append([lead + tail for tail in tails])
        rhyme_lines = list(range(2, height + 1, 2))
        if "首句入韵" in name:
            rhyme_lines.insert(0, 1)
        variants[name] = {
            "patterns": patterns, "rhymes": [rhyme_lines], "repeats": [],
            "source": "https://www.gongfa.com/wanglishilv.htm",
        }
    return "平水韵", variants


# Static lookup-only orthographic bridge; never convert input text or BOOKS.
# Adapted from poetry-cloud/common.py VARIANT_GROUPS; exclude recall-only 花/华.
# First character is the target. Exact historical readings always take priority.
from types import MappingProxyType

VARIANT_MAP = MappingProxyType({
    variant: group[0]
    for group in """
归歸 风風 云雲 无無 独獨 绿綠緑 尽盡 寻尋 间間 满滿 鸟鳥 乌烏 万萬 叶葉 梦夢
乡鄉 远遠 见見 来來 过過 时時 声聲 长長 东東 关關 门門 闱闈 红紅 杨楊 柳栁
烟煙 钟鐘鍾 诗詩 词詞 对對 后後 发發髮 游遊 凭憑 为爲為 听聽 楼樓 静靜 残殘
阶階 灯燈 摇搖 临臨 灭滅 馆館 宫宮 铃鈴 轻輕 犹猶 窗牕 帘簾 帐帳 泪淚 乱亂 断斷 边邊
还還 辞辭 开開 飞飛 书書 画畫 剑劍 马馬 车車 问問 闻聞 觉覺 惊驚 忧憂
怜憐 忆憶 怀懷 两兩 双雙 阴陰 阳陽 雾霧 电電 蓝藍 黄黃 苍蒼 节節 岁歲
晓曉 昼晝 旧舊 亲親 国國 墙牆墻 桥橋 湾灣 滩灘 渔漁 桨槳 缆纜 渊淵 泽澤
涛濤 涌湧 湿濕 凉涼 温溫 热熱 树樹 兰蘭 莲蓮 芦蘆 苇葦 萝蘿 银銀 镜鏡 钿鈿
烛燭 炉爐 盏盞 杯桮 壶壺 箫簫 筝箏 咏詠 赋賦 笔筆 纸紙 砚硯 卷捲 册冊
简簡 报報 语語 话話 说說 叹歎嘆 喷噴 鸣鳴 诵誦 读讀 写寫 题題 录錄 记記 删刪
换換 转轉 进進 驻駐 别別 离離 观觀 顾顧 窥窺 动動 飘飄 坠墜 沉沈 升昇
闭閉 锁鎖 烧燒 浊濁 浅淺 宽寬 细細 单單 岭嶺 谁誰 驿驛 爱愛 处處 头頭
颜顏 额額 须須鬚 鬓鬢 齿齒 脸臉 肠腸 肤膚 胆膽 肿腫 脉脈 胜勝 腊臘 腻膩
恋戀 恼惱 惭慚 惨慘 怅悵 怆愴 态態 认認 识識 诚誠 谢謝 许許 诉訴 论論
讳諱 讥譏 讶訝 访訪 设設 评評 试試 误誤 诺諾 谈談 请請 谓謂 谕諭 谷穀
赞贊讚 谣謠 谱譜 谩謾 谗讒 谙諳 谏諫 谪謫 让讓 议議 贝貝 财財 贡貢 贫貧
贵貴 贤賢 赏賞 赐賜 赠贈 负負 败敗 质質 贾賈 赊賒 赎贖 战戰 戏戲 敌敵
数數 敛斂 斋齋 斩斬 显顯 晕暈 晖暉 暂暫 昙曇 旷曠 机機 杀殺 杂雜 权權
枫楓 枣棗 枪槍 栖棲 栏欄 栋棟 样樣 榄欖 检檢 樱櫻 橹櫓 橼櫞 檐簷 欢歡
欧歐 叠疊 气氣 汉漢 汤湯 沟溝 沧滄 沪滬 泸瀘 洁潔 洒灑 浏瀏 济濟 浓濃
润潤 涧澗 淀澱 渐漸 渍漬 溪谿 溅濺 滚滾 滤濾 潇瀟 潜潛 潋瀲 濒瀕 烂爛
焰燄 灿燦 烁爍 爷爺 犊犢 狮獅 猎獵 猪豬 献獻 兽獸 环環 琼瓊 瑶瑤 璎瓔
瓒瓚 瓯甌 疏疎 痴癡 皑皚 盖蓋 盗盜 盘盤 睁睜 瞒瞞 矫矯 矶磯 矿礦 砺礪
碍礙 礼禮 祸禍 祯禎 禅禪 种種 积積 称稱 秽穢 稳穩 穷窮 窃竊 窦竇 窜竄
竞競 笼籠 筹籌 签簽 籁籟 篮籃 丝絲 纱紗 纤纖縴 约約 纨紈 纪紀 纯純 纹紋 纺紡
纽紐 线線 练練 织織 终終 绕繞 绛絳 结結 绣繡 绮綺 绵綿 绳繩 绽綻 维維
绪緒 绸綢 续續 缘緣 缕縷 缠纏 缥縹 缨纓 缤繽 缩縮 纵縱 总總 绝絕 罗羅
网網 罢罷 羁羈 翘翹 翻飜 耸聳 职職 联聯 肃肅 脱脫 舍捨 舆輿 舰艦 艳艷豔
艺藝 茎莖 荐薦 药藥 莺鶯 莹瑩 萧蕭 萤螢 营營 萦縈 蒌蔞 蒋蔣 蓦驀 蔷薔
蕴蘊 薮藪 藓蘚 虏虜 虚虛 虫蟲 蚁蟻 蛮蠻 蝉蟬 补補 衔銜 袄襖 袜襪 袭襲
装裝 览覽 觅覓 规規 触觸 计計 讯訊 讨討 训訓 诏詔 诛誅 诣詣 诧詫 诲誨
谅諒 谨謹 趋趨 跃躍 践踐 踪蹤 蹑躡 躯軀 轩軒 轮輪 软軟 轰轟 轴軸 辇輦
辉輝 辗輾 辚轔 辩辯 迁遷 迟遲 迹跡 适適 选選 遗遺 辽遼 郁鬱 郑鄭 邻鄰
酿釀 释釋 针針 钩鉤 钱錢 铁鐵 铅鉛 铭銘 锋鋒 锦錦 锡錫 错錯 键鍵 销銷
锈鏽 镇鎮 阔闊 阑闌 阙闕 阁閣 阵陣 际際 陈陳 陆陸 陕陝 险險 随隨 隐隱
难難 雏雛 雕鵰 霁霽 雳靂 颊頰 颈頸 颓頹 颠顛 颤顫 飒颯 饭飯 饮飲 饥飢饑
饱飽 饼餅 饯餞 余餘 馋饞 驱驅 驰馳 骄驕 骑騎 骏駿 骤驟 鱼魚 鲜鮮 鲤鯉
鲸鯨 鳞鱗 鲁魯 鸠鳩 鸡雞 鸥鷗 鸦鴉 鸭鴨 鸳鴛 鸯鴦 鸿鴻 鹃鵑 鹊鵲 鹏鵬
鹤鶴 鹦鸚 鸾鸞 鹭鷺 麦麥 黾黽 齐齊 龄齡 龙龍 龟龜 苏蘇 层層 啼嗁 颙顒
钟锺鐘鍾
""".split()
    for variant in group[1:]
})


def lookup_readings(book, char):
    """Return existing candidates, falling back once only on an exact miss."""
    exact = BOOKS[book].get(char, set())
    if exact:
        return exact, None
    mapped = VARIANT_MAP.get(char)
    readings = BOOKS[book].get(mapped, set()) if mapped else set()
    return readings, mapped if readings else None


def options_for(book, lines, overrides):
    options = [[lookup_readings(book, char)[0] for char in line] for line in lines]
    for position, row in overrides.items():
        if not re.fullmatch(r"[1-9]\d*:[1-9]\d*", position):
            raise ValueError(f"读音裁定位置无效：{position}")
        i, j = (int(value) - 1 for value in position.split(":"))
        if i >= len(lines) or j >= len(lines[i]):
            raise ValueError(f"读音裁定超出正文：{position}")
        if not isinstance(row, dict) or not all(
            isinstance(row.get(key), str) and row[key].strip()
            for key in ("tone", "group", "evidence")
        ):
            raise ValueError(f"读音裁定需填写 tone、group、evidence：{position}")
        picked = Reading(row["tone"], row["group"])
        if picked not in options[i][j]:
            raise ValueError(f"读音裁定不在当前韵书候选内：{position}，{lines[i][j]}")
        options[i][j] = {picked}
    return options


def alternatives(pattern):
    return [pattern] if isinstance(pattern, str) else pattern


def line_fits(tone_line, patterns):
    return any(all(req == W or req == actual for req, actual in zip(pattern, tone_line))
               for pattern in patterns)


def inspect_line(line, options, patterns, line_no):
    certain, review = [], []
    if len(line) != len(patterns[0]):
        return [{"type": "字数", "line": line_no, "expected": len(patterns[0]), "actual": len(line)}], review
    tones = [{reading.polarity for reading in readings} for readings in options]
    if not all(tones):
        for index, allowed in enumerate(tones, 1):
            if not allowed:
                review.append({"type": "字未收", "line": line_no, "column": index, "char": line[index - 1]})
    outcomes = {line_fits(tone_line, patterns) for tone_line in product(*(t or {P, Z} for t in tones))}
    if True not in outcomes:
        certain.append({"type": "平仄不合", "line": line_no, "expected": patterns,
                        "actual": ["".join(sorted(t)) or "?" for t in tones]})
    elif False in outcomes:
        for index, allowed in enumerate(tones, 1):
            if len(allowed) > 1 and any(pattern[index - 1] != W for pattern in patterns):
                review.append({"type": "平仄需辨读", "line": line_no, "column": index,
                               "char": line[index - 1], "options": [asdict(r) for r in sorted(options[index - 1])]})
    return certain, review


def rhyme_report(book, lines, options, recipe):
    errors, review, detail = [], [], []
    for group_number, group in enumerate(recipe["rhymes"], 1):
        candidates = []
        expected = []
        for row in group:
            patterns = alternatives(recipe["patterns"][row - 1])
            final_polarities = {pattern[-1] for pattern in patterns}
            readings = options[row - 1][-1]
            candidates.append({(r.polarity, r.group) for r in readings
                               if r.polarity in final_polarities})
            expected.append(bool(readings))
        known = [candidate for candidate, found in zip(candidates, expected) if found]
        shared = set.intersection(*known) if known else set()
        detail.append({"group": group_number, "lines": group, "chars": [lines[row - 1][-1] for row in group],
                       "shared": [{"polarity": tone, "group": name} for tone, name in sorted(shared)],
                       "by_line": [[{"polarity": tone, "group": name} for tone, name in sorted(values)]
                                   for values in candidates]})
        if known and not shared:
            errors.append({"type": "韵部不合", "lines": group})
        elif not all(expected):
            review.append({"type": "韵脚待核", "lines": group})
        elif len(shared) != 1 or any(candidate != shared for candidate in candidates):
            review.append({"type": "韵脚需辨读", "lines": group})
        if book == "平水韵" and len(set(detail[-1]["chars"])) != len(group):
            errors.append({"type": "近体重韵字", "lines": group})
    for first, second in recipe.get("rhyme_links", []):
        linked = [detail[number - 1] for number in (first, second)]
        shared_groups = [{value["group"] for value in row["shared"]} for row in linked]
        if all(shared_groups) and not set.intersection(*shared_groups):
            errors.append({"type": "韵部不合", "lines": [n for row in linked for n in row["lines"]]})
    for first, second in recipe.get("changes", []):
        before, after = detail[first - 1]["shared"], detail[second - 1]["shared"]
        groups_before = {value["group"] for value in before}
        groups_after = {value["group"] for value in after}
        if groups_before & groups_after:
            review.append({"type": "换韵待考", "groups": [first, second],
                           "reason": "韵书合部可能掩盖原作换韵，需对照词例和较细韵目。"})
    return errors, review, detail


def check(form, text, overrides=None):
    book, variants = layouts(form)
    lines = split_text(text)
    options = options_for(book, lines, overrides or {})
    results = []
    for name, recipe in variants.items():
        patterns = recipe["patterns"]
        errors, review, rhymes = [], [], []
        if len(lines) != len(patterns):
            errors.append({"type": "句数", "expected": len(patterns), "actual": len(lines)})
        else:
            for index, (line, readings, pattern) in enumerate(zip(lines, options, patterns), 1):
                mismatch, ambiguous = inspect_line(line, readings, alternatives(pattern), index)
                errors.extend(mismatch)
                review.extend(ambiguous)
            for first, second in recipe["repeats"]:
                if lines[first - 1] != lines[second - 1]:
                    errors.append({"type": "叠句不合", "lines": [first, second]})
            if all(len(line) == len(alternatives(pat)[0]) for line, pat in zip(lines, patterns)):
                mismatch, ambiguous, rhymes = rhyme_report(book, lines, options, recipe)
                errors.extend(mismatch)
                review.extend(ambiguous)
        status = "不合所选谱" if errors else ("待人工辨读" if review else "所检项符合")
        results.append({"variant": name, "status": status, "errors": errors, "review": review,
                        "rhymes": rhymes, "source": recipe["source"]})
    rank = {"所检项符合": 0, "待人工辨读": 1, "不合所选谱": 2}
    results.sort(key=lambda row: (rank[row["status"]], len(row["errors"]), len(row["review"])))
    result = {"form": form, "book": book, "status": results[0]["status"], "lines": lines,
              "candidates": results, "manual_readings": overrides or {}}
    variant_lookups = [
        {"line": i, "column": j, "char": char, "mapped": mapped}
        for i, line in enumerate(lines, 1)
        for j, char in enumerate(line, 1)
        if (mapped := lookup_readings(book, char)[1]) is not None
    ]
    if variant_lookups:
        result["variant_lookups"] = variant_lookups
    return result


def shortlist(form, variant, slot, records, rhyme=None):
    """Screen exact corpus lines for one slot. Every surviving record retains source fields."""
    book, variants = layouts(form)
    if variant not in variants:
        raise ValueError("slot 需要显式指定格式。请先用 book 查看格式名称。")
    recipe = variants[variant]
    if not 1 <= slot <= len(recipe["patterns"]):
        raise ValueError("目标句位超出谱式。")
    if rhyme and not any(slot in group for group in recipe["rhymes"]):
        raise ValueError("指定句位不是独立韵位。")
    if not isinstance(records, list):
        raise ValueError("集句候选 JSON 必须为数组。")
    patterns = alternatives(recipe["patterns"][slot - 1])
    retained = []
    for row in records:
        if not isinstance(row, dict) or any(
            not isinstance(row.get(key), str) or not row[key].strip()
            for key in ("line", "author", "title", "source")
        ):
            raise ValueError("每条候选须有 line、author、title、source，且均为非空字符串。")
        lines = split_text(row["line"])
        if len(lines) != 1:
            raise ValueError("候选必须是一条完整原句。")
        line = lines[0]
        options = options_for(book, lines, {})[0]
        errors, review = inspect_line(line, options, patterns, slot)
        if errors:
            continue
        if rhyme:
            legal = {r.group for r in options[-1] if any(r.polarity == p[-1] for p in patterns)}
            if legal and rhyme not in legal:
                continue
            if legal != {rhyme}:
                review.append({"type": "韵脚待辨读", "expected": rhyme, "choices": sorted(legal)})
        retained.append({**row, "status": "待人工辨读" if review else "句位初筛符合", "review": review})
    return {"form": form, "variant": variant, "slot": slot, "book": book, "results": retained}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("book", help="列出格律谱式与收录词体")
    lookup = sub.add_parser("lookup", help="列出历史韵书候选")
    lookup.add_argument("book", choices=sorted(BOOKS))
    lookup.add_argument("characters")
    validate = sub.add_parser("check", help="按具体诗体或词体校验整首")
    validate.add_argument("form")
    validate.add_argument("file", type=Path, help="只含正文的 UTF-8 文件")
    validate.add_argument("--readings", type=Path, help="带证据的逐位置读音裁定 JSON")
    slot = sub.add_parser("slot", help="按句位初筛带出处的集句候选")
    slot.add_argument("form")
    slot.add_argument("variant")
    slot.add_argument("number", type=int)
    slot.add_argument("file", type=Path, help="含 line、author、title、source 的 JSON 数组")
    slot.add_argument("--rhyme")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "book":
            result = {form: layouts(form)[1] for form in (*POEMS, *PATTERNS)}
        elif args.command == "lookup":
            result = {char: [asdict(r) for r in sorted(lookup_readings(args.book, char)[0])]
                      for char in args.characters if not char.isspace()}
        else:
            body = args.file.read_text(encoding="utf-8-sig")
            if args.command == "check":
                overrides = json.loads(args.readings.read_text(encoding="utf-8-sig")) if args.readings else {}
                if not isinstance(overrides, dict):
                    raise ValueError("读音裁定 JSON 必须是对象。")
                result = check(args.form, body, overrides)
            else:
                result = shortlist(args.form, args.variant, args.number, json.loads(body), args.rhyme)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return {"待人工辨读": 2, "不合所选谱": 1}.get(result.get("status"), 0)
    except (OSError, ValueError) as exc:
        parser.exit(3, f"{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
