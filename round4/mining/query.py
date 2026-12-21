"""Read-only L2 corpus lookup. Python 3.10+, standard library only."""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATABASE = HERE / 'wenxin_knowledge.sqlite3'
# Only opened read-only, and only when the distilled tables are too sparse to
# supply two distinct authors for a co-occurrence pair.
SOURCE = HERE.parent.parent / 'corpus' / 'wenxin.sqlite3'
CORPUS_GROUPS = (('宋', '词', '宋词'), ('唐', '诗', '唐诗'), ('宋', '诗', '宋诗'))
CORPUS_WORK_LIMIT = 3000
SPLIT = re.compile(r'[，。！？；、,!?;\n\r]+')
VERBS = '''看 望 見/见 聞/闻 聽/听 啼 鳴/鸣 飛/飞 落 流 照 映 吹 搖/摇 飄/飘 生 死 開/开 謝/谢 歸/归 去 來/来 行 走 坐 臥/卧 立 登 上 下 入 出 過/过 渡 送 迎 留 別/别 逢 尋/寻 覓/觅 采 折 攀 倚 憑/凭 飲/饮 酌 醉 歌 舞 吟 笑 哭 泣 愁 思 憶/忆 夢/梦 念 憐/怜 愛/爱 恨 問/问 語/语 書/书 讀/读 寫/写 寄 抱 攜/携 拂 掃/扫 洗 眠 宿 穿'''.split()
PIVOTS = '忽 卻/却 猶/犹 空 獨/独 唯 豈/岂 何當/何当 不知 爭知/争知 休道 莫道 回首 凝眸'.split()
# Auditable orthographic query expansion, never inferred from synonyms
# (玉兔/玉蟾, for example, must not equate 兔 and 蟾).
ORTHOGRAPHY = '''风風 云雲 雨雨 雪雪 残殘 阑闌 断斷 肠腸 鸟鳥 鸡雞 鱼魚 渔漁 兰蘭 关關 阳陽 阴陰 红紅 绿綠 黄黃 莲蓮 叶葉 杨楊 柳柳 烟煙 灯燈 梦夢 乡鄉 龙龍 马馬 门門 楼樓 台臺 长長 东東 归歸 飞飛 见見 闻聞 听聽 鸣鳴 摇搖 飘飄 开開 谢謝 来來 卧臥 过過 别別 寻尋 觅覓 凭憑 饮飲 忆憶 怜憐 爱愛 问問 语語 书書 读讀 写寫 携攜 扫掃 却卻 犹猶 独獨 岂豈 当當 争爭 绝絕 词詞 维維 龄齡 张張 适適 参參 骆駱 宾賓 陈陳 贺賀 虚虛 韦韋 应應 刘劉 韩韓 锡錫 贾賈 岛島 隐隱 温溫 庄莊 罗羅 陆陸 龟龜 苏蘇 轼軾 辙轍 坚堅 欧歐 堯尧 巩鞏 万萬 弃棄 观觀 彦彥 几幾'''.split()
NOTICE = '统计仅供熟套提醒与拓展线索；高频不等于错误，低频或高凝聚不等于艺术新颖。'


def open_readonly(path=DATABASE):
    """Validate immutable access first; every fallback remains read-only."""
    uri = Path(path).resolve().as_uri()
    conn = None
    try:
        conn = sqlite3.connect(uri + '?mode=ro&immutable=1', uri=True)
        conn.execute('SELECT name FROM sqlite_master LIMIT 1').fetchone()
    except sqlite3.Error:
        if conn is not None:
            conn.close()
        conn = sqlite3.connect(uri + '?mode=ro', uri=True)
    conn.execute('PRAGMA query_only=ON')
    conn.row_factory = sqlite3.Row
    return conn


def decoded(row):
    return {k[:-5] if k.endswith('_json') else k:
            json.loads(v) if k.endswith('_json') else v for k, v in dict(row).items()}


