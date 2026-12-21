"""Read-only source/prosody adapter. No database or derived corpus is created."""
from collections import defaultdict
import importlib.util
from itertools import product
import json
from pathlib import Path
import re
import sqlite3
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location('wenxin_cloud_prosody', ROOT / 'form' / 'check.py')
prosody = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = prosody
spec.loader.exec_module(prosody)

# Query expansion only: never normalize a returned corpus line or a lock.
# Includes historical graphic variants and ambiguous query alternatives (花/華,
# 發/髮 etc.). These are recall hints, never a text conversion dictionary.
VARIANT_GROUPS = tuple('''
归歸 风風 云雲 无無 独獨 绿綠緑 尽盡 间間 满滿 鸟鳥 乌烏 万萬 叶葉 梦夢
乡鄉 远遠 见見 来來 过過 时時 声聲 长長 东東 关關 门門 红紅 杨楊 柳栁
烟煙 钟鐘鍾 诗詩 词詞 对對 后後 发發髮 游遊 凭憑 为爲為 听聽 楼樓 静靜 残殘
阶階 灯燈 摇搖 临臨 灭滅 馆館 铃鈴 轻輕 犹猶 窗牕 淚泪 乱亂 断斷 边邊
还還 辞辭 开開 飞飛 花华華 书書 画畫 剑劍 马馬 车車 问問 闻聞 觉覺 惊驚
忧憂 怜憐 忆憶 怀懷 两兩 双雙 阴陰 阳陽 雾霧 电電 蓝藍 黄黃 苍蒼 节節
岁歲 晓曉 昼晝 旧舊 亲親 国國 墙牆墻 桥橋 湾灣 滩灘 渔漁 桨槳 缆纜 渊淵
泽澤 涛濤 涌湧 湿濕 凉涼 温溫 热熱 树樹 兰蘭 莲蓮 芦蘆 苇葦 萝蘿 银銀
镜鏡 烛燭 炉爐 盏盞 杯桮 壶壺 箫簫 筝箏 咏詠 赋賦 笔筆 纸紙 砚硯 卷捲
册冊 简簡 报報 语語 话話 说說 叹歎嘆 鸣鳴 诵誦 读讀 写寫 题題 录錄 记記
删刪 换換 转轉 进進 驻駐 别別 离離 观觀 顾顧 窥窺 动動 飘飄 坠墜 沉沈
升昇 闭閉 锁鎖 烧燒 浊濁 浅淺 宽寬 细細 单單 岭嶺 谁誰 驿驛 爱愛 处處
头頭 颜顏 额額 须須鬚 鬓鬢 齿齒 脸臉 肠腸 肤膚 胆膽 肿腫 脉脈 胜勝 腊臘
腻膩 恋戀 恼惱 惭慚 惨慘 怅悵 怆愴 态態 认認 识識 诚誠 谢謝 许許 诉訴
论論 讳諱 讥譏 讶訝 访訪 设設 评評 试試 误誤 诺諾 谈談 请請 谓謂 谕諭
谷穀 赞贊讚 谣謠 谱譜 谩謾 谗讒 谙諳 谏諫 谪謫 让讓 议議 贝貝 财財 贡貢
贫貧 贵貴 贤賢 赏賞 赐賜 赠贈 负負 败敗 质質 贾賈 赊賒 赎贖 战戰 戏戲
敌敵 数數 敛斂 斋齋 斩斬 显顯 晕暈 晖暉 暂暫 昙曇 旷曠 机機 杀殺 杂雜
权權 枫楓 枣棗 枪槍 栖棲 栏欄 栋棟 样樣 榄欖 检檢 樱櫻 橹櫓 橼櫞 檐簷
欢歡 欧歐 叠疊 气氣 汉漢 汤湯 沟溝 沧滄 沪滬 泸瀘 洁潔 洒灑 浏瀏 济濟
浓濃 润潤 涧澗 淀澱 渐漸 渍漬 溪谿 溅濺 滚滾 滤濾 潇瀟 潜潛 潋瀲 濒瀕
烂爛 焰燄 灿燦 烁爍 爷爺 犊犢 狮獅 猎獵 猪豬 献獻 兽獸 环環 琼瓊 瑶瑤
璎瓔 瓒瓚 瓯甌 疏疎 痴癡 皑皚 盖蓋 盗盜 盘盤 睁睜 瞒瞞 矫矯 矶磯 矿礦
砺礪 碍礙 礼禮 祸禍 祯禎 禅禪 种種 积積 称稱 秽穢 稳穩 穷窮 窃竊 窦竇
窜竄 竞競 笼籠 筹籌 签簽 籁籟 篮籃 纱紗 纤纖縴 约約 纨紈 纪紀 纯純 纹紋
纺紡 纽紐 线線 练練 织織 终終 绕繞 绛絳 结結 绣繡 绮綺 绵綿 绳繩 绽綻
维維 绪緒 绸綢 续續 缘緣 缕縷 缠纏 缥縹 缨纓 缤繽 缩縮 纵縱 总總 绝絕
罗羅 网網 罢罷 羁羈 翘翹 翻飜 耸聳 职職 联聯 肃肅 脱脫 舍捨 舆輿 舰艦
艳艷豔 艺藝 茎莖 荐薦 药藥 莺鶯 莹瑩 萧蕭 萤螢 营營 萦縈 蒌蔞 蒋蔣 蓦驀
蔷薔 蕴蘊 薮藪 藓蘚 虏虜 虚虛 虫蟲 蚁蟻 蛮蠻 蝉蟬 补補 衔銜 袄襖 袜襪
袭襲 装裝 览覽 觅覓 规規 触觸 计計 讯訊 讨討 训訓 诏詔 诛誅 诣詣 诧詫
诲誨 谅諒 谨謹 趋趨 跃躍 践踐 踪蹤 蹑躡 躯軀 轩軒 轮輪 软軟 轰轟 轴軸
辇輦 辉輝 辗輾 辚轔 辩辯 迁遷 迟遲 迹跡 适適 选選 遗遺 辽遼 郁鬱 郑鄭
邻鄰 酿釀 释釋 针針 钩鉤 钱錢 铁鐵 铅鉛 铭銘 锋鋒 锦錦 锡錫 错錯 键鍵
销銷 锈鏽 镇鎮 阔闊 阑闌 阙闕 阁閣 阵陣 际際 陈陳 陆陸 陕陝 险險 随隨
隐隱 难難 雏雛 雕鵰 霁霽 雳靂 颊頰 颈頸 颓頹 颠顛 颤顫 飒颯 饭飯 饮飲
饥飢饑 饱飽 饼餅 饯餞 馀餘 余餘 馋饞 驱驅 驰馳 骄驕 骑騎 骏駿 骤驟 鱼魚
鲜鮮 鲤鯉 鲸鯨 鳞鱗 鲁魯 鸠鳩 鸡雞 鸥鷗 鸦鴉 鸭鴨 鸳鴛 鸯鴦 鸿鴻 鹃鵑
鹊鵲 鹏鵬 鹤鶴 鹦鸚 鸾鸞 鹭鷺 麦麥 黾黽 齐齊 龄齡 龙龍 龟龜
'''.split())


