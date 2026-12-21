"""Bounded, source-preserving multiobjective cento search (standard library only)."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
from time import perf_counter

from common import Corpus, cue_value, imagery, parse_cues, prosody, resolve_form, title_key


# Lightweight contradiction hints, deliberately conservative. These are not
# literary judgments: an attested line may itself juxtapose two seasons, and a
# cross-line contradiction is what this filter tries to avoid. Cues or locked
# lines that explicitly supply both sides exempt the pair.
SEASON_GROUPS = {
    '春': ('春', '桃', '桃李', '杏', '梨', '燕', '鶯', '莺', '杜鵑', '杜鹃', '芳菲'),
    '夏': ('夏', '荷', '蓮', '莲', '蟬', '蝉', '榴', '藕'),
    '秋': ('秋', '菊', '桂', '楓', '枫', '茱萸', '重陽', '重阳'),
    '冬': ('冬', '雪', '冰', '霜', '臘', '腊'),
}
SEASON_CONFLICTS = (('春', '冬'), ('夏', '冬'))
TIME_GROUPS = {
    '晝': ('朝', '晨', '曉', '晓', '晝', '昼', '旭', '平明', '天明', '日出', '清晨', '早晨'),
    '夜': ('夜', '宵', '更漏', '漏盡', '漏尽', '漏聲', '漏声', '銅漏', '铜漏', '玉漏',
           '夜半', '三更', '五更', '殘更', '残更', '深更', '寒更'),
}
TIME_CONFLICTS = (('晝', '夜'),)
# Occurrences inside these compounds are not season/time markers.
MASKED_TERMS = (
    '南朝', '六朝', '前朝', '本朝', '朝廷', '朝野', '王朝', '皇朝', '國朝', '国朝',
    '當朝', '当朝', '朝士', '朝臣', '朝政', '朝中', '朝堂', '朝市',
    '燕山', '燕然', '燕京', '燕臺', '燕台',
    '不曉', '不晓', '知曉', '知晓', '曉得', '晓得',
)


# ---------------------------------------------------------------------------
# v0.4 semantic-coherence layer
#
# The curated lexicon (round4/mining/imagery_lexicon.json, 14 categories and
# 537 concepts) is read-only and never rewrites an attested line. Its aliases
# are mostly two-character concepts, so a supplement of everyday imagery
# characters makes ordinary corpus lines (寒泉, 秋山, 孤舟) legible to the same
# 14 categories. Scene domains then group diagnostic terms into a theme core
# (山林/泉石/秋令/夜月/獨行 ...) and into scenes that may contradict it
# (水鄉荷塘/宮廷宴樂/邊塞烽火 ...). Everything here is an editorial heuristic
# for cross-line collage, not a semantic verdict on a single attested line.
LEXICON_PATH = (Path(__file__).resolve().parent.parent
                / 'round4' / 'mining' / 'imagery_lexicon.json')
LEXICON_CATEGORIES = (
    '天文天象', '时令节候', '地理山水', '水体舟楫', '植物草木', '动物禽虫',
    '建筑居处', '器物用具', '衣饰饮食', '人体感官', '声响音乐', '色彩光影',
    '人物称谓', '人事动作与心绪',
)
SUPPLEMENT_TERMS = {
    '天文天象': tuple('日月星辰雲云霞風风霜露雷虹霧雾晴陰阴陽阳雨煙烟嵐岚'),
    '时令节候': tuple('春夏秋冬朝暮晨昏夕夜宵曉晓寒暖暑涼凉歲岁年節节候臘腊伏'),
    '地理山水': tuple('山峰嶺岭巖岩谷壑丘岫崖洞窟原野沙漠洲岸城村郊徑径路關关塞峽峡陂隴陇'),
    '水体舟楫': tuple('江河湖海水溪泉澗涧潭瀑波浪濤涛潮汐池沼塘浦汀渚渡津舟船帆棹槳桨舫桅瀾澜'),
    '植物草木': tuple('花草樹树柳楊杨松柏竹梅蘭兰菊荷蓮莲蓉菱藕桃杏梨李桂楓枫葉叶枝根苔萍蘆芦葦苇林森禾黍桑麻')
                + ('海棠', '牡丹', '芍藥', '芍药', '芙蓉', '菡萏', '芭蕉', '梧桐', '薜蘿', '薜萝'),
    '动物禽虫': tuple('鳥鸟雁鶴鹤鷗鸥鴉鸦鵲鹊鶯莺燕雀鷹鹰猿猴馬马牛犬羊雞鸡魚鱼龍龙虎蝶蜓螢萤蟬蝉蟲虫蟻蚁'),
    '建筑居处': tuple('樓楼閣阁亭臺台庭院門门窗階阶牆墙壁簷檐欄栏檻槛房室堂殿宮宫闕阙宅舍庵寺觀观塔橋桥驛驿'),
    '器物用具': tuple('燈灯燭烛爐炉鏡镜屏簾帘帳帐衾枕席杯樽觴觞壺壶瓶碗盞盏盤盘劍剑刀弓琴瑟箏筝笛簫箫笙鼓鐘钟書书卷筆笔硯砚紙纸扇杖笻筇'),
    '衣饰饮食': tuple('衣袍衫裳裙帽巾簪釵钗珮佩環环帶带鞋襪袜酒茶飯饭羹粥肴蔬肉膾脍'),
    '人体感官': tuple('髮发鬢鬓顏颜眉目眸眼淚泪涕手腕指肌膚肤骨心腸肠肝膽胆唇齒齿舌耳鼻肩腰'),
    '声响音乐': tuple('聲声響响鐘钟鼓笛簫箫琴瑟箏筝笙歌嘯啸吟啼鳴鸣唱哭歎叹笑語语砧杵琵琶箜篌'),
    '色彩光影': tuple('色光輝辉影暉晖紅红綠绿碧翠青白黑黃黄紫丹朱粉'),
    '人物称谓': tuple('人君子客僧道翁叟父夫婦妇妻妾兒童童仙帝王孫孙將将軍军兵吏農农漁渔樵牧婢'),
    '人事动作与心绪': tuple('愁思憶忆夢梦想戀恋恨怨悲喜樂乐哀懼惧驚惊寂寞孤獨独行坐臥卧眠醉醒歸归去來来望聽听見见聞闻問问送別别離离逢遇待尋寻覓觅登臨临吟詠咏嘯啸哭歎叹'),
}
# Scene cores. Terms are literal; single characters are used only where they
# are diagnostic in classical verse, and the ambiguous ones are masked below.
SCENE_DOMAINS = {
    '山林泉石': tuple('山峰嶺岭巖岩谷壑丘岫崖洞窟松竹林徑径苔石澗涧泉溪潭瀑嵐岚陂隴陇'),
    '秋令': ('秋', '楓', '枫', '菊', '桂', '茱萸', '重陽', '重阳', '中秋', '霜',
             '西風', '西风', '金風', '金风'),
    '夜月': ('夜', '宵', '更漏', '漏盡', '漏尽', '月', '星', '燭', '烛', '燈', '灯'),
    '春景芳菲': ('春', '桃', '杏', '梨', '海棠', '牡丹', '芍藥', '芍药', '芳菲', '柳絮',
                 '東風', '东风'),
    '冬雪': ('冬', '雪', '冰', '臘', '腊', '寒梅'),
    '江河水域': tuple('江河湖海水波浪濤涛潮汐浦渚渡津舟船帆棹槳桨'),
    '獨行羈旅': tuple('獨独孤客旅歸归愁寂幽驛驿途羈羁'),
    '田園閒居': ('田', '園', '园', '農', '农', '耕', '樵', '牧', '桑', '麻',
                 '閒', '闲', '居', '村', '舍', '籬', '篱'),
    '水鄉荷塘': ('荷', '蓮', '莲', '芙蓉', '菱', '藕', '芰荷', '菡萏',
                 '採蓮', '采莲', '蓮舟', '莲舟', '菱歌', '水鄉', '水乡'),
    '宮廷宴樂': ('宮殿', '宫殿', '宮闕', '宫阙', '金殿', '玉階', '玉阶', '金鑾', '金銮',
                 '御筵', '御宴', '御溝', '御沟', '笙歌', '歌舞', '畫堂', '画堂',
                 '珠簾', '珠帘', '羅帳', '罗帐', '金樽', '玉杯', '綺席', '绮席',
                 '龍樓', '龙楼', '鳳闕', '凤阙', '帝城', '帝都', '京華', '京华',
                 '丹墀', '宮娥', '宫娥', '宮人', '宫人', '御苑', '上林'),
    '邊塞烽火': ('邊塞', '边塞', '邊關', '边关', '邊城', '边城', '塞上', '塞外',
                 '烽火', '烽煙', '烽烟', '烽戍', '胡塵', '胡尘', '胡馬', '胡马', '胡笳',
                 '將軍', '将军', '鐵馬', '铁马', '戰馬', '战马', '干戈', '沙場', '沙场',
                 '玉門', '玉门', '樓蘭', '楼兰', '戍鼓', '戍樓', '戍楼', '征戰', '征战',
                 '弓刀', '金戈', '關山', '关山', '陰山', '阴山', '輪臺', '轮台'),
    '送別離情': ('送', '別', '别', '離', '离', '餞', '饯', '長亭', '长亭', '短亭',
                 '折柳', '陽關', '阳关', '渭城', '南浦', '銷魂', '销魂'),
}
# Cross-scene contradictions. A domain that the user's cues or locks already
# name is always exempt; a single attested line that itself holds both sides
# of a pair is also exempt, mirroring the season-conflict rule above.
DOMAIN_CONFLICTS = frozenset({
    frozenset(('秋令', '春景芳菲')),
    frozenset(('秋令', '水鄉荷塘')),
    frozenset(('冬雪', '春景芳菲')),
    frozenset(('冬雪', '水鄉荷塘')),
    frozenset(('山林泉石', '宮廷宴樂')),
    frozenset(('山林泉石', '邊塞烽火')),
    frozenset(('田園閒居', '宮廷宴樂')),
    frozenset(('田園閒居', '邊塞烽火')),
})
# 千秋/春秋 etc. are not autumn; 夜郎/月氏 etc. are place names.
SCENE_MASKS = MASKED_TERMS + (
    '千秋', '萬秋', '万秋', '春秋', '一日三秋', '夜郎', '月氏', '月支',
)
COHERENCE_RULE = (
    '主题核心域取 --cues 与 --lock 的意象大类与场景域；与主题场景冲突的异域花卉'
    '（芙蓉/荷/蓮/菱/藕/桃/杏/梨/海棠/牡丹等）及边塞朝堂词，在 --cues 未显式'
    '提及时剪除；单句原文并用或锁定句显式提供则豁免。末句须承接主题核心域或'
    '前文已出现的视觉/听觉/行动大类。此为编辑启发式，不是诗歌语义终判。'
)


def _load_lexicon(path=LEXICON_PATH):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        concepts = tuple(data.get('concepts') or ())
    except (OSError, ValueError, TypeError):
        return ()
    return concepts


def _build_category_terms(concepts):
    terms = defaultdict(set)
    for concept in concepts:
        category = concept.get('category')
        if category in LEXICON_CATEGORIES:
            terms[category].update(concept.get('aliases') or ())
    for category, extra in SUPPLEMENT_TERMS.items():
        terms[category].update(extra)
    return {category: tuple(sorted(terms[category], key=lambda word: (-len(word), word)))
            for category in LEXICON_CATEGORIES}


LEXICON_CONCEPTS = _load_lexicon()
CATEGORY_TERMS = _build_category_terms(LEXICON_CONCEPTS)


def _masked(text, terms=SCENE_MASKS):
    for term in terms:
        if term in text:
            text = text.replace(term, '　' * len(term))
    return text


@lru_cache(maxsize=None)
def imagery_categories(text):
    """The lexicon's 14 imagery categories present in one source line."""
    if not text:
        return frozenset()
    masked = _masked(text)
    return frozenset(category for category, terms in CATEGORY_TERMS.items()
                     if any(term in masked for term in terms))


