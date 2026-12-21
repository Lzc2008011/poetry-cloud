"""L3 Top-1 route gate for the Wenxin poetry skill.

The gate reads the unified 49-entry route index (41 entries from
``poetics/route-index.jsonl`` plus 8 from
``round4/studies/route-index-r4.jsonl``), scores a craft question against
titles and cues using character n-gram IDF plus exact-phrase matching
(inherited from ``compose-wenxin/scripts/retrieval.py``), and adds a curated
structural-bottleneck lexicon.  Queries are NFKC and traditional-to-simplified
normalized before scoring; card text is never rewritten.  A long verbatim run
shared with a card's own title/cue counts as direct paraphrase evidence even
when the whole phrase was reworded.

A card is injected only when the question both clears ``--min-score`` and
matches enough structural evidence; generic "write me a poem about X"
requests stay silent so the writer can work without context dilution.

Version 2 adds three layers on top of the same scoring core:

* **Task-mode pre-routing.**  Strict cento work (集句) is retrieval, not
  drafting: it returns ``gate="TOOL_REDIRECT"`` with
  ``redirect_tool="poetry-cloud/cli.py cento"`` before any card is scored.
  Pure metre/source verification with no writing intent returns
  ``gate="NO_CARD_NEEDED"`` with ``redirect_tool="form/check.py"``.  Every
  other request is ``task_mode="compose"`` and follows the normal gate.
* **Register guards.**  Cards that easily drag a modern, restrained draft
  into a louder classical register carry a one-line ``register_guard``
  (also copied onto the card when ``--include-card`` is used), with an extra
  restraint note when the request itself carries modern realistic signals.
* **Multi-signal bridges.**  A modern, concrete experience that paraphrases
  a structural knot without using its words (e.g. revisiting an old school
  and meeting an old object again) gets a bridge only when at least two
  independent signal groups co-occur; plain scenery requests stay silent.

Commands
--------
    python -X utf8 poetics/route_gate.py gate --query "..." [--top 1]
        [--min-score 6.0] [--include-card]
    python -X utf8 poetics/route_gate.py open --id P13
    python -X utf8 poetics/route_gate.py stats

Pure Python 3.10+ standard library.  Read-only with respect to all data
files; this module never rewrites the index or any card.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE_DIR = HERE.parent

if (HERE / "route-index.jsonl").exists() and (HERE / "route-index-r4.jsonl").exists():
    # Self-contained portable skill bundle layout (e.g. compose-wenxin/references/)
    INDEX_FILES = (
        HERE / "route-index.jsonl",
        HERE / "route-index-r4.jsonl",
    )
    CONTENT_FILES = {
        "technique-card": HERE / "technique-cards.jsonl",
        "book": HERE / "six-books.jsonl",
        "comparative": HERE / "comparative.jsonl",
        "close-pair": HERE / "close-pairs.jsonl",
        "pair-original": HERE / "pair-originals.jsonl",
        "close-pair-r4": HERE / "close-pairs-r4.jsonl",
    }
else:
    INDEX_FILES = (
        BASE_DIR / "poetics" / "route-index.jsonl",
        BASE_DIR / "round4" / "studies" / "route-index-r4.jsonl",
    )
    CONTENT_FILES = {
        "technique-card": BASE_DIR / "poetics" / "technique-cards.jsonl",
        "book": BASE_DIR / "poetics" / "six-books.jsonl",
        "comparative": BASE_DIR / "poetics" / "comparative.jsonl",
        "close-pair": BASE_DIR / "poetics" / "close-pairs.jsonl",
        "pair-original": BASE_DIR / "poetics" / "pair-originals.jsonl",
        "close-pair-r4": BASE_DIR / "round4" / "studies" / "close-pairs-r4.jsonl",
    }

DEFAULT_MIN_SCORE = 6.0
# One explicit structural term from the curated lexicon (颔联/颈联, 对写,
# 结句, 炼字, 翻案, 咏物, 过片, 日常器具 ...) carries at least 2.4, so this is
# the evidence floor for a single unambiguous bottleneck word.  Generic
# requests never reach it; incidental topic words stay at 1.0-2.2.
STRUCT_EVIDENCE_MIN = 2.4
CANDIDATE_LIMIT = 3

LEX_SCALE = 0.32
EXACT_SCALE = 0.35
STRUCT_EXACT_SCALE = 0.35
MAX_PHRASE_WEIGHT = 12

# A long shared substring between the question and a card's own title/cue is
# direct evidence that the writer is paraphrasing that exact bottleneck, even
# when no whole cue survives verbatim.  Six characters is already far above
# the accidental overlap of generic requests (measured max 2 on the silent
# suite), so it supplies structural evidence without leaking on "write me a
# poem about X" prompts.
STRUCT_DIRECT_MIN = 6
STRUCT_DIRECT_SCALE = 0.55
STRUCT_DIRECT_CAP = 12

WORDS = re.compile(r"[㐀-鿿]+|[a-z0-9]+", re.I)
PUNCT = re.compile(
    r"[\s，。！？、；：“”‘’（）《》〈〉【】…·—\-_,.!?;:'\"()\[\]{}<>/\\|~`@#$%^&*+=]+"
)

# Traditional -> simplified mapping for query compatibility only.  Card text
# is never rewritten.  The table covers common characters plus the poetry
# vocabulary that appears in titles and cues.
_T2S_PAIRS = (
    "詩诗詞词聯联態态寫写麼么樣样觀观遠远樓楼記记憶忆鄉乡聲声燈灯聽听"
    "覺觉過过長长調调詠咏蟬蝉議议論论說说煉炼動动結结開开關关閉闭靜静"
    "進进轉转換换頭头對对稱称舊旧處处難难誰谁問问間间兩两後后來来時时"
    "見见現现實实体體風风雲云綠绿紅红葉叶華华歲岁殘残歸归鳥鸟鳴鸣驚惊"
    "斷断續续鏡镜淚泪濕湿獨独雙双夢梦曉晓陽阳陰阴餘余韻韵嚴严滄沧隨随"
    "園园話话書书畫画劍剑馬马車车門门東东萬万與与為为這这裡里裏里個个"
    "們们臺台檯台颱台灣湾邊边變变讓让認认識识語语讀读講讲談谈請请謝謝"
    "贊赞賞赏質质點点線线練练織织給给經经歷历據据號号嗎吗歡欢樂乐愛爱"
    "戀恋憐怜懷怀憂忧滿满盡尽儘尽層层疊叠遞递遙遥遲迟遺遗選选擇择錯错"
    "誤误異异證证辭辞辯辩譯译釋释註注箋笺冊册頁页筆笔紙纸硯砚簫箫箏筝"
    "絃弦鐘钟鍾钟閣阁軒轩齋斋廬庐橋桥濤涛灘滩島岛嶼屿嶺岭巒峦澗涧總总"
    "辦办從从謎谜貼贴標标籤签該该還还偽伪偉伟傳传僅仅價价儀仪億亿儉俭"
    "兒儿黨党蘭兰養养獸兽內内岡冈冊册寫写軍军農农馮冯衝冲決决況况淨净"
    "準准灑洒為为烏乌無无煙烟煩烦爾尔牆墙獨独獲获環环畫画當当疊叠發发"
    "盡尽監监礙碍禮礼種种穀谷積积稱称穩稳窮穷競竞筆笔節节範范築筑簡简"
    "糧粮紀纪約约級级紙纸紛纷素素緊紧縣县總总繼继續续罰罚習习聊?聯联"
    "聳耸脅胁腦脑臉脸興兴舊旧莊庄華华葉叶蓋盖藍蓝藝艺處处號号蟲虫衝冲"
    "補补裝装見见觀观計计訂订認认討讨訓训記记講讲貝贝負负財财責责貴贵"
    "買买費费資资賓宾賜赐賞赏賢贤賣卖質质贊赞趕赶趨趋跡迹車车軌轨軍军"
    "軒轩較较載载輔辅輕轻輛辆輝辉輪轮輸输轉转辦办農农邊边過过道?達达"
    "違违遠远遞递適适選选還还郵邮鄉乡醫医釋释金金針针釣钓銀银鋪铺鋼钢"
    "錄录錢钱錯错鍛锻鎖锁鏡镜鐘钟鐵铁長长門门閉闭開开間间閒闲關关陽阳"
    "陰阴陳陈陸陆隊队階阶隨随險险隱隐雙双雜杂難难雲云電电需?靜静非?面?"
    "韓韩頁页頂顶項项順顺須须預预頭头題题顏颜願愿類类風风飛飞飯饭飲饮"
    "餘余馬马駕驾騎骑鬆松鬥斗魚鱼鳥鸟鳴鸣鵝鹅鷹鹰麥麦黃黄點点黨党鼓?龍龙"
)

_T2S_CHARS = "".join(_T2S_PAIRS.split())
TRAD_TO_SIMP: dict[int, str] = {}
for _offset in range(0, len(_T2S_CHARS) - 1, 2):
    _trad, _simp = _T2S_CHARS[_offset], _T2S_CHARS[_offset + 1]
    if _simp != "?" and _trad != _simp:
        TRAD_TO_SIMP[ord(_trad)] = _simp
del _T2S_CHARS, _offset, _trad, _simp


def normalize(text: str) -> str:
    """NFKC + traditional-to-simplified + casefold."""
    text = unicodedata.normalize("NFKC", str(text))
    return text.translate(TRAD_TO_SIMP).casefold()


def strip_punct(text: str) -> str:
    return PUNCT.sub("", text)


def grams(text: str) -> set[str]:
    """Character 2/3-grams for Chinese runs, whole tokens for ASCII."""
    features: set[str] = set()
    for word in WORDS.findall(text.casefold()):
        if word.isascii():
            features.add(word)
        else:
            for size in (2, 3):
                features.update(word[i:i + size] for i in range(len(word) - size + 1))
    return features


def longest_common_substring(source: str, target: str) -> tuple[int, str]:
    """Return (length, text) of the longest shared contiguous run.

    Used as direct structural evidence: a writer who paraphrases a card's own
    question keeps a long verbatim run even though the whole phrase no longer
    matches.  Implemented with two rolling rows, both strings are short.
    """
    if not source or not target:
        return 0, ""
    if len(source) < len(target):
        source, target = target, source
    previous = [0] * (len(target) + 1)
    best = 0
    best_end = 0
    for i, char in enumerate(source, 1):
        current = [0] * (len(target) + 1)
        for j, other in enumerate(target, 1):
            if char == other:
                length = previous[j - 1] + 1
                current[j] = length
                if length > best:
                    best = length
                    best_end = i
        previous = current
    return best, source[best_end - best:best_end]


# ---------------------------------------------------------------------------
# Structural bottleneck lexicon
# ---------------------------------------------------------------------------
# Each rule is (entry_id, weight, regex).  Weights are additive per entry.  A
# weight >= 2.4 marks an explicit structural bottleneck and clears the
# evidence floor on its own; softer topic words are 1.0-2.2 and need a second
# signal.  Generic "写一首咏物诗" still fails because the total score stays
# under DEFAULT_MIN_SCORE even when 咏物 alone clears the evidence floor.

CONCEPT_RULES: tuple[tuple[str, float, str], ...] = (
    # P01-P12: paired close readings
    ("P01", 2.4, r"同一个动作|动作重复|重复.*动作|第二次|再来一次"),
    ("P01", 1.2, r"变了意思|换义|复现|前后.*不同|说到一半"),
    ("P01", 1.0, r"手势|动作"),
    ("P02", 2.4, r"视点|视角|镜头|机位|拉近|推远"),
    ("P02", 1.4, r"远近|空间层次|视线|观察位置"),
    ("P02", 1.0, r"写景.*(层次|远近)|远景.*近景"),
    ("P03", 2.4, r"跨时|时间跳切|时间跨度|今昔|追忆|未来回看"),
    ("P03", 1.4, r"两个时候|多年后|从前.*现在|时间.*(压缩|折叠)"),
    ("P03", 1.2, r"重逢|旧地"),
    ("P04", 2.8, r"对写|借对方|从对面落笔|对面落笔|换位|悬想"),
    ("P04", 1.6, r"想念|怀人|思念|想家|缺席"),
    ("P04", 1.2, r"借.*眼睛|眼睛.*借|对方眼里|两地视角"),
    ("P04", 1.0, r"远处的人|远方的人"),
    ("P05", 2.4, r"声音远近|听觉|闻声|远声|声源|由远到近|听觉距离"),
    ("P05", 1.2, r"声音.*(远|近|方向)"),
    ("P05", 1.0, r"钟声|笛声|角声|鸟声"),
    ("P06", 2.4, r"直抒|直说|点题|情绪揭晓|何时说愁|先说愁|说破"),
    ("P06", 1.4, r"末句转折|起笔定调|情绪时机|先.*还是.*后"),
    ("P06", 1.2, r"情绪.*(时机|揭晓)"),
    ("P07", 2.4, r"连问|设问|问而不答|反复问|第二问"),
    ("P07", 1.4, r"问.*(答|停|推进)|最后一句.*回答"),
    ("P07", 1.2, r"乡愁|问月|问路"),
    ("P08", 2.4, r"重章|叠句|反复咏叹|重章微变|三段.*一样"),
    ("P08", 1.2, r"换几个字|动作越来越多|等待越来越久"),
    ("P09", 2.4, r"犹豫|选择未决|欲言又止|进退|决定.*(没|未)|写不出口"),
    ("P09", 1.2, r"借物.*(进退|犹豫)|封了又开|打开.*封"),
    ("P10", 3.0, r"送别.*(结尾|末句|结句|收尾|最后)|(结尾|末句|结句|收尾|最后).*送别"),
    ("P10", 1.0, r"送别"),
    ("P10", 1.4, r"亲口说|走下楼|明说.*含蓄|报平安"),
    ("P11", 2.4, r"葬花|落叶吟|仿.*歌行|仿写.*黛玉|咏落叶"),
    ("P11", 1.2, r"物我易位|仿作|舍取|借章法"),
    ("P12", 2.4, r"集句|借句|拼接|集古人|集来一句"),
    ("P12", 1.4, r"人称.*(接|换)|同一个我|时空错位"),
    # P13-P20: round 4 structural studies
    ("P13", 2.2, r"律诗|五律|七律|排律"),
    ("P13", 2.6, r"中间两联|中二联|中两联|颔联|颈联|第二联|第三联"),
    ("P13", 1.6, r"静态|平行|并列|堆景|重复写景|呆板|板滞|僵硬"),
    ("P13", 1.0, r"写景"),
    ("P13", 1.2, r"推进|动起来|流转|跳转"),
    ("P13", 1.2, r"对仗"),
    ("P14", 2.4, r"咏物"),
    ("P14", 2.4, r"谜语|打谜|猜谜|贴标签|标签|寓意"),
    ("P14", 1.6, r"托物言志|物我|物性|人格"),
    ("P14", 1.0, r"避免|不像"),
    ("P15", 2.4, r"议论入诗|以议论|直抒议论|发议论"),
    ("P15", 1.2, r"议论"),
    ("P15", 2.4, r"说教|空洞|理趣|以理|哲理"),
    ("P15", 1.4, r"咏史|怀古|史论|劝勉"),
    ("P15", 1.0, r"判断.*(景|事)|理.*景"),
    ("P16", 1.4, r"日常|寻常|生活细节|琐事"),
    ("P16", 1.4, r"器具|物件|用品|生活动作"),
    ("P16", 2.0, r"流水账|现代物件|现代生活|日常.*深情"),
    ("P16", 1.2, r"深情|承得住|见深情"),
    ("P16", 1.0, r"细微|小事"),
    ("P17", 2.4, r"炼字|炼一个|炼动词|炼句"),
    ("P17", 2.4, r"反常|反常规|出新|活用|奇字"),
    ("P17", 1.6, r"动词"),
    ("P17", 2.0, r"生硬|造作|别扭|不自然"),
    ("P18", 2.6, r"长调|慢词"),
    ("P18", 3.0, r"过片|换头|过变"),
    ("P18", 1.4, r"上下片|上片|下片|上下阕|两片"),
    ("P18", 1.6, r"由景入情|景入情|转入人事|从上片.*(转|入)"),
    ("P19", 2.4, r"翻案|反案|反写|反其意|反过来|反弹"),
    ("P19", 1.6, r"悲秋|伤春|常规|成见|旧意"),
    ("P19", 1.6, r"达观|强作|硬翻|故作"),
    ("P19", 1.0, r"立意"),
    ("P20", 2.4, r"结句|结尾|末句|尾联|收尾|煞尾"),
    ("P20", 2.0, r"宕开|推开|放开|远景|远神|以景结情"),
    ("P20", 2.0, r"微物|收紧|收束|收回到|眼前物|眼前景|细微"),
    ("P20", 1.0, r"余韵|余味|留白"),
    # wx-tech-*: 13 technique cards
    ("wx-tech-sense-to-verb", 2.2, r"细节太多|一景一动|动作带出|从外物到情绪|保留哪一个|眼前细节"),
    ("wx-tech-sense-to-verb", 1.2, r"细节.*(选|留|删)|空泛"),
    ("wx-tech-verb-relations", 2.4, r"动词不准|谁对谁|动作搭配|只改一字|炼字.*关系|观察角度"),
    ("wx-tech-verb-relations", 1.2, r"方向|看得见|一字"),
    ("wx-tech-shift-viewpoint", 2.6, r"对写|换视点|换个视点|对方眼里|从对面|借.*眼睛|眼睛.*借|两地视角"),
    ("wx-tech-shift-viewpoint", 1.2, r"视点|视角"),
    ("wx-tech-pivot-in-tune", 2.4, r"过片|换头"),
    ("wx-tech-pivot-in-tune", 2.4, r"上下片|上片|下片"),
    ("wx-tech-pivot-in-tune", 1.2, r"转场|换景|衔接|承接"),
    ("wx-tech-song-line-shapes", 2.4, r"歌行|长短句|呼告|声音层次"),
    ("wx-tech-song-line-shapes", 1.2, r"呼吸|气势|转折"),
    ("wx-tech-short-lyric-dialogue", 2.4, r"小令|极短.*对话|问答|回答错位|对话.*反差"),
    ("wx-tech-short-lyric-dialogue", 1.2, r"误解|一人不知"),
    ("wx-tech-long-lyric-layering", 2.4, r"长调.*(时间|今昔)|慢词.*(复述|时间)|三段时间|情绪轮番|今昔.*来日"),
    ("wx-tech-long-lyric-layering", 1.2, r"时间层次|回忆"),
    ("wx-tech-allusion-reversal", 2.4, r"用典|仿典|翻案|借结构"),
    ("wx-tech-allusion-reversal", 1.2, r"典故|熟典|今事"),
    ("wx-tech-separate-preface-body", 2.4, r"小序|典源|异说|溯源|后人解释"),
    ("wx-tech-separate-preface-body", 1.2, r"正文.*(序|典源)|版本.*(典|序)"),
    ("wx-tech-open-ending", 2.2, r"结尾|末句|结句|留白|不说破"),
    ("wx-tech-open-ending", 2.0, r"结尾.*(怎么|如何|该|要不要)|(怎么|如何|该).*结尾"),
    ("wx-tech-open-ending", 1.2, r"余味|空一拍|停住"),
    ("wx-tech-shared-moon", 2.2, r"同一意象|一物多义|共同看见|同一轮月|常见意象"),
    ("wx-tech-shared-moon", 1.0, r"月亮|月光|月.*(意象|功能)"),
    ("wx-tech-variant-as-evidence", 2.4, r"异文|一作|通行本|底本|抄错|核源"),
    ("wx-tech-variant-as-evidence", 1.2, r"版本|录文|早本"),
    ("wx-tech-punctuation", 2.4, r"断句|句读|标点"),
    ("wx-tech-punctuation", 1.2, r"话是谁说|收件人|歧义"),
    # wx-book-*: six book lessons
    ("wx-book-wenxin", 2.0, r"感物|触景|物色|感官次序"),
    ("wx-book-wenxin", 1.0, r"外物.*(变化|句子)"),
    ("wx-book-shipin", 2.0, r"直寻|不用典|眼前物|具体物件"),
    ("wx-book-shipin", 1.0, r"熟典.*(救|眼前)"),
    ("wx-book-canglang", 2.0, r"意在言外|言外之意|余响|余味"),
    ("wx-book-canglang", 1.0, r"结尾.*(意思|听见)"),
    ("wx-book-suiyuan", 2.0, r"气口|语气|格律|拗口"),
    ("wx-book-suiyuan", 1.0, r"情势"),
    ("wx-book-oubei", 2.0, r"议论|托物言志"),
    ("wx-book-oubei", 1.4, r"判断的后果|承担的后果|称赞一物"),
    ("wx-book-renjian", 2.0, r"炼字|换个动词|风和影|让静物动起来"),
    ("wx-book-renjian", 1.0, r"境界|动词"),
    # wx-compare-*: ten comparative studies (topic-level weights on purpose)
    ("wx-compare-01", 1.8, r"鸟鸣|春鸟|鸟声|听见.*鸟"),
    ("wx-compare-02", 1.8, r"一轮月|共看|同照|同一时刻|月.*远方|共赏"),
    ("wx-compare-03", 1.8, r"小火|火炉|火壚|残炬|寒灯|门内门外"),
    ("wx-compare-04", 1.8, r"夜雨|行雨|雨声.*(前行|等|盼)|雨.*等待"),
    ("wx-compare-05", 1.8, r"旧地|物是人非|重到|重访|旧物如故"),
    ("wx-compare-06", 1.8, r"借问|问路|问乡|同乡|连问"),
    ("wx-compare-07", 1.8, r"梦里|梦醒|醒与梦|虚实|梦.*到达"),
    ("wx-compare-08", 1.8, r"声音.*断|余音|忽然安静|听不到|远声"),
    ("wx-compare-09", 1.8, r"隔帘|掩扉|关门|屋内屋外|遮住视线|帘下"),
    ("wx-compare-10", 1.8, r"水隔|对岸|隔水|船岸|两岸|无法抵达"),
)

_COMPILED_RULES = tuple(
    (entry_id, weight, re.compile(pattern)) for entry_id, weight, pattern in CONCEPT_RULES
)


# ---------------------------------------------------------------------------
# v2 layer 1: task-mode pre-routing
# ---------------------------------------------------------------------------
# Strict cento (集句) requests are a retrieval job: every line must be a
# verbatim line from the corpus, so the craft-card gate would only distract.
# The patterns keep "集来一句" (a genuine craft question about P12) out, since
# they require the retrieval-and-splice vocabulary rather than the bare verb.
CENTO_PATTERNS: tuple[str, ...] = (
    r"集句",
    r"逐字集(自|成|句|取|来)?",
    r"[集录][句子]{0,2}自[^。；\n]{0,18}(语料库|原句|唐宋|全唐诗|全宋诗|古籍)",
    r"原句集",
    r"锁定[^。；\n]{0,10}原句",
    r"逐字使用[^。；\n]{0,15}原句",
    r"集古人(诗句|成|为)?",
)

# Verification-only requests: an explicit checking verb aimed at metre, rhyme,
# source or edition, and no writing/revising intent anywhere in the question.
VERIFY_PATTERNS: tuple[str, ...] = (
    r"(查|找|核|验证|校验|检查|确认|校对|对一下)[^。；\n]{0,8}"
    r"(格律|平仄|韵部|韵脚|押韵|出韵|出处|来源|作者|版本|异文|文字)",
    r"(格律|平仄|韵部|韵脚|押韵|出韵|出处|来源)"
    r"[^。；\n]{0,8}(是否|对不对|合不合|有没有|有无|正误|错了|对吗|正确)",
    r"只(查|核对|验证|校验|校对|想知道)|仅(查|核对|验证|校验)",
)

CREATION_INTENT_RE = re.compile(
    r"写|填|改|炼|润色|创作|拟|赋|作一首|作诗|写诗|续写|仿写|步韵|和诗"
)

CENTO_TOOL = "poetry-cloud/cli.py cento"
VERIFY_TOOL = "form/check.py"


def _task_mode(query: str) -> tuple[str, str | None]:
    """Classify the request before scoring: (task_mode, redirect_tool)."""
    if any(re.search(pattern, query) for pattern in CENTO_PATTERNS):
        return "cento", CENTO_TOOL
    if not CREATION_INTENT_RE.search(query) and any(
        re.search(pattern, query) for pattern in VERIFY_PATTERNS
    ):
        return "verify_only", VERIFY_TOOL
    return "compose", None


# ---------------------------------------------------------------------------
# v2 layer 2: register guards
# ---------------------------------------------------------------------------
# One transparent sentence per high-risk card.  It never replaces the card:
# it tells the writer which part of the technique to borrow and which
# register drift to refuse.
REGISTER_GUARDS: dict[str, str] = {
    "wx-tech-song-line-shapes": (
        "只借换韵与长短句切分情绪转折；若为克制写实或现代日常叙事，"
        "切忌套用李白式豪放虚张词（大荒/天穹/沧海/万古一类）。"
    ),
    "P13": (
        "只借中二联的动静、虚实推进来破板滞，切忌为求工对堆砌与本题无关的古典套景。"
    ),
    "P03": (
        "只借时间跳切把今昔压进一首短诗，切忌直接抒情或堆砌怀念旧地的熟词。"
    ),
    "P14": (
        "只借咏物从物性到人格的一路，切忌写成谜语式贴标签或强行拔高寓意。"
    ),
    "P15": (
        "只借议论点亮筋骨，切忌说教口号或脱离具体情境的空洞哲理。"
    ),
    "P16": (
        "只借日常器具与生活动作承载深情，切忌流水账罗列或把现代物件硬译成假古词。"
    ),
    "P17": (
        "只借一处反常动词出新，切忌为奇而奇、生造读者读不懂的怪字。"
    ),
    "P18": (
        "只借过片完成由景入情或时空切换，切忌上下片各说各话或强塞豪放套语。"
    ),
    "P19": (
        "只借翻案反写旧意，切忌为反而反、故作旷达或说理压过情景。"
    ),
    "P20": (
        "只借结句宕开或收束微物，切忌空喊余韵、以玄虚冒充含蓄。"
    ),
    "P11": (
        "只借歌行章法让落叶自己走完命运，切忌照搬《葬花吟》腔调与现成意象。"
    ),
    "wx-compare-05": (
        "只借旧地与旧物相认贯通今昔，切忌直接搬用物是人非等熟语或堆砌怀旧辞藻。"
    ),
    "wx-tech-pivot-in-tune": (
        "只借过片或换头做情绪与时空的转身，切忌上下片重复同一层意思。"
    ),
    "wx-tech-allusion-reversal": (
        "只借熟典的结构翻出今事，切忌掉书袋或让典故压过当下经验。"
    ),
    "wx-tech-open-ending": (
        "只借留白让读者自己听见余味，切忌故作玄虚或把话说尽。"
    ),
}

# A query carrying these signals is a modern, realistic, restrained scene;
# the guard then adds one matching restraint reminder.
MODERN_CONTEXT_RE = re.compile(
    r"真实情境|现代|写实|克制|日常|医院|病房|地铁|菜市|菜市场|高铁|火车|"
    r"骑车|自行车|公交车|超市|手机|外卖|快递|工位|办公室|寝室|阳台|教室|"
    r"母校|输液|摊贩|渔船|港口|码头|海边"
)

MODERN_RESTRAINT_NOTE = (
    "本请求含现代写实/克制情境：只取该技法作结构支架，语言须贴合当下的具体经验，"
    "不得搬用豪放夸张的古典套语，也不得添加事实之外的壮景。"
)


def _register_guard_for(entry_id: str, query: str) -> str | None:
    """Return the guard sentence for one triggered card, if it has one."""
    guard = REGISTER_GUARDS.get(entry_id)
    if not guard:
        return None
    if MODERN_CONTEXT_RE.search(query):
        return f"{guard}{MODERN_RESTRAINT_NOTE}"
    return guard


# ---------------------------------------------------------------------------
# v2 layer 3: multi-signal bridge
# ---------------------------------------------------------------------------
# A bridge fires only when *every* required signal group matches.  Each group
# is a set of alternatives; one hit per group is required, so a single generic
# word can never add score.  The bridge then feeds a short cue phrase through
# the same curated lexicon, which keeps the added weight explainable.
BRIDGE_RULES: tuple[dict, ...] = (
    {
        "name": "revisit-old-place",
        "requires": (
            r"重回|重到|重返|重访|母校|旧楼|旧校|故地|旧地|老屋|故园",
            r"旧物|板擦|旧器具|旧教具|相认|当年|今昔|物是人非|旧照片|旧课|旧桌椅",
        ),
        "cues": "重访 旧物如故 重逢旧地",
    },
    {
        "name": "modern-daily-structural",
        "requires": (
            r"医院|病房|地铁|菜市|菜市场|超市|公交|高铁|火车|骑车|自行车|"
            r"手机|外卖|快递|工位|办公室|寝室|输液|摊贩|渔船|码头|日常动作",
            r"深情|克制|反差|落差|心酸|温情|悲喜|不动声色|不煽情|生活细节",
            r"颔联|颈联|中二联|过片|换头|上下片|结构|节奏|推进|转折|贯通|层次|承得住",
        ),
        "cues": "生活细节 器具 深情",
    },
)

_COMPILED_BRIDGES = tuple(
    (
        rule["name"],
        tuple(re.compile(pattern) for pattern in rule["requires"]),
        rule["cues"],
    )
    for rule in BRIDGE_RULES
)


def _bridge_hits(query: str) -> tuple[dict[str, float], list[dict]]:
    """Return (per-entry bridge bonus, transparent records) for one query."""
    scores: dict[str, float] = defaultdict(float)
    records: list[dict] = []
    for name, patterns, cues in _COMPILED_BRIDGES:
        signals = []
        for pattern in patterns:
            match = pattern.search(query)
            if not match:
                break
            signals.append(match.group(0))
        else:
            bonus, _hits = _concept_hits(cues)
            bonus = {entry_id: weight for entry_id, weight in bonus.items() if weight}
            if not bonus:
                continue
            for entry_id, weight in bonus.items():
                scores[entry_id] += weight
            records.append(
                {
                    "rule": name,
                    "signals": signals,
                    "cues": cues,
                    "targets": dict(sorted(bonus.items())),
                }
            )
    return dict(scores), records


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _load_jsonl(path_text: str) -> tuple[dict, ...]:
    path = Path(path_text)
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return tuple(rows)


@lru_cache(maxsize=None)
def load_index() -> tuple[dict, ...]:
    """Load and validate the unified route index."""
    entries: list[dict] = []
    for path in INDEX_FILES:
        entries.extend(_load_jsonl(str(path)))
    ids = [entry["id"] for entry in entries]
    if len(ids) != len(set(ids)):
        duplicates = sorted(item for item, count in Counter(ids).items() if count > 1)
        raise ValueError(f"duplicate route-index ids: {duplicates}")
    return tuple(entries)


@lru_cache(maxsize=None)
def _index_by_id() -> dict[str, dict]:
    return {entry["id"]: entry for entry in load_index()}


@lru_cache(maxsize=None)
def _content_by_kind(kind: str) -> dict[str, dict]:
    return {record["id"]: record for record in _load_jsonl(str(CONTENT_FILES[kind]))}


def entry_kind(entry_id: str) -> str:
    if entry_id.startswith("wx-tech-"):
        return "technique-card"
    if entry_id.startswith("wx-book-"):
        return "book"
    if entry_id.startswith("wx-compare-"):
        return "comparative"
    match = re.fullmatch(r"P(\d{2})", entry_id)
    if match:
        return "close-pair-r4" if int(match.group(1)) >= 13 else "close-pair"
    raise KeyError(f"unknown route id: {entry_id}")


def _enrich_close_pair(record: dict) -> dict:
    """Attach full pair-original records to P01-P12 works when available."""
    originals = _content_by_kind("pair-original")
    works = []
    for work in record.get("works", []):
        enriched = dict(work)
        original = originals.get(work.get("work_id", ""))
        if original:
            enriched["original"] = original
        works.append(enriched)
    return dict(record, works=works)


def _record_for(entry_id: str, kind: str) -> dict:
    record = _content_by_kind(kind).get(entry_id)
    if record is None:
        raise KeyError(f"no content record for route id: {entry_id}")
    if kind == "close-pair":
        record = _enrich_close_pair(record)
    return record


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _corpus() -> tuple[tuple[dict, tuple[str, ...], frozenset[str]], ...]:
    """Per-entry normalized phrases and vocabulary, plus document frequency."""
    documents = []
    for entry in load_index():
        phrases = [entry.get("title", ""), *entry.get("cues", [])]
        keys = tuple(normalize(phrase) for phrase in phrases if phrase)
        vocabulary: set[str] = set()
        for key in keys:
            vocabulary |= grams(key)
        documents.append((entry, keys, frozenset(vocabulary)))
    return tuple(documents)


@lru_cache(maxsize=None)
def _document_frequency() -> Counter:
    frequency: Counter = Counter()
    for _entry, _keys, vocabulary in _corpus():
        frequency.update(vocabulary)
    return frequency


def _idf(frequency: Counter, total: int, gram: str) -> float:
    return math.log((total + 1) / (frequency[gram] + 0.5))


def _concept_hits(query: str) -> tuple[dict[str, float], dict[str, list[str]]]:
    scores: dict[str, float] = defaultdict(float)
    hits: dict[str, list[str]] = defaultdict(list)
    for entry_id, weight, pattern in _COMPILED_RULES:
        match = pattern.search(query)
        if match:
            scores[entry_id] += weight
            hits[entry_id].append(match.group(0))
    return scores, hits


def _score_all(
    query: str,
    bridge_scores: dict[str, float] | None = None,
) -> list[dict]:
    """Score every index entry; always return all rows sorted by score.

    ``bridge_scores`` carries the multi-signal bridge bonus computed by
    :func:`_bridge_hits`; it is added to the curated concept score so it flows
    into both the total score and the structural-evidence floor.
    """
    normalized = normalize(query)
    query_key = strip_punct(normalized)
    query_grams = grams(normalized)
    documents = _corpus()
    frequency = _document_frequency()
    total = len(documents)
    concept_scores, concept_hits = _concept_hits(normalized)
    bridge_scores = bridge_scores or {}
    for entry_id, weight in bridge_scores.items():
        concept_scores[entry_id] += weight

    rows = []
    for entry, phrase_keys, vocabulary in documents:
        overlap = query_grams & vocabulary
        lexical = LEX_SCALE * sum(
            _idf(frequency, total, gram) for gram in sorted(overlap)
        )

        exact = [
            key for key in phrase_keys
            if len(key) >= 2 and strip_punct(key) in query_key
        ]
        exact_score = EXACT_SCALE * sum(
            min(len(strip_punct(key)), MAX_PHRASE_WEIGHT) for key in exact
        )
        struct_exact = STRUCT_EXACT_SCALE * sum(
            min(len(strip_punct(key)), MAX_PHRASE_WEIGHT)
            for key in exact
            if len(strip_punct(key)) >= 3
        )

        # Direct paraphrase evidence: the writer kept a long verbatim run from
        # this card's own title/cue even though the whole phrase changed.
        direct_length = 0
        direct_text = ""
        for key in phrase_keys:
            stripped = strip_punct(key)
            if len(stripped) < STRUCT_DIRECT_MIN:
                continue
            length, text = longest_common_substring(query_key, stripped)
            if length > direct_length:
                direct_length, direct_text = length, text
        direct_score = (
            STRUCT_DIRECT_SCALE * min(direct_length, STRUCT_DIRECT_CAP)
            if direct_length >= STRUCT_DIRECT_MIN
            else 0.0
        )

        concept = concept_scores.get(entry["id"], 0.0)
        score = round(concept + exact_score + lexical, 2)
        struct_evidence = round(concept + struct_exact + direct_score, 2)

        matched = sorted(
            [strip_punct(key) for key in exact] or overlap,
            key=lambda value: (-len(value), value),
        )[:8]

        rows.append(
            {
                "id": entry["id"],
                "title": entry.get("title", ""),
                "kind": entry_kind(entry["id"]),
                "score": score,
                "struct_evidence": struct_evidence,
                "direct_match": direct_text if direct_length >= STRUCT_DIRECT_MIN else "",
                "concept_hits": sorted(set(concept_hits.get(entry["id"], []))),
                "bridged_weight": round(bridge_scores.get(entry["id"], 0.0), 2),
                "matched": matched,
            }
        )
    return sorted(rows, key=lambda row: (-row["score"], row["id"]))


def gate(
    query: str,
    top: int = 1,
    min_score: float = DEFAULT_MIN_SCORE,
    include_card: bool = False,
) -> dict:
    """Return the gate decision for one craft question.

    Task-mode routing runs first: strict cento work redirects to the corpus
    tool, verification-only work redirects to the metre checker, and only a
    genuine composition/revision request is scored against the card index.
    """
    top = max(1, int(top))
    normalized = normalize(query)
    task_mode, redirect_tool = _task_mode(normalized)

    if task_mode == "cento":
        # Every line must be a verbatim corpus line: retrieval tool, no card.
        return {
            "query": query,
            "gate": "TOOL_REDIRECT",
            "task_mode": task_mode,
            "redirect_tool": redirect_tool,
            "min_score": min_score,
            "struct_evidence_min": STRUCT_EVIDENCE_MIN,
            "top_score": 0.0,
            "selected": [],
            "candidates": [],
            "register_guard": None,
            "bridged_cues": [],
            "card": None,
        }

    if task_mode == "verify_only":
        return {
            "query": query,
            "gate": "NO_CARD_NEEDED",
            "task_mode": task_mode,
            "redirect_tool": redirect_tool,
            "min_score": min_score,
            "struct_evidence_min": STRUCT_EVIDENCE_MIN,
            "top_score": 0.0,
            "selected": [],
            "candidates": [],
            "register_guard": None,
            "bridged_cues": [],
        }

    bridge_scores, bridge_records = _bridge_hits(normalized)
    rows = _score_all(query, bridge_scores=bridge_scores)
    top_score = rows[0]["score"] if rows else 0.0

    passing = [
        row
        for row in rows
        if row["score"] >= min_score and row["struct_evidence"] >= STRUCT_EVIDENCE_MIN
    ]
    selected_rows = passing[:top]
    triggered = bool(selected_rows)

    candidates = []
    for row in rows[:CANDIDATE_LIMIT]:
        if row["score"] <= 0:
            continue
        candidate = dict(row)
        candidate["threshold_met"] = (
            row["score"] >= min_score
            and row["struct_evidence"] >= STRUCT_EVIDENCE_MIN
        )
        candidates.append(candidate)

    guard = (
        _register_guard_for(selected_rows[0]["id"], normalized)
        if triggered
        else None
    )

    result = {
        "query": query,
        "gate": "CARD_TRIGGERED" if triggered else "NO_CARD_NEEDED",
        "task_mode": "compose",
        "redirect_tool": None,
        "min_score": min_score,
        "struct_evidence_min": STRUCT_EVIDENCE_MIN,
        "top_score": top_score,
        "selected": [
            {
                "id": row["id"],
                "title": row["title"],
                "kind": row["kind"],
                "score": row["score"],
                "struct_evidence": row["struct_evidence"],
                "direct_match": row.get("direct_match", ""),
                "bridged_weight": row.get("bridged_weight", 0.0),
                "matched": row["matched"],
                "concept_hits": row["concept_hits"],
            }
            for row in selected_rows
        ],
        "candidates": candidates,
        "register_guard": guard,
        "bridged_cues": bridge_records,
    }
    if triggered and include_card:
        winner = selected_rows[0]
        entry = _index_by_id()[winner["id"]]
        record = _record_for(winner["id"], winner["kind"])
        card = build_card(entry, winner["kind"], record)
        if guard:
            card["register_guard"] = guard
        result["card"] = card
    return result


# ---------------------------------------------------------------------------
# Card opening
# ---------------------------------------------------------------------------
def _quotation(author: str | None, title: str | None, quote: str | None, **extra) -> dict:
    item = {"author": author, "title": title, "quote": quote}
    item.update({key: value for key, value in extra.items() if value})
    return item


def build_card(entry: dict, kind: str, record: dict) -> dict:
    """Compress one content record into key points plus original quotations."""
    card = {
        "id": entry["id"],
        "title": entry.get("title", record.get("title", "")),
        "kind": kind,
        "cues": list(entry.get("cues", [])),
        "key_points": [],
        "readings": [],
        "quotations": [],
        "sources": [],
    }

    if kind == "technique-card":
        card["question"] = record.get("question")
        card["topic"] = record.get("topic")
        card["key_points"] = [
            f"问题：{record.get('question', '')}",
            f"证据：{record.get('evidence', '')}",
            *[f"操作{i + 1}：{op}" for i, op in enumerate(record.get("operations", []))],
            f"反例：{record.get('counterexample', '')}",
            f"边界：{record.get('boundary', '')}",
        ]
        card["sources"] = [
            {"label": source.get("label"), "url": source.get("url")}
            for source in record.get("sources", [])
        ]

    elif kind == "book":
        card["key_points"] = [
            f"书：{record.get('book', '')}（{record.get('author', '')}，{record.get('period', '')}）",
            f"定位：{record.get('location', '')}",
            f"原文：{record.get('quotation', '')}",
            f"读法：{record.get('reading', '')}",
            f"所系作品：{record.get('work', '')}",
            f"作品细读：{record.get('workCloseReading', '')}",
            f"改写操作：{record.get('revisionOperation', '')}",
            f"边界：{record.get('boundary', '')}",
        ]
        card["quotations"] = [
            _quotation(record.get("author"), record.get("book"), record.get("quotation"))
        ]
        card["sources"] = [
            {"label": source.get("label"), "url": source.get("url")}
            for source in record.get("sources", [])
        ]

    elif kind == "comparative":
        card["question"] = record.get("question")
        card["key_points"] = [
            f"比较：{record.get('comparison', '')}",
            f"反例：{record.get('counterexample', '')}",
            f"改写：{record.get('revision', '')}",
            f"边界：{record.get('boundary', '')}",
        ]
        for work in record.get("works", []):
            quotes = work.get("quotes") or ([work.get("quote")] if work.get("quote") else [])
            card["readings"].append(
                {
                    "author": work.get("author"),
                    "title": work.get("title"),
                    "reading": work.get("reading"),
                    "quotes": quotes,
                }
            )
            card["quotations"].append(
                _quotation(work.get("author"), work.get("title"), "\n".join(quotes))
            )
        if record.get("parallel"):
            card["sources"].append(record["parallel"])

    else:  # close-pair / close-pair-r4
        card["key_points"] = [
            f"选法：{record.get('choice', '')}",
            f"迁移：{record.get('transfer', '')}",
            f"陷阱：{record.get('trap', '')}",
        ]
        for work in record.get("works", []):
            card["readings"].append(
                {
                    "work_id": work.get("work_id"),
                    "author": work.get("author"),
                    "title": work.get("title"),
                    "reading": work.get("reading"),
                    "experiment": work.get("experiment"),
                }
            )
            card["quotations"].append(
                _quotation(
                    work.get("author"),
                    work.get("title"),
                    work.get("quote"),
                    source=work.get("source"),
                )
            )
    return card


def open_entry(entry_id: str) -> dict:
    """Open one route entry with its real card content."""
    entry = _index_by_id().get(entry_id)
    if entry is None:
        raise KeyError(f"unknown route id: {entry_id}")
    kind = entry_kind(entry_id)
    record = _record_for(entry_id, kind)
    return {
        "id": entry_id,
        "title": entry.get("title", ""),
        "kind": kind,
        "index": entry,
        "content": record,
        "card": build_card(entry, kind, record),
    }


def stats() -> dict:
    """Summarize the unified index and its backing content files."""
    entries = load_index()
    by_kind = Counter(entry_kind(entry["id"]) for entry in entries)
    index_files = {
        str(path.relative_to(BASE_DIR)).replace("\\", "/"): len(_load_jsonl(str(path)))
        for path in INDEX_FILES
    }
    content_records = {
        kind: len(_load_jsonl(str(path)))
        for kind, path in CONTENT_FILES.items()
    }
    return {
        "index_total": len(entries),
        "unique_ids": len({entry["id"] for entry in entries}),
        "by_kind": dict(sorted(by_kind.items())),
        "index_files": index_files,
        "content_records": dict(sorted(content_records.items())),
        "default_min_score": DEFAULT_MIN_SCORE,
        "struct_evidence_min": STRUCT_EVIDENCE_MIN,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_json(payload: dict) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    sys.stdout.write(text + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="route_gate",
        description="L3 Top-1 craft-card gate for Wenxin poetry writing.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    gate_parser = subparsers.add_parser("gate", help="score a craft question")
    gate_parser.add_argument("--query", required=True, help="composition question or request")
    gate_parser.add_argument("--top", type=int, default=1, help="maximum selected cards (default 1)")
    gate_parser.add_argument(
        "--min-score",
        type=float,
        default=DEFAULT_MIN_SCORE,
        help=f"score threshold (default {DEFAULT_MIN_SCORE})",
    )
    gate_parser.add_argument(
        "--include-card",
        action="store_true",
        help="attach the full compressed card for the Top-1 hit",
    )

    open_parser = subparsers.add_parser("open", help="open one route entry by id")
    open_parser.add_argument("--id", required=True, help="route id, e.g. P13")

    subparsers.add_parser("stats", help="show index statistics")

    args = parser.parse_args(argv)

    if args.command == "gate":
        _print_json(
            gate(
                args.query,
                top=args.top,
                min_score=args.min_score,
                include_card=args.include_card,
            )
        )
        return 0

    if args.command == "open":
        try:
            payload = open_entry(args.id)
        except KeyError as error:
            sys.stderr.write(json.dumps({"error": str(error)}, ensure_ascii=False) + "\n")
            return 2
        _print_json(payload)
        return 0

    _print_json(stats())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