class QueryEngine:
    """Reusable connection; no corpus-wide scan, writes, or runtime indexes."""

    def __init__(self, database=DATABASE, lexicon=HERE / 'imagery_lexicon.json'):
        self.concepts = json.loads(Path(lexicon).read_text(encoding='utf-8'))['concepts']
        self.db = open_readonly(database)
        self.profiles = [decoded(r) for r in self.db.execute('SELECT * FROM author_profiles')]
        # Query keys only: explicit aliases supply character equivalences. Source
        # text, input text, offsets, and database strings are never rewritten.
        groups = [list(pair) for pair in ORTHOGRAPHY]
        parent = {}

        def root(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                x = parent[x]
            return x

        for aliases in groups:
            for alias in aliases[1:]:
                if len(alias) == len(aliases[0]):
                    # Only a single differing character establishes an
                    # orthographic edge; multi-character synonyms do not.
                    differences = [(a, b) for a, b in zip(aliases[0], alias) if a != b]
                    if len(differences) == 1:
                        a, b = differences[0]
                        parent[root(b)] = root(a)
        self.translation = str.maketrans({c: root(c) for c in parent})
        self.images = {}
        self.labels = {c['id']: c['name'] for c in self.concepts}
        self.aliases = {c['id']: c['aliases'] for c in self.concepts}
        self.image_trie, self.verb_trie = {}, {}
        for c in self.concepts:
            for alias in c['aliases']:
                self.images[self.key(alias)] = c['id']
                self._insert(self.image_trie, alias, c['id'])
        for i, word in enumerate(VERBS, len(self.concepts)):
            self.labels[i] = word.split('/')[0]
            self.aliases[i] = word.split('/')
            for alias in word.split('/'):
                self._insert(self.verb_trie, alias, i)
        self._evidence = None

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def key(self, value):
        return value.translate(self.translation)

    def _insert(self, trie, word, identifier):
        node = trie
        for char in self.key(word):
            node = node.setdefault(char, {})
        node[None] = identifier

    def _matches(self, text, trie):
        key, i = self.key(text), 0
        while i < len(key):
            node, j, best = trie, i, None
            while j < len(key) and key[j] in node:
                node = node[key[j]]
                j += 1
                if None in node:
                    best = (node[None], i, j)
            if best is None:
                i += 1
            else:
                yield best
                i = best[2]

    def _ids(self, text):
        return {m[0] for trie in (self.image_trie, self.verb_trie)
                for m in self._matches(text, trie)}

    def concept(self, term):
        cid = self.images.get(self.key(term))
        if cid is None:
            raise ValueError('词表中没有该意象：' + term)
        return cid

    def _pool(self):
        if self._evidence is None:
            pool = [dict(r) for r in self.db.execute('SELECT * FROM expression_candidates')]
            for p in self.profiles:
                pool.extend(p['representative_examples'])
                pool.extend(f['example'] for f in p['top_imagery'])
            for r in self.db.execute('SELECT examples_json FROM novel_collocations'):
                pool.extend(json.loads(r[0]))
            indexed, seen = defaultdict(list), set()
            for e in pool:
                identity = (e['fingerprint'], e['sentence'])
                if identity in seen:
                    continue
                seen.add(identity)
                ids = self._ids(e['sentence'])
                for cid in ids:
                    indexed[cid].append((ids, e))
            self._evidence = indexed
        return self._evidence

    def _recommend(self, ids, limit, extra=None, scope='evidence_pool_only'):
        if not ids:
            return []
        marks = ','.join('?' for _ in ids)
        params = tuple(sorted(ids)) * 2
        condition = f'window=\'clause\' AND (a_id IN ({marks}) OR b_id IN ({marks}))'
        results, seen = [], set()
        for row in self.db.execute('SELECT * FROM novel_collocations WHERE ' + condition, params):
            r = decoded(row)
            r['source'] = r['source_table'] = 'novel_collocations'
            r['author_count_scope'] = 'full_corpus'
            r['layer'] = 'STATISTICAL_HINT'
            results.append(r)
            seen.add((r['a_id'], r['b_id']))
        pool = self._pool()
        for row in self.db.execute('SELECT * FROM cooccurrence_pairs WHERE ' + condition +
                                   ' AND support BETWEEN 15 AND 99 AND npmi>0', params):
            r = dict(row)
            if (r['a_id'], r['b_id']) in seen:
                continue
            authors = {}
            evidence = list(pool.get(r['a_id'], []))
            if extra:
                # The queried concept may sit on either side of the pair, so
                # merge the fallback evidence under both endpoints.
                evidence.extend(extra.get(r['a_id'], []))
                if r['b_id'] != r['a_id']:
                    evidence.extend(extra.get(r['b_id'], []))
            for hit_ids, e in evidence:
                if r['b_id'] in hit_ids:
                    authors.setdefault(self.key(e['author']), e)
            if len(authors) < 2:
                continue
            r.update(source='cooccurrence_pairs', source_table='cooccurrence_pairs',
                     examples=list(authors.values())[:2],
                     author_count_lower_bound=len(authors), author_count_scope=scope,
                     layer='STATISTICAL_HINT')
            results.append(r)
        return sorted(results, key=lambda r: (-r['npmi'], r['support'], r['a_id'], r['b_id']))[:limit]

    def _corpus_evidence(self, concept_id):
        """Real sentence evidence from the source corpus for a sparse concept.

        The distilled tables keep at most a handful of examples per imagery, so
        some concepts (海棠, for instance) can never reach two distinct authors
        from the knowledge database alone. This reads corpus/wenxin.sqlite3
        read-only, group by group (宋词 -> 唐诗 -> 宋诗), and stops as soon as
        enough candidate pairs carry two or more distinct authors. Nothing is
        synthesized: every entry is a real clause with its author, title and
        searchable fingerprint.
        """
        aliases = [a for a in self.aliases.get(concept_id, []) if a]
        if not aliases or not SOURCE.exists():
            return {}
        candidates = {(r['a_id'], r['b_id']) for r in self.db.execute(
            'SELECT a_id, b_id FROM cooccurrence_pairs WHERE window=\'clause\''
            ' AND (a_id=? OR b_id=?) AND support BETWEEN 15 AND 99 AND npmi>0',
            (concept_id, concept_id))}
        if not candidates:
            return {}
        try:
            corpus = open_readonly(SOURCE)
        except sqlite3.Error:
            return {}
        try:
            entries, pair_authors, seen = [], defaultdict(set), set()
            for dynasty, genre, _ in CORPUS_GROUPS:
                sql = ('SELECT fingerprint, title, author, body FROM works'
                       ' WHERE dynasty=? AND genre=? AND (' +
                       ' OR '.join('instr(body, ?)>0' for _ in aliases) + ') LIMIT ?')
                params = (dynasty, genre, *aliases, CORPUS_WORK_LIMIT)
                for fingerprint, title, author, body in corpus.execute(sql, params):
                    for clause in SPLIT.split(body):
                        clause = clause.strip()
                        if not clause or (fingerprint, clause) in seen:
                            continue
                        ids = self._ids(clause)
                        if concept_id not in ids:
                            continue
                        seen.add((fingerprint, clause))
                        entries.append((ids, dict(sentence=clause, author=author,
                                                  title=title, fingerprint=fingerprint)))
                        for pair in itertools.combinations(sorted(ids), 2):
                            if concept_id in pair:
                                pair_authors[pair].add(self.key(author))
                # Two covered candidate pairs are enough to produce a ranked,
                # multi-author fallback without reading later, larger groups.
                if sum(1 for pair in candidates if len(pair_authors.get(pair, ())) >= 2) >= 2:
                    break
        finally:
            corpus.close()
        return {concept_id: entries} if entries else {}

    def cliche(self, text, limit=5):
        matches, warnings, core = [], {}, set()
        for trie, kind in ((self.image_trie, 'imagery'), (self.verb_trie, 'verb')):
            for cid, start, end in self._matches(text, trie):
                matches.append(dict(kind=kind, concept_id=cid, term=self.labels[cid],
                                    surface=text[start:end], start=start, end=end))
                if kind == 'imagery':
                    core.add(cid)
        # Both members must occur in the same draft clause, as in mining.
        for clause_index, clause in enumerate(SPLIT.split(text)):
            ids = self._ids(clause)
            if len(ids) < 2:
                continue
            marks = ','.join('?' for _ in ids)
            rows = self.db.execute('SELECT * FROM cooccurrence_pairs WHERE window=\'clause\''
                                   f' AND a_id IN ({marks}) AND b_id IN ({marks})'
                                   ' AND support>=100', tuple(sorted(ids)) * 2)
            for row in rows:
                r = dict(row)
                key = (r['a_id'], r['b_id'])
                if key not in warnings:
                    r.update(layer='STATISTICAL_HINT', reason='clause_support>=100', draft_clause_indices=[])
                    warnings[key] = r
                warnings[key]['draft_clause_indices'].append(clause_index)
        return dict(text=text, matches=sorted(matches, key=lambda m: (m['start'], m['kind'])),
                    warnings=sorted(warnings.values(), key=lambda r: (-r['support'], r['id']))[:limit],
                    recommendations=self._recommend(core, limit),
                    frequency_rule={'window': 'clause', 'minimum_support': 100}, notice=NOTICE)

    def author(self, name, imagery=None, limit=5):
        p = next((p for p in self.profiles if self.key(name) in
                  {self.key(a) for a in p['aliases'] + [p['author']]}), None)
        if p is None:
            raise ValueError('50家作者档案中没有该作者：' + name)
        result = dict(p)
        result['requested_name'] = name
        # Broad terms such as 舟 are not standalone lexicon concepts; allow
        # explicit substring expansion (扁舟/孤舟/漁舟...), and disclose it.
        cids = set()
        if imagery:
            exact = self.images.get(self.key(imagery))
            cids = {exact} if exact is not None else {
                c['id'] for c in self.concepts
                if any(self.key(imagery) in self.key(a) for a in c['aliases'])}
            if not cids:
                raise ValueError('词表中没有该意象或相关词项：' + imagery)

        def relevant(e):
            return not imagery or bool(cids & self._ids(e['sentence'])) or self.key(imagery) in self.key(e['sentence'])

        features = p['top_imagery']
        pairs = p['distinctive_collocations']
        if imagery:
            features = [f for f in features if self.images.get(self.key(f['imagery'])) in cids]
            pairs = [r for r in pairs if any(self.images.get(self.key(r[k])) in cids for k in ('a', 'b'))]
        result['top_imagery'] = features[:limit]
        result['distinctive_collocations'] = pairs[:limit]
        result['representative_examples'] = [e for e in p['representative_examples'] +
                                             [f['example'] for f in features] if relevant(e)][:limit]
        aliases = {self.key(a) for a in p['aliases'] + [p['author']]}
        result['expression_candidates'] = [dict(r) for r in self.db.execute('SELECT * FROM expression_candidates')
                                           if self.key(r['author']) in aliases and relevant(r)][:limit]
        result['imagery'] = imagery
        result['matched_imagery'] = [self.labels[cid] for cid in sorted(cids)]
        result['coverage_note'] = '篇数为源库录文数；特征与搭配仅筛档案已保存的Top15，句例为蓄水池样本，空结果不等于全库无此用法。'
        return result

    def pivot(self, form, word=None, role='pivot', limit=5):
        forms = {self.key(r[0]): r[0] for r in self.db.execute('SELECT DISTINCT approximate_form FROM expression_distribution')}
        actual_form = forms.get(self.key(form), form)
        if role not in ('pivot', 'opening', 'ending'):
            raise ValueError('role必须为pivot、opening或ending')
        # Opening/ending distributions have no word dimension. Filtering their
        # samples by word must never masquerade as full-corpus word counts.
        if word and role != 'pivot':
            raise ValueError('--word仅适用于--role pivot；起结句统计没有词项维度')
        rows = [dict(r) for r in self.db.execute(
            'SELECT * FROM expression_distribution WHERE approximate_form=? AND role=?', (actual_form, role))]
        if word:
            rows = [r for r in rows if self.key(r['pivot']) == self.key(word)]
        grouped = {}
        for r in rows:
            group = grouped.setdefault(r['pivot'], dict(word=r['pivot'], denominator=r['denominator'],
                counts=dict(opening=0, middle=0, ending=0), proportions=dict(opening=0.0, middle=0.0, ending=0.0)))
            group['counts'][r['position']] = r['count']
            group['proportions'][r['position']] = r['proportion']
        examples = [dict(r) for r in self.db.execute(
            'SELECT * FROM expression_candidates WHERE approximate_form=? AND role=? ORDER BY id', (actual_form, role))
                    if not word or self.key(r['pivot']) == self.key(word)][:limit]
        return dict(form=actual_form, role=role, requested_word=word,
                    distributions=sorted(grouped.values(), key=lambda g: (-g['denominator'], g['word'])),
                    examples=examples, denominator_unit='pivot_token_occurrences' if role == 'pivot' else 'works_of_approximate_form',
                    coverage_note='统计为全库；句例为分体裁及角色蓄水池样本；枢纽词为字面线索，体裁未经声律核验。')

    def imagery(self, term, limit=5):
        cid = self.concept(term)
        result = decoded(self.db.execute('SELECT * FROM imagery_stats WHERE concept_id=?', (cid,)).fetchone())
        result['requested_term'] = term
        result['aliases'] = self.aliases[cid]
        result['top_authors'] = result['top_authors'][:5]
        result['position_denominator'] = result['total_occurrences']
        result['position_unit'] = 'imagery_occurrences'
        result['collocations'] = [dict(r) for r in self.db.execute(
            'SELECT * FROM cooccurrence_pairs WHERE window=\'clause\' AND (a_id=? OR b_id=?)'
            ' ORDER BY npmi DESC,support DESC,id LIMIT 5', (cid, cid))]
        recommendations = self._recommend({cid}, limit)
        if not recommendations:
            # Same precedence as cliche: novel_collocations first, then real
            # co-occurrence pairs; only when the distilled evidence pool cannot
            # supply two authors do we read the source corpus for genuine clauses.
            extra = self._corpus_evidence(cid)
            if extra:
                recommendations = self._recommend({cid}, limit, extra=extra,
                                                  scope='source_corpus_lookup')
        result['novel_collocations'] = recommendations
        result['notice'] = NOTICE
        return result

    def query(self, command, **kwargs):
        if command not in ('cliche', 'author', 'pivot', 'imagery'):
            raise ValueError('未知子命令：' + command)
        if kwargs.get('limit', 5) < 1:
            raise ValueError('limit必须为正整数')
        start = time.perf_counter()
        data = getattr(self, command)(**kwargs)
        return dict(command=command, layer='STATISTICAL_HINT', data=data,
                    elapsed_seconds=round(time.perf_counter() - start, 6))


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    c = sub.add_parser('cliche')
    c.add_argument('--text', required=True)
    a = sub.add_parser('author')
    a.add_argument('--name', required=True)
    a.add_argument('--imagery')
    v = sub.add_parser('pivot')
    v.add_argument('--form', required=True)
    v.add_argument('--word')
    v.add_argument('--role', choices=('pivot', 'opening', 'ending'), default='pivot')
    i = sub.add_parser('imagery')
    i.add_argument('--term', required=True)
    for s in (c, a, v):
        s.add_argument('--limit', type=int, default=5)
    return p


def main(argv=None):
    # Explicit UTF-8 even with a Windows console/redirected stdout.
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    args = vars(parser().parse_args(argv))
    command = args.pop('command')
    start = time.perf_counter()
    try:
        with QueryEngine() as engine:
            result = engine.query(command, **args)
        result['elapsed_seconds'] = round(time.perf_counter() - start, 6)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(json.dumps(dict(command=command, error=str(exc)), ensure_ascii=False))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