@lru_cache(maxsize=None)
def scene_domains(text):
    """The curated scene domains present in one source line."""
    if not text:
        return frozenset()
    masked = _masked(text)
    return frozenset(name for name, terms in SCENE_DOMAINS.items()
                     if any(term in masked for term in terms))


def build_theme(cues, locked_rows=()):
    """Derive the theme core from --cues words and locked source lines."""
    words = tuple(dict.fromkeys(word for groups in (cues or {}).values()
                                for group in groups for word in group))
    locked_texts = tuple(row['text'] for row in locked_rows)
    categories, domains = set(), set()
    for text in words + locked_texts:
        categories |= imagery_categories(text)
        domains |= scene_domains(text)
    return {'categories': frozenset(categories), 'domains': frozenset(domains),
            'cue_words': words, 'locked_texts': locked_texts}


def off_topic_domains(text, theme):
    """Domains in a line that contradict the theme and were not asked for.

    A theme domain named by cues/locks is never off-topic. If the line itself
    holds both sides of a conflicting pair (秋荷, 驪山宮殿), the attested line's
    own juxtaposition is exempt, exactly like the single-line season rule.
    """
    if not theme or not theme.get('domains'):
        return frozenset()
    domains = scene_domains(text)
    hits = set()
    for domain in domains:
        if domain in theme['domains']:
            continue
        for theme_domain in theme['domains']:
            if (frozenset((theme_domain, domain)) in DOMAIN_CONFLICTS
                    and theme_domain not in domains):
                hits.add(domain)
                break
    return frozenset(hits)