def _variant_index(groups):
    # Merge overlaps, so 余/餘/馀 and 花/华/華 expand symmetrically.
    index = {}
    for group in groups:
        merged = set(group)
        for char in group:
            merged.update(index.get(char, ()))
        ordered = tuple(sorted(merged))
        for char in merged:
            index[char] = ordered
    return index


VARIANTS = _variant_index(VARIANT_GROUPS)
IMAGERY = {
    '天象': set('日月星雲云霞風风雨雪霜露雷虹'),
    '山水': set('山峰嶺岭岩江河湖海溪泉波浪水岸洲灘滩'),
    '草木': set('花草柳楊杨梅松竹蘭兰菊桃杏葉叶蓮莲荷'),
    '行旅': set('舟船帆棹路歸归行客旅馬马驛驿'),
    '时序': set('春夏秋冬朝暮晨夕夜曉晓寒暖歲岁年'),
    '人事': set('人君我汝誰谁心愁思憶忆夢梦酒淚泪'),
    '动作': set('飛飞落流照入出來来去過过望看聽听鳴鸣泊'),
    '色质': set('白黑青紅红碧翠綠绿紫黃黄清濁浊明暗深淺浅'),
}


def expand_cue(text):
    """Bound combinatorial expansion to 64 common orthographic alternatives."""
    result = []
    for chars in product(*(VARIANTS.get(c, (c,)) for c in text)):
        result.append(''.join(chars))
        if len(result) >= 64:
            break
    return tuple(dict.fromkeys([text, *result]))


# Canonical key for title comparison only. Every orthographic variant of a
# character maps to the same deterministic representative; text, locks and
# corpus lines are never rewritten. Whitespace is ignored because catalogue
# titles sometimes contain alignment spaces.
TITLE_CANON = {char: variants[0] for char, variants in VARIANTS.items()}


def title_key(text):
    """繁简/异体兼容的标题匹配键；只用于排除诗集，不改写正文。"""
    return ''.join(TITLE_CANON.get(char, char) for char in text if not char.isspace())


def parse_cues(cues):
    result = defaultdict(list)
    if not cues:
        return result
    for token in re.split('[,，;；]', cues if isinstance(cues, str) else ','.join(cues)):
        token = token.strip()
        if not token:
            continue
        key, sep, word = token.partition(':')
        if not sep:
            key, word = 'any', token
        if key != 'any' and (not key.isdigit() or int(key) < 1):
            raise ValueError('线索句位须为正整数或 any。')
        if not word:
            raise ValueError('线索词不能为空。')
        result[key].append(expand_cue(word))
    return result


def cue_value(line, cues, slot):
    groups = cues.get('any', []) + cues.get(str(slot), [])
    return sum(any(word in line for word in group) for group in groups) / max(1, len(groups))


def imagery(line):
    return {name for name, chars in IMAGERY.items() if chars.intersection(line)}


