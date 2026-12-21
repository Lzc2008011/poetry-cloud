"""Explore historically attested character collocations, not generated quotations."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
import sqlite3
from time import perf_counter

from common import Corpus, ROOT, expand_cue, open_readonly, prosody, readings

MINING_DB = ROOT / 'round4' / 'mining' / 'wenxin_knowledge.sqlite3'
MINING_LEXICON = ROOT / 'round4' / 'mining' / 'imagery_lexicon.json'


@lru_cache(maxsize=1)
def imagery_terms():
    """Read-only concept/alias list used only to find context imagery."""
    try:
        data = json.loads(MINING_LEXICON.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return ()
    terms = set()
    for concept in data.get('concepts', ()) if isinstance(data, dict) else ():
        if not isinstance(concept, dict):
            continue
        for value in [concept.get('name'), *concept.get('aliases', [])]:
            if isinstance(value, str) and value.strip():
                terms.add(value.strip())
    return tuple(sorted(terms, key=lambda value: (-len(value), value)))


def context_keys(draft, index):
    """Context terms outside the target slot, with query-only variant expansion."""
    context = draft[:index] + draft[index+1:]
    matched = set()
    for term in imagery_terms():
        if any(variant in context for variant in expand_cue(term)):
            matched.add(term)
    if index:
        matched.add(draft[index-1])
    if index + 1 < len(draft):
        matched.add(draft[index+1])
    expanded = set()
    for term in matched:
        expanded.update(expand_cue(term))
    return tuple(sorted(expanded)), tuple(sorted(matched))


def _candidate_keys(draft, index, char):
    keys = {char}
    if index:
        keys.add(draft[index-1] + char)
    if index + 1 < len(draft):
        keys.add(char + draft[index+1])
    return tuple(dict.fromkeys(value for key in keys for value in expand_cue(key)))


def _hint(char, draft, index, keys, familiar_rows, novel_rows):
    candidates = set(_candidate_keys(draft, index, char))
    context = set(keys)
    familiar = [row for row in familiar_rows
                if (row['a'] in candidates and row['b'] in context)
                or (row['b'] in candidates and row['a'] in context)]
    novel = [row for row in novel_rows
             if (row['a'] in candidates and row['b'] in context)
             or (row['b'] in candidates and row['a'] in context)]
    if not familiar and not novel:
        return None
    familiar.sort(key=lambda row: (-row['support'], -row['npmi'], row['a'], row['b']))
    novel.sort(key=lambda row: (-row['author_count'], -row['npmi'], row['a'], row['b']))
    return {
        'layer': 'STATISTICAL_HINT',
        'source': 'round4/mining/wenxin_knowledge.sqlite3',
        'familiar_collocation': bool(familiar),
        'novel_collocation': bool(novel),
        'familiar': [{key: row[key] for key in
                      ('a', 'b', 'support', 'marginal_a', 'marginal_b', 'pmi', 'npmi', 'relation', 'window')}
                     for row in familiar[:3]],
        'novel': [{'a': row['a'], 'b': row['b'], 'support': row['support'],
                   'author_count': row['author_count'], 'npmi': row['npmi'],
                   'examples': row['examples'][:2]} for row in novel[:3]],
        'note': '统计仅供熟套提醒与搭配拓展；熟搭配不等于佳句，跨作者新颖搭配不等于艺术新颖。',
    }


def attach_mining_hints(result, draft, index):
    """Read-only statistical hints; null when the local mining DB is absent."""
    groups = result.get('groups', {})
    items = [item for group in groups.values() for item in group]
    for item in items:
        item['mining_hint'] = None
    if not MINING_DB.is_file():
        return
    try:
        db = open_readonly(MINING_DB)
    except (OSError, sqlite3.Error):
        return
    try:
        keys, matched = context_keys(draft, index)
        if not keys:
            return
        familiar_rows = [dict(row) for row in db.execute(
            "SELECT a,b,support,marginal_a,marginal_b,pmi,npmi,relation,window "
            "FROM cooccurrence_pairs WHERE window='clause'")]
        novel_rows = []
        for row in db.execute(
                "SELECT a,b,support,author_count,npmi,examples_json FROM novel_collocations "
                "WHERE window='clause'"):
            row = dict(row)
            try:
                row['examples'] = json.loads(row.pop('examples_json') or '[]')
            except (ValueError, TypeError):
                row['examples'] = []
            novel_rows.append(row)
        for item in items:
            hint = _hint(item['char'], draft, index, keys, familiar_rows, novel_rows)
            if hint is not None:
                hint['context_terms'] = list(matched[:12])
            item['mining_hint'] = hint
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
        return
    finally:
        db.close()


def explore(draft, position, *, tone=None, rhyme=None, book='平水韵',
            dynasty='唐,宋', genre=None, top_k=9, mining_hint=True):
    started = perf_counter()
    if len(prosody.split_text(draft)) != 1 or prosody.split_text(draft)[0] != draft:
        raise ValueError('草稿须为一条纯汉字句。')
    if not 1 <= position <= len(draft) or top_k < 1:
        raise ValueError('字位从 1 开始，须在句内；top_k 须为正数。')
    if not isinstance(mining_hint, bool):
        raise ValueError('mining_hint 必须为布尔值。')
    if book not in prosody.BOOKS or tone not in (None, '平', '仄', '中'):
        raise ValueError('未知韵书或平仄。')
    if rhyme and rhyme not in {r.group for rs in prosody.BOOKS[book].values() for r in rs}:
        raise ValueError('未知韵部。')
    index = position - 1
    left = set(expand_cue(draft[index-1])) if index else set()
    right = set(expand_cue(draft[index+1])) if index+1 < len(draft) else set()
    words = tuple(sorted(left | right))
    counts, paired, positioned = Counter(), Counter(), Counter()
    evidence = defaultdict(list)
    scanned = 0
    backoff_used = False
    # A deliberately finite vocabulary of classical content words, not arbitrary
    # grammatical particles or modern screen vocabulary. All still need attestation.
    content = set('山水江河湖海溪泉波浪舟帆棹岸洲石沙峰云霞风雨雪霜露月日星天夜春秋冬夏朝暮寒暖花草树柳松竹梅兰菊荷莲叶枝根香烟灯烛光影声钟琴笛歌酒茶梦心愁魂人客鸟雁燕鹤鱼龙马落飞流照映摇动静清明暗深浅高低远近轻重疏密孤独空满残新旧生死归去来行游登渡泊倚望听看吟笑哭啼开闭起坐眠卧立惊断怜惜忆怀')
    content = {v for c in content for v in expand_cue(c)}
    with Corpus() as corpus:
        @lru_cache(maxsize=None)
        def legal(char):
            return any((tone in (None, '中') or r.polarity == tone)
                       and (not rhyme or r.group == rhyme)
                       for r in prosody.BOOKS[book].get(char, ()))

        def collect(row, i, basis):
            char = row['text'][i]
            if not legal(char):
                return
            if basis == 'both_neighbors_same_length_position':
                paired[char] += 1
            elif basis == 'same_position_content_word':
                positioned[char] += 1
            else:
                counts[char] += 1
            priority = {'both_neighbors_same_length_position': 2,
                        'single_neighbor': 1, 'same_position_content_word': 0}[basis]
            entry = (priority, row, i + 1, basis)
            if row['id'] not in {r[1]['id'] for r in evidence[char]}:
                evidence[char].append(entry)
                evidence[char].sort(key=lambda x: x[0], reverse=True)
                del evidence[char][3:]

        # Level 1: both anchors at the actual draft slot and the same line length.
        for row in corpus.rows(length=len(draft), words=words, dynasty=dynasty, genre=genre):
            scanned += 1
            text = row['text']
            if ((not left or text[index-1] in left)
                    and (not right or text[index+1] in right)):
                collect(row, index, 'both_neighbors_same_length_position')
        strict_count = len(paired)
        if strict_count < top_k * 3:
            backoff_used = True
            # Level 2a: actual single-sided collocations, at any slot/line length.
            for row in corpus.rows(words=words, dynasty=dynasty, genre=genre):
                scanned += 1
                text = row['text']
                for i in range(len(text)):
                    if ((left and i and text[i-1] in left)
                            or (right and i+1 < len(text) and text[i+1] in right)):
                        collect(row, i, 'single_neighbor')
            # Level 2b: frequent content words at the same metrical position.
            # Kept distinct from neighbor evidence, including when anchors are absent.
            for row in corpus.rows(length=len(draft), dynasty=dynasty, genre=genre):
                scanned += 1
                if row['text'][index] in content:
                    collect(row, index, 'same_position_content_word')
        ranked = sorted(evidence, key=lambda c: (-paired[c], -counts[c], -positioned[c], c))
        groups = {name: [] for name in ('稳妥常见', '清新生动', '奇崛反常')}
        # Relative frequency tiers are descriptive exploration aids, not aesthetic judgments.
        for rank, char in enumerate(ranked):
            tier = min(2, rank * 3 // max(1, len(ranked)))
            name = tuple(groups)[tier]
            if len(groups[name]) >= top_k:
                continue
            all_readings = readings(char)
            legal = [r for r in all_readings[book] if (tone in (None, '中') or r['polarity'] == tone)
                     and (not rhyme or r['group'] == rhyme)]
            groups[name].append({'char': char, 'replacement': draft[:index]+char+draft[index+1:],
                                 'source_type': 'EDITORIAL_SUBSTITUTION',
                                 'collocation_count': counts[char], 'both_neighbors_count': paired[char],
                                 'same_position_count': positioned[char],
                                 'context_level': ('strict_both_neighbors' if paired[char]
                                                   else 'single_neighbor_backoff'),
                                 'evidence': [dict(corpus.record(r), context_match={
                                     'basis': basis, 'position': pos})
                                     for _, r, pos, basis in evidence[char]],
                                 'readings': all_readings, 'compatible_readings': legal,
                                 'polyphony_note': '韵书有多项读法，须结合词义辨读。' if len(all_readings[book]) > 1
                                 else '本韵书仅收一项读法。'})
    result = {'draft': draft, 'position': position, 'tone': tone, 'rhyme': rhyme, 'book': book,
              'groups': groups, 'strict_candidate_count': strict_count,
              'context_level': ('single_neighbor_backoff' if backoff_used else 'strict_both_neighbors'),
              'backoff_used': backoff_used, 'scanned_context_lines': scanned,
              'elapsed_seconds': round(perf_counter()-started, 4),
              'method': '同句长同字位双邻字优先，不足时退避跨句长单邻字及同字位实词频次，相对分三档；档名为探索提示。仅约束目标字；替换句不是语料原句，未作整篇复核。'}
    if mining_hint:
        attach_mining_hints(result, draft, index)
    return result