def off_topic_terms(text, theme):
    """The concrete off-topic terms in one line, for explainable audits."""
    domains = off_topic_domains(text, theme)
    if not domains:
        return ()
    masked = _masked(text)
    matched = {term for domain in domains for term in SCENE_DOMAINS[domain]
               if term in masked}
    return tuple(sorted(matched))


# Colour words, time words, appellations and body parts are too common to
# close a poem on their own; a shared scene domain or a substantive imagery
# category (plant, water, sound, action ...) is required.
GENERIC_CATEGORIES = frozenset({'色彩光影', '时令节候', '人物称谓', '人体感官'})


def closing_connection(lines, theme):
    """Whether the closing line carries the theme or a prior imagery category.

    Only substantive support counts: a shared scene domain, or a shared
    imagery category outside the generic colour/time/appellation/body set.
    This rejects a tail that merely repeats 白/夜/人 without joining the
    poem's visual, auditory or action field.
    """
    if len(lines) < 2:
        return True, ()
    categories = [imagery_categories(row['text']) for row in lines]
    prior = set().union(*categories[:-1])
    shared = (categories[-1] & prior) - GENERIC_CATEGORIES
    shared_domains = scene_domains(lines[-1]['text']) & (theme or {}).get('domains', frozenset())
    support = shared | shared_domains
    return bool(support), tuple(sorted(support))