def open_readonly(path):
    path = Path(path).resolve()
    try:
        db = sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)
        db.execute('SELECT name FROM sqlite_master LIMIT 1').fetchone()
    except sqlite3.Error:
        if 'db' in locals():
            db.close()
        db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    return db


class Corpus:
    def __init__(self, path=None):
        self.db = open_readonly(path or ROOT / 'concordance' / 'concordance.sqlite3')

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    def rows(self, length=None, words=(), exact=None, dynasty=None, genre=None,
             exclude_author=(), author=None, limit=None, extra='', params=()):
        conditions = ['l.eligible=1', 'w.marked=0', "trim(w.author)<>''", "trim(w.title)<>''"]
        values = []
        join = ''
        if length:
            conditions.append('l.han_count=?')
            values.append(length)
        if exact is not None:
            words = (exact,)
            conditions.append('l.text=?')
            values.append(exact)
        if words:
            if all(len(w) >= 3 for w in words):
                join = 'JOIN line_fts ON line_fts.rowid=l.id'
                conditions.append('line_fts MATCH ?')
                values.append(' OR '.join('"' + w.replace('"', '""') + '"' for w in words))
            conditions.append('(' + ' OR '.join('instr(l.text,?)>0' for _ in words) + ')')
            values.extend(words)
        for name, value in (('dynasty', dynasty), ('genre', genre), ('author', author)):
            if value:
                options = value.split(',') if isinstance(value, str) else list(value)
                conditions.append('w.' + name + ' IN (' + ','.join('?' for _ in options) + ')')
                values.extend(options)
        if isinstance(exclude_author, str):
            exclude_author = exclude_author.split(',')
        if exclude_author:
            conditions.append('w.author NOT IN (' + ','.join('?' for _ in exclude_author) + ')')
            values.extend(exclude_author)
        if extra:
            conditions.append(extra)
            values.extend(params)
        sql = ('SELECT l.*,w.author,w.title,w.dynasty,w.genre FROM lines l '
               'JOIN works w ON w.id=l.work ' + join + ' WHERE ' + ' AND '.join(conditions) + ' ORDER BY l.id')
        if limit:
            sql += ' LIMIT ?'
            values.append(limit)
        return self.db.execute(sql, values)

    def exact(self, text, **filters):
        return list(self.rows(length=len(text), exact=text, **filters))

    def record(self, row):
        work = self.db.execute('SELECT * FROM works WHERE id=?', (row['work'],)).fetchone()
        neighbors = self.db.execute('SELECT id,text FROM lines WHERE work=? ORDER BY id', (row['work'],)).fetchall()
        idx = next(i for i, x in enumerate(neighbors) if x['id'] == row['id'])
        paragraphs = json.loads(work['paragraphs'])
        sources = json.loads(work['sources'])
        return {'line': row['text'], 'author': work['author'], 'title': work['title'],
                'dynasty': work['dynasty'], 'genre': work['genre'], 'line_id': row['id'],
                'work_id': row['work'], 'work_fingerprint': work['fingerprint'],
                'source_type': 'VERBATIM_CORPUS_LINE', 'source': sources[0]['url'], 'sources': sources,
                'context': {'previous': neighbors[idx - 1]['text'] if idx else None,
                            'next': neighbors[idx + 1]['text'] if idx + 1 < len(neighbors) else None,
                            'paragraph': paragraphs[row['paragraph']], 'paragraph_index': row['paragraph'],
                            'original_span': [row['start'], row['end']],
                            'metadata': json.loads(work['context'])}}

    def verify(self, record):
        row = self.db.execute('SELECT * FROM lines WHERE id=?', (record.get('line_id'),)).fetchone()
        if row is None or row['text'] != record.get('line') or row['work'] != record.get('work_id'):
            raise ValueError('逐句出处与索引原文不一致。')
        actual = self.record(row)
        for name in ('author', 'title', 'dynasty', 'genre', 'source_type'):
            if record.get(name) != actual[name]:
                raise ValueError('出处字段不一致：' + name)
        return actual


def resolve_form(form, variant=None):
    if form not in prosody.POEMS and form not in prosody.PATTERNS:
        names = [name for name in prosody.PATTERNS if name.split('/')[0] == form]
        if variant:
            names = [name for name in names if name == variant or name.split('/')[1] == variant]
        if not names:
            raise ValueError('未知体式或谱式。')
        # A short tune name without a variant is deliberately not silently resolved.
        if len(names) != 1:
            raise ValueError('此词牌有多个谱式，请指定 --variant 或使用完整体式名。')
        form = names[0]
        variant = form
    book, variants = prosody.layouts(form)
    if variant and variant not in variants:
        names = [name for name in variants if name.endswith('/' + variant)]
        if not names:
            raise ValueError('未知谱式：' + variant)
        variant = names[0]
    return form, book, ({variant: variants[variant]} if variant else variants)


def readings(char):
    return {book: [{'tone': r.tone, 'group': r.group, 'polarity': r.polarity}
                   for r in sorted(prosody.BOOKS[book].get(char, set()))]
            for book in ('平水韵', '词林正韵')}