def theme_coherence(lines, theme):
    """Fifth Pareto objective: theme links, adjacent imagery, closing closure.

    Scored in [-1, 1]. Off-topic lines and a disconnected closing line are
    penalized; an ordinary on-theme quatrain scores roughly 0.5-0.8.
    """
    if not theme or not (theme.get('domains') or theme.get('categories')):
        return 0.0
    texts = [row['text'] for row in lines]
    categories = [imagery_categories(text) for text in texts]
    domains = [scene_domains(text) for text in texts]
    linked = sum(1 for cats, doms in zip(categories, domains)
                 if (cats & theme['categories']) or (doms & theme['domains']))
    adjacent = [len(first & second) / max(1, len(first | second))
                for first, second in zip(categories, categories[1:])]
    closing, _ = closing_connection(lines, theme)
    off_topic = sum(1 for text in texts if off_topic_terms(text, theme))
    score = (0.45 * linked / len(texts)
             + 0.35 * (sum(adjacent) / len(adjacent) if adjacent else 0.0)
             + 0.20 * (1.0 if closing else 0.0))
    if not closing:
        score -= 0.10
    score -= 0.40 * off_topic
    return max(-1.0, min(1.0, round(score, 6)))


def coherence_audit(lines, theme, *, enabled, active, pruned):
    """Per-poem explainable record of theme domains and closing closure."""
    texts = [row['text'] for row in lines]
    connected, support = closing_connection(lines, theme)
    off_terms = sorted({term for text in texts for term in off_topic_terms(text, theme)})
    return {
        'enabled': enabled,
        'active': active,
        'theme_categories': sorted(theme['categories']),
        'theme_domains': sorted(theme['domains']),
        'line_categories': [sorted(imagery_categories(text)) for text in texts],
        'line_domains': [sorted(scene_domains(text)) for text in texts],
        'closing_line_connected': connected,
        'closing_line_support': list(support),
        'off_topic_terms_in_poem': off_terms,
        'filtered_off_topic_candidates': pruned,
        'rule': COHERENCE_RULE,
    }


def pareto_front(rows, key=lambda x: x):
    front = []
    for row in rows:
        score = key(row)
        if any(all(a >= b for a, b in zip(key(other), score)) and
               any(a > b for a, b in zip(key(other), score)) for other in front):
            continue
        front = [other for other in front if not (
            all(a >= b for a, b in zip(score, key(other))) and
            any(a > b for a, b in zip(score, key(other))))]
        front.append(row)
    return front


def diverse_limit(rows, count, key, spread=None, max_overlap=1):
    """Round-robin objective extremes, never a weighted scalar score.

    With `spread`, a candidate is accepted only when it shares at most
    `max_overlap` body lines with every row already chosen. Progressive
    relaxation (1, 2, then unlimited) keeps the output full while preferring
    genuinely different collages over near-duplicates that swap one character.
    Constant objective axes are ignored so they cannot smuggle in a third
    insertion-order ranking.
    """
    if len(rows) <= count:
        return rows
    orders = []
    for axis in range(len(key(rows[0]))):
        values = [key(row)[axis] for row in rows]
        if max(values) != min(values):
            orders.append(sorted(range(len(rows)), key=lambda i: values[i], reverse=True))
    if not orders:
        orders = [list(range(len(rows)))]

    chosen, seen = [], set()

    def acceptable(row, overlap):
        if spread is None or overlap is None:
            return True
        signature = set(spread(row))
        return all(len(signature & set(spread(other))) <= overlap for other in chosen)

    for overlap in ((max_overlap, max_overlap + 1, None) if spread else (None,)):
        for rank in range(len(rows)):
            for order in orders:
                i = order[rank]
                if i in seen or not acceptable(rows[i], overlap):
                    continue
                seen.add(i)
                chosen.append(rows[i])
                if len(chosen) == count:
                    return chosen
    return chosen


# Cross-line counts: a character occurring twice inside one line is counted once.
# Explicit repeat *destination* slots are omitted; the original line still counts.
def repeated_chars(lines, repeats=()):
    exempt = {second for first, second in repeats}
    counts = Counter(c for slot, row in enumerate(lines, 1) if slot not in exempt
                     for c in set(row['text']) if '\u3400' <= c <= '\u9fff')
    return {c: n for c, n in sorted(counts.items()) if n > 1}


def repeat_allowed(lines, repeats, maximum, relaxed_chars=()):
    excess = {c: n for c, n in repeated_chars(lines, repeats).items() if n > maximum}
    return (not excess or (len(excess) == 1
            and all(c in relaxed_chars and n == maximum + 1 for c, n in excess.items())))


@lru_cache(maxsize=None)
def line_signature(text):
    """Return the season and time groups present in one source line."""
    masked = text
    for term in MASKED_TERMS:
        if term in masked:
            masked = masked.replace(term, '　' * len(term))
    seasons = frozenset(name for name, terms in SEASON_GROUPS.items()
                        if any(term in masked for term in terms))
    times = frozenset(name for name, terms in TIME_GROUPS.items()
                      if any(term in masked for term in terms))
    return seasons, times


def _conflict_pairs(signatures, exempt):
    """Return the first cross-line season/time conflict, if any.

    A conflict requires the two groups to come from different source lines. If
    one attested line itself contains both groups, that pair is allowed.
    """
    for family, pairs in ((0, SEASON_CONFLICTS), (1, TIME_CONFLICTS)):
        present = [signature[family] for signature in signatures]
        for first, second in pairs:
            if frozenset((first, second)) in exempt:
                continue
            has_first = [index for index, groups in enumerate(present) if first in groups]
            has_second = [index for index, groups in enumerate(present) if second in groups]
            if not has_first or not has_second:
                continue
            if any(a == b for a in has_first for b in has_second):
                continue
            return first, second
    return None


def season_time_conflict(lines, exempt_pairs=()):
    """True when cross-line seasonal or day/night hints contradict."""
    signatures = [line_signature(row['text']) for row in lines]
    return _conflict_pairs(signatures, {frozenset(pair) for pair in exempt_pairs}) is not None


def cue_exempt_pairs(cues):
    """Conflicts explicitly named by the user's cues are exempt."""
    text = ''.join(word for groups in cues.values() for group in groups for word in group)
    seasons, times = line_signature(text)
    exempt = set()
    for first, second in SEASON_CONFLICTS:
        if first in seasons and second in seasons:
            exempt.add(frozenset((first, second)))
    for first, second in TIME_CONFLICTS:
        if first in times and second in times:
            exempt.add(frozenset((first, second)))
    return exempt


def lines_exempt_pairs(lines):
    """Locked lines that explicitly contain both sides exempt that pair."""
    exempt = set()
    signatures = [line_signature(row['text']) for row in lines]
    for family, pairs in ((0, SEASON_CONFLICTS), (1, TIME_CONFLICTS)):
        present = set().union(*(signature[family] for signature in signatures)) if signatures else set()
        for first, second in pairs:
            if first in present and second in present:
                exempt.add(frozenset((first, second)))
    return exempt


def lexical_pool(rows, count):
    """Keep cue leaders plus novel vocabulary within the existing pool bound.

    A cue-only prefix can give every rhyming slot the same 春/花 words,
    making the new cross-line constraint infeasible before beam search starts.
    Input rows are already ordered by cue fit.
    """
    if len(rows) <= count:
        return rows
    chosen = rows[:max(1, count // 2)]
    covered = set(''.join(r['text'] for r in chosen))
    remaining = [(r, set(r['text'])) for r in rows[len(chosen):]]
    while len(chosen) < count and remaining:
        index = max(range(len(remaining)), key=lambda i: len(remaining[i][1] - covered))
        row, chars = remaining.pop(index)
        chosen.append(row)
        covered.update(chars)
    return chosen


OBJECTIVE_NAMES = ('prosodic_certainty', 'cue_fit', 'diversity', 'continuity',
                   'theme_coherence')


def objectives(lines, cues, book, repeats=(), theme=None):
    texts = [r['text'] for r in lines]
    chars = ''.join(texts)
    certainty = sum(len(prosody.BOOKS[book].get(c, ())) == 1 for c in chars) / len(chars)
    relevance = sum(cue_value(t, cues, i) for i, t in enumerate(texts, 1)) / len(lines)
    diversity = (len({r['author'] for r in lines}) / len(lines) + len(set(chars)) / len(chars)) / 2
    diversity -= sum(n - 1 for n in repeated_chars(lines, repeats).values())
    links = [len(imagery(a) & imagery(b)) / max(1, len(imagery(a) | imagery(b)))
             for a, b in zip(texts, texts[1:])]
    return (certainty, relevance, diversity, sum(links) / max(1, len(links)),
            theme_coherence(lines, theme))


def search(form, *, variant=None, rhyme=None, locks=(), cues=None, dynasty=None,
           genre=None, exclude_author=(), exclude_title=(), beam_width=24, top_k=3,
           max_char_repeat=1, season_conflict=True, coherence_filter=True):
    started = perf_counter()
    if beam_width < 1 or top_k < 1:
        raise ValueError('beam_width 与 top_k 必须为正整数。')
    if isinstance(max_char_repeat, bool) or not isinstance(max_char_repeat, int) or max_char_repeat < 1:
        raise ValueError('max_char_repeat 必须为正整数。')
    if not isinstance(season_conflict, bool):
        raise ValueError('season_conflict 必须为布尔值。')
    if not isinstance(coherence_filter, bool):
        raise ValueError('coherence_filter 必须为布尔值。')
    form, book, variants = resolve_form(form, variant)
    if rhyme and rhyme not in {r.group for rs in prosody.BOOKS[book].values() for r in rs}:
        raise ValueError('未知韵部。')
    cues = parse_cues(cues)
    height = len(next(iter(variants.values()))['patterns'])
    if any(k != 'any' and int(k) > height for k in cues):
        raise ValueError('线索句位超出谱式。')
    if isinstance(exclude_title, str):
        exclude_title = [exclude_title]
    titles = [part.strip() for value in exclude_title for part in value.split(',') if part.strip()]
    title_keys = {title_key(value) for value in titles}
    fixed, anywhere = {}, []
    filters = dict(dynasty=dynasty, genre=genre, exclude_author=exclude_author)
    results, seen = [], set()
    pruned_by_season = 0
    with Corpus() as corpus:
        for lock in ([locks] if isinstance(locks, str) else locks):
            slot, sep, text = lock.partition(':')
            if not sep or not text or (slot != 'any' and (not slot.isdigit() or not 1 <= int(slot) <= height)):
                raise ValueError('锁定格式为 槽位:原句 或 any:原句。')
            rows = corpus.exact(text, **filters)
            if not rows:
                raise ValueError('锁定句不在符合筛选条件的原句库中：' + text)
            if slot == 'any':
                if text not in [r['text'] for r in anywhere]:
                    anywhere.append(rows[0])
            elif int(slot) in fixed and fixed[int(slot)]['text'] != text:
                raise ValueError('同一句位锁定冲突。')
            else:
                fixed[int(slot)] = rows[0]
        locked_rows = list(fixed.values()) + anywhere
        locked_texts = {r['text'] for r in locked_rows}
        # Explicit cues or locked lines may mention both sides; those pairs are
        # user-sanctioned and never pruned.
        exempt_pairs = cue_exempt_pairs(cues) | lines_exempt_pairs(locked_rows)
        # v0.4 theme core: cues and locked lines name the scene. A cue naming a
        # conflicting domain (e.g. 荷/水/秋) puts that domain in the theme, so
        # its own flora is never treated as off-topic.
        theme = build_theme(cues, locked_rows)
        coherence_active = coherence_filter and bool(theme['domains'])
        # --no-coherence-filter removes both the hard pruning and the fifth
        # objective, leaving the v0.3 four-objective search intact.
        scoring_theme = theme if coherence_filter else None
        pruned_off_topic = set()
        pruned_closing = 0
        # Bounded retrieval: cue hits plus a general fallback; no corpus materialization.
        words = tuple(dict.fromkeys(w for groups in cues.values() for group in groups for w in group))
        cache = {}
        for recipe in variants.values():
            for pattern in recipe['patterns']:
                width = len(prosody.alternatives(pattern)[0])
                if width not in cache:
                    rows = list(corpus.rows(length=width, words=words, limit=12000, **filters)) if words else []
                    rows += list(corpus.rows(length=width, limit=6000, **filters))
                    rows += locked_rows
                    # A locked line stays even when its own title is excluded:
                    # --exclude-title removes the rest of that source poem.
                    rows = [r for r in rows if r['text'] in locked_texts
                            or title_key(r['title']) not in title_keys]
                    cache[width] = list({r['text']: r for r in rows if len(r['text']) == width}.values())
        fit_cache = {}
        lookup = getattr(prosody, 'lookup_readings', None)

        def book_readings(char):
            # Mirror form/check.py: an exact reading wins, otherwise one
            # orthographic fallback. Search and final validation must agree.
            if lookup is not None:
                return lookup(book, char)[0]
            return prosody.BOOKS[book].get(char, set())

        def fits(row, pats, allow_review=False):
            key = row['text'], tuple(pats), allow_review
            if key not in fit_cache:
                readings = [book_readings(c) for c in row['text']]
                if len(readings) != len(pats[0]) or (
                        not all(readings) and row['text'] not in locked_texts and not allow_review):
                    fit_cache[key] = False
                else:
                    errors, review = prosody.inspect_line(row['text'], readings, pats, 1)
                    fit_cache[key] = not errors and (
                        allow_review or not review or row['text'] in locked_texts)
            return fit_cache[key]

        pool_cache = {}
        off_topic_cache = {}

        def off_topic_texts(width):
            # Cross-scene blocking is theme-wide, so compute it once per line
            # width instead of once per slot (long tunes revisit the same cache).
            if width not in off_topic_cache:
                blocked = set()
                if coherence_active:
                    for row in cache[width]:
                        if (row['text'] not in locked_texts
                                and off_topic_domains(row['text'], theme)):
                            blocked.add(row['text'])
                off_topic_cache[width] = blocked
            return off_topic_cache[width]

        def build_pools(name, recipe, allow_review):
            key = name, allow_review
            if key in pool_cache:
                return pool_cache[key]
            # Non-rhyme slots are capped as one diverse pool; rhyme slots keep
            # enough candidates per ending group. Without this cap a 22-line
            # tune multiplies every ending group into the same slot and the
            # Pareto pass dominates runtime.
            count = max(8, beam_width, min(32, 2 * len(recipe['patterns'])))
            per_rhyme = max(8, min(count, beam_width * 3))
            rhyme_slots = {line for group in recipe['rhymes'] for line in group}
            pools = []
            for slot, pattern in enumerate(recipe['patterns'], 1):
                pats = prosody.alternatives(pattern)
                width = len(pats[0])
                fitting = [row for row in cache[width] if fits(row, pats, allow_review)]
                if coherence_active:
                    # Cross-scene pruning happens before rhyme grouping so an
                    # off-topic line can never re-enter through a rare ending.
                    blocked = off_topic_texts(width)
                    pruned_off_topic.update(row['text'] for row in fitting
                                            if row['text'] in blocked)
                    fitting = [row for row in fitting if row['text'] not in blocked]
                if slot in rhyme_slots:
                    groups = defaultdict(list)
                    for row in fitting:
                        endings = frozenset(
                            (r.polarity, r.group) for r in book_readings(row['text'][-1])
                            if any(r.polarity == p[-1] for p in pats))
                        groups[endings].append(row)
                    pool = []
                    for rows in groups.values():
                        rows.sort(key=lambda r: cue_value(r['text'], cues, slot), reverse=True)
                        pool.extend(lexical_pool(rows, per_rhyme))
                else:
                    fitting.sort(key=lambda r: cue_value(r['text'], cues, slot), reverse=True)
                    pool = lexical_pool(fitting, count)
                pools.append(pool)
            pool_cache[key] = pools
            return pools

        # Strict first. If every variant fails, allow one particle/cue over the
        # repeat limit, and only then tolerate ambiguous/unknown readings. This
        # keeps ordinary results strict while the long tunes remain searchable.
        relaxation_chars = set('之乎者也矣焉哉兮而以于於其乃則则與与不未何誰谁為为爲')
        relaxation_chars.update(c for word in words for c in word)
        for allow_review in (False, True):
            for relaxation_used in (False, True):
                relaxed_chars = relaxation_chars if relaxation_used else set()
                for name, recipe in variants.items():
                    pools = build_pools(name, recipe, allow_review)
                    placements = product(range(1, height + 1), repeat=len(anywhere))
                    for positions in placements:
                        assigned = dict(fixed)
                        valid = True
                        for slot, row in zip(positions, anywhere):
                            if slot in assigned and assigned[slot]['text'] != row['text']:
                                valid = False
                                break
                            assigned[slot] = row
                        if not valid or any(not fits(row, prosody.alternatives(recipe['patterns'][s-1]), allow_review)
                                            for s, row in assigned.items()):
                            continue
                        beam = [([], {})]
                        for slot, pool in enumerate(pools, 1):
                            expanded = []
                            for lines, rhymes in beam:
                                options = [assigned[slot]] if slot in assigned else pool
                                for first, second in recipe['repeats']:
                                    if second == slot:
                                        repeated = lines[first-1]
                                        options = ([r for r in options if r['text'] == repeated['text']]
                                                   if slot in assigned else [repeated])
                                # Closing-line closure: reject a tail that carries
                                # neither the theme nor any earlier category. If
                                # this prefix has no connected option at all, the
                                # local fallback keeps the search feasible.
                                closing_fallback = False
                                if (coherence_active and slot == len(pools) and options
                                        and not any(row['text'] in locked_texts
                                                    or closing_connection(lines + [row], theme)[0]
                                                    for row in options)):
                                    closing_fallback = True
                                for row in options:
                                    pats = prosody.alternatives(recipe['patterns'][slot-1])
                                    if not fits(row, pats, allow_review):
                                        continue
                                    if any(r['text'] == row['text'] for r in lines) and not any(
                                            b == slot for a, b in recipe['repeats']):
                                        continue
                                    if not repeat_allowed(lines + [row], recipe['repeats'],
                                                          max_char_repeat, relaxed_chars):
                                        continue
                                    new_lines = lines + [row]
                                    if (coherence_active and slot == len(pools)
                                            and not closing_fallback
                                            and row['text'] not in locked_texts
                                            and not closing_connection(new_lines, theme)[0]):
                                        pruned_closing += 1
                                        continue
                                    if season_conflict and _conflict_pairs(
                                            [line_signature(r['text']) for r in new_lines], exempt_pairs):
                                        pruned_by_season += 1
                                        continue
                                    next_rhymes = dict(rhymes)
                                    allowed = True
                                    for gi, group in enumerate(recipe['rhymes']):
                                        if slot not in group:
                                            continue
                                        choices = {(r.polarity, r.group)
                                                   for r in book_readings(row['text'][-1])
                                                   if any(r.polarity == p[-1] for p in pats)}
                                        if len(choices) != 1 or (rhyme and next(iter(choices))[1] != rhyme):
                                            allowed = False
                                            break
                                        if gi in rhymes and rhymes[gi] != choices:
                                            allowed = False
                                            break
                                        if book == '平水韵' and any(
                                                lines[i-1]['text'][-1] == row['text'][-1]
                                                for i in group if i < slot):
                                            allowed = False
                                            break
                                        next_rhymes[gi] = choices
                                    # 词牌叶韵：rhyme_links 中的两个韵组须同部
                                    # （平/仄调不同，部名相同），与 form/check.py 一致。
                                    for first, second in recipe.get('rhyme_links', []):
                                        first, second = first - 1, second - 1
                                        if first in next_rhymes and second in next_rhymes:
                                            groups_first = {group for _, group in next_rhymes[first]}
                                            groups_second = {group for _, group in next_rhymes[second]}
                                            if not groups_first & groups_second:
                                                allowed = False
                                                break
                                    if allowed:
                                        expanded.append((new_lines, next_rhymes,
                                                         objectives(new_lines, cues, book,
                                                                    recipe['repeats'],
                                                                    scoring_theme)))
                            # Keep rhyme/forced-repeat feasibility while pruning the Pareto frontier.
                            buckets = defaultdict(list)
                            for item in expanded:
                                # Completed rhyme groups no longer partition the beam. Keeping
                                # their Cartesian history would explode on multi-rhyme tunes.
                                signature = tuple((k, tuple(sorted(v))) for k, v in sorted(item[1].items())
                                                  if any(i > slot for i in recipe['rhymes'][k]))
                                buckets[signature].append(item)
                            beam = []
                            for items in buckets.values():
                                front = pareto_front(items, key=lambda x: x[2])
                                beam.extend((x[0], x[1]) for x in diverse_limit(front, beam_width, key=lambda x: x[2]))
                            if not beam:
                                break
                        for lines, _ in beam:
                            text = '\n'.join(r['text'] for r in lines)
                            if text in seen:
                                continue
                            if season_conflict and _conflict_pairs(
                                    [line_signature(r['text']) for r in lines], exempt_pairs):
                                pruned_by_season += 1
                                continue
                            report = prosody.check(form, text)
                            selected = next(c for c in report['candidates'] if c['variant'] == name)
                            if selected['status'] == '不合所选谱':
                                continue
                            seen.add(text)
                            results.append({'text': text, 'variant': name,
                                            'lines': [corpus.record(r) for r in lines],
                                            'objectives': dict(zip(
                                                OBJECTIVE_NAMES,
                                                objectives(lines, cues, book,
                                                           recipe['repeats'], scoring_theme))),
                                            'repeated_non_repeat_chars': repeated_chars(lines, recipe['repeats']),
                                            'repeat_relaxation_used': any(
                                                n > max_char_repeat for n in
                                                repeated_chars(lines, recipe['repeats']).values()),
                                            'max_char_repeat': max_char_repeat,
                                            'reading_review_used': allow_review,
                                            'prosody_report': report})
                if results:
                    break
            if results:
                break
    front = pareto_front(results, key=lambda x: tuple(x['objectives'].values()))
    selected = diverse_limit(
        front, top_k, key=lambda x: tuple(x['objectives'].values()),
        # Top-K 互异：把第 2 句起的正文当作签名，优先避免“只换一个无关字”的近似稿。
        spread=lambda row: tuple(line['line'] for line in row['lines'][1:]))
    pruned_total = len(pruned_off_topic)
    for row in selected:
        row['coherence_audit'] = coherence_audit(
            [{'text': line['line']} for line in row['lines']], theme,
            enabled=coherence_filter, active=coherence_active, pruned=pruned_total)
    return {'form': form, 'book': book,
            'results': selected,
            'max_char_repeat': max_char_repeat,
            'exclude_titles': titles,
            'season_conflict_filter': {
                'enabled': season_conflict,
                'exempt_pairs': sorted('|'.join(sorted(pair)) for pair in exempt_pairs),
                'pruned_candidates': pruned_by_season,
                'rule': '春花/桃李 与 寒雪/冰霜、朝/晨/晓 与 夜/宵/更漏 不跨句硬拼；'
                        '单句原文并用、--cues 或锁定句显式并提则豁免。'},
            'coherence_filter': {
                'enabled': coherence_filter,
                'active': coherence_active,
                'theme_categories': sorted(theme['categories']),
                'theme_domains': sorted(theme['domains']),
                'lexicon_concepts': len(LEXICON_CONCEPTS),
                'pruned_candidates': pruned_total,
                'pruned_closing_lines': pruned_closing,
                'rule': COHERENCE_RULE},
            'elapsed_seconds': round(perf_counter()-started, 4),
            'search_scope': '有界候选与束宽；空结果不代表全库无解；衔接为意象交集线索。'}
