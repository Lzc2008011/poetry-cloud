"""WP-A: descriptive, single-pass corpus mining (Python 3.10+, stdlib only).

Run from any directory. All outputs are confined to this script's directory.
No global traditional/simplified conversion and no aesthetic inference.
"""
from __future__ import annotations

import csv
import heapq
import itertools
import json
import math
import random
import re
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent.parent / 'corpus' / 'wenxin.sqlite3'
EXPECTED = 332867
SPLIT = re.compile(r'[，。！？；、,!?;\n\r]+')
HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]')
# Explicit orthographic aliases, rather than a lossy global conversion.
VERB_WORDS = '''看 望 見/见 聞/闻 聽/听 啼 鳴/鸣 飛/飞 落 流 照 映 吹 搖/摇 飄/飘 生 死 開/开 謝/谢 歸/归 去 來/来 行 走 坐 臥/卧 立 登 上 下 入 出 過/过 渡 送 迎 留 別/别 逢 尋/寻 覓/觅 采 折 攀 倚 憑/凭 飲/饮 酌 醉 歌 舞 吟 笑 哭 泣 愁 思 憶/忆 夢/梦 念 憐/怜 愛/爱 恨 問/问 語/语 書/书 讀/读 寫/写 寄 抱 攜/携 拂 掃/扫 洗 眠 宿 穿'''.split()
PIVOT_WORDS = '忽 卻/却 猶/犹 空 獨/独 唯 豈/岂 何當/何当 不知 爭知/争知 休道 莫道 回首 凝眸'.split()
AUTHOR_WORDS = '''李白 杜甫 白居易 王維/王维 孟浩然 王昌齡/王昌龄 張籍/张籍 高適/高适 岑參/岑参 王勃 駱賓王/骆宾王 陳子昂/陈子昂 賀知章/贺知章 張九齡/张九龄 張若虛/张若虚 韋應物/韦应物 劉長卿/刘长卿 韓愈/韩愈 柳宗元 劉禹錫/刘禹锡 孟郊 賈島/贾岛 李賀/李贺 杜牧 李商隱/李商隐 溫庭筠/温庭筠 韋莊/韦庄 羅隱/罗隐 皮日休 陸龜蒙/陆龟蒙 蘇軾/苏轼 蘇轍/苏辙 黄庭堅/黃庭堅/黄庭坚 歐陽修/欧阳修 王安石 梅堯臣/梅尧臣 曾鞏/曾巩 陸游/陆游 楊萬里/杨万里 范成大 尤袤 朱熹 辛棄疾/辛弃疾 李清照 柳永 秦觀/秦观 周邦彥/周邦彦 晏殊 晏幾道/晏几道 姜夔'''.split()
GROUPS = ('唐诗', '宋诗', '宋词')
FORMS = ('五绝', '七绝', '五律', '七律', '宋词')


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def open_source(path=SOURCE):
    """Never opens the corpus in write mode, including fallback."""
    uri = Path(path).resolve().as_uri()
    try:
        conn = sqlite3.connect(uri + '?mode=ro&immutable=1', uri=True)
        conn.execute('SELECT 1 FROM works LIMIT 1').fetchone()
    except sqlite3.Error:
        if 'conn' in locals():
            conn.close()
        conn = sqlite3.connect(uri + '?mode=ro', uri=True)
    conn.execute('PRAGMA query_only=ON')
    return conn


class Trie:
    def __init__(self, entries):
        self.root = {}
        for word, value in entries:
            node = self.root
            for char in word:
                node = node.setdefault(char, {})
            if None in node and node[None] != value:
                raise ValueError('alias collision: ' + word)
            node[None] = value

    def match(self, text):
        """Leftmost longest, non-overlapping; yields (id,start,end)."""
        i, n, root = 0, len(text), self.root
        while i < n:
            node, j, best = root, i, None
            while j < n and text[j] in node:
                node = node[text[j]]
                j += 1
                if None in node:
                    best = (node[None], i, j)
            if best is None:
                i += 1
            else:
                yield best
                i = best[2]


def word_trie(words, offset=0):
    return Trie((alias, offset + i) for i, word in enumerate(words)
                for alias in word.split('/'))


def split_clauses(body):
    return [s.strip() for s in SPLIT.split(body) if s.strip()]


def approximate_form(genre, clauses):
    if genre == '词':
        return '宋词'
    lengths = [len(HAN.findall(s)) for s in clauses]
    return {(4, 5): '五绝', (4, 7): '七绝', (8, 5): '五律',
            (8, 7): '七律'}.get((len(lengths), lengths[0] if lengths else 0), '其他诗') if len(set(lengths)) == 1 else '其他诗'


def position(index, count):
    # A one-clause fragment is an opening, never counted twice.
    return 'opening' if index == 0 else 'ending' if index == count - 1 else 'middle'


def association(support, marginal_a, marginal_b, windows):
    pmi = math.log2(support * windows / (marginal_a * marginal_b))
    denominator = -math.log2(support / windows)
    return support / marginal_a, support / marginal_b, pmi, pmi / denominator if denominator else 0.0


def log_odds(hit, total, background_hit, background_total):
    return math.log((hit + .5) / (total - hit + .5)) - math.log(
        (background_hit + .5) / (background_total - background_hit + .5))


def make_schema(db):
    db.executescript('''
    CREATE TABLE imagery_stats (
      concept_id INTEGER PRIMARY KEY, imagery TEXT, category TEXT, layer TEXT NOT NULL,
      hit_works INTEGER, total_occurrences INTEGER,
      tang_poetry_hits INTEGER, song_poetry_hits INTEGER, song_ci_hits INTEGER,
      tang_per_10000 REAL, song_poetry_per_10000 REAL, song_ci_per_10000 REAL,
      opening_ratio REAL, middle_ratio REAL, ending_ratio REAL, top_authors_json TEXT);
    CREATE TABLE cooccurrence_pairs (
      id INTEGER PRIMARY KEY, window TEXT, relation TEXT, a_id INTEGER, a TEXT,
      b_id INTEGER, b TEXT, support INTEGER, marginal_a INTEGER, marginal_b INTEGER,
      window_count INTEGER, p_b_given_a REAL, p_a_given_b REAL, pmi REAL, npmi REAL,
      layer TEXT NOT NULL, UNIQUE(window,a_id,b_id));
    CREATE TABLE novel_collocations (
      id INTEGER PRIMARY KEY, window TEXT, a_id INTEGER, a TEXT, b_id INTEGER, b TEXT,
      support INTEGER, author_count INTEGER, npmi REAL, examples_json TEXT,
      layer TEXT NOT NULL);
    CREATE TABLE expression_candidates (
      id INTEGER PRIMARY KEY, approximate_form TEXT, role TEXT, pivot TEXT,
      clause_index INTEGER, clause_count INTEGER, relative_position REAL,
      sentence TEXT, author TEXT, title TEXT, fingerprint TEXT, dynasty TEXT,
      genre TEXT, layer TEXT NOT NULL);
    CREATE TABLE expression_distribution (
      approximate_form TEXT, role TEXT, pivot TEXT, position TEXT,
      count INTEGER, denominator INTEGER, proportion REAL, layer TEXT NOT NULL,
      PRIMARY KEY(approximate_form,role,pivot,position));
    CREATE TABLE author_profiles (
      author TEXT PRIMARY KEY, aliases_json TEXT, observed_names_json TEXT,
      work_count INTEGER, genre_distribution_json TEXT, form_distribution_json TEXT,
      top_imagery_json TEXT, distinctive_collocations_json TEXT,
      representative_examples_json TEXT, layer TEXT NOT NULL);
    CREATE TABLE metadata (key TEXT PRIMARY KEY, value_json TEXT);
    ''')


class Miner:
    def __init__(self, lexicon):
        self.concepts = lexicon['concepts']
        self.n = len(self.concepts)
        self.trie = Trie((a, c['id']) for c in self.concepts for a in c['aliases'])
        self.verbs = word_trie(VERB_WORDS, self.n)
        self.pivots = word_trie(PIVOT_WORDS)
        self.author_aliases = {a: w.split('/')[0] for w in AUTHOR_WORDS for a in w.split('/')}
        self.selected = [w.split('/')[0] for w in AUTHOR_WORDS]
        self.labels = {c['id']: c['name'] for c in self.concepts}
        self.labels.update({self.n+i: w.split('/')[0] for i,w in enumerate(VERB_WORDS)})
        self.total = self.clauses = 0
        self.groups, self.hits, self.occurrences = Counter(), Counter(), Counter()
        self.group_hits, self.positions = defaultdict(Counter), defaultdict(Counter)
        self.author_totals, self.author_hits = Counter(), defaultdict(Counter)
        self.observed = defaultdict(Counter)
        self.profile_genres, self.profile_forms = defaultdict(Counter), defaultdict(Counter)
        self.profile_pairs = defaultdict(Counter)
        self.profile_examples = defaultdict(list)
        self.feature_examples = defaultdict(dict)
        self.group_examples, self.position_examples = {}, {}
        self.marginals = {'clause': Counter(), 'work': Counter()}
        self.pairs = {'clause': Counter(), 'work': Counter()}
        self.pair_examples, self.pair_authors = {}, {}
        self.distribution, self.form_totals = Counter(), Counter()
        self.reservoir, self.seen = defaultdict(list), Counter()
        self.random = random.Random(20261130)

    def keep_expression(self, form, role, pivot, idx, clauses, row):
        fp, dynasty, genre, title, author, _ = row
        sample = (form, role, pivot, idx, len(clauses),
                  idx / (len(clauses)-1) if len(clauses)>1 else 0.,
                  clauses[idx], author, title, fp, dynasty, genre, 'CANDIDATE_EXTRACTION')
        key = (form, role)
        self.seen[key] += 1
        bucket = self.reservoir[key]
        if len(bucket) < 160:
            bucket.append(sample)
        else:
            k = self.random.randrange(self.seen[key])
            if k < len(bucket):
                bucket[k] = sample

    def consume(self, row):
        fp, dynasty, genre, title, raw_author, body = row
        author = self.author_aliases.get(raw_author, raw_author)
        core = author in self.selected
        group = dynasty + genre
        clauses = split_clauses(body)
        form = approximate_form(genre, clauses)
        self.total += 1
        self.groups[group] += 1
        self.author_totals[author] += 1
        self.form_totals[form] += 1
        if core:
            self.observed[author][raw_author] += 1
            self.profile_genres[author][group] += 1
            self.profile_forms[author][form] += 1
        work_images, work_verbs = set(), set()
        for idx, clause in enumerate(clauses):
            self.clauses += 1
            matches = list(self.trie.match(clause))
            images = {m[0] for m in matches}
            verbs = {m[0] for m in self.verbs.match(clause)}
            pos = position(idx, len(clauses))
            evidence = None
            for cid in images:
                if (group,cid) not in self.group_examples or (pos,cid) not in self.position_examples or (core and cid not in self.feature_examples[author]):
                    if evidence is None:
                        evidence = dict(sentence=clause, author=raw_author,title=title,fingerprint=fp)
                    self.group_examples.setdefault((group,cid),evidence)
                    self.position_examples.setdefault((pos,cid),evidence)
                    if core:
                        self.feature_examples[author].setdefault(cid,evidence)
            for cid, _, _ in matches:
                self.occurrences[cid] += 1
                self.positions[cid][pos] += 1
            work_images.update(images)
            work_verbs.update(verbs)
            self.marginals['clause'].update(images | verbs)
            clause_pairs = list(itertools.combinations(sorted(images), 2))
            clause_pairs.extend(itertools.product(sorted(images), sorted(verbs)))
            self.pairs['clause'].update(clause_pairs)
            # Evidence retained only for rare imagery pairs; discarded above support 25.
            for pair in itertools.combinations(sorted(images), 2):
                support = self.pairs['clause'][pair]
                if support <= 25:
                    self.pair_authors.setdefault(pair, set()).add(author)
                    examples = self.pair_examples.setdefault(pair, [])
                    if len(examples) < 2 and all(e['fingerprint'] != fp for e in examples):
                        examples.append(dict(sentence=clause, author=raw_author,
                                             title=title, fingerprint=fp))
                elif support == 26:
                    self.pair_authors.pop(pair, None)
                    self.pair_examples.pop(pair, None)
            if core:
                self.profile_pairs[author].update(clause_pairs)
                # Prefer rich lines, with deterministic diverse works.
                examples = self.profile_examples[author]
                quality = len(images)
                if images and all(e[1]['fingerprint'] != fp for e in examples):
                    item = (quality, dict(sentence=clause, author=raw_author,
                                          title=title, fingerprint=fp))
                    if len(examples) < 3:
                        examples.append(item)
                    elif quality > min(e[0] for e in examples):
                        examples[min(range(3), key=lambda k: examples[k][0])] = item
            if form in FORMS:
                if idx == 0:
                    self.distribution[(form,'opening','',pos)] += 1
                    self.keep_expression(form,'opening','',idx,clauses,row)
                if idx == len(clauses)-1:
                    self.distribution[(form,'ending','','ending')] += 1
                    self.keep_expression(form,'ending','',idx,clauses,row)
                for pid, _, _ in self.pivots.match(clause):
                    pivot = PIVOT_WORDS[pid].split('/')[0]
                    self.distribution[(form,'pivot',pivot,pos)] += 1
                    self.keep_expression(form,'pivot',pivot,idx,clauses,row)
        self.hits.update(work_images)
        self.group_hits[group].update(work_images)
        self.author_hits[author].update(work_images)
        self.marginals['work'].update(work_images | work_verbs)
        self.pairs['work'].update(itertools.combinations(sorted(work_images),2))
        self.pairs['work'].update(itertools.product(sorted(work_images),sorted(work_verbs)))

    def write(self, db):
        tops = defaultdict(list)
        for author, counts in self.author_hits.items():
            total = self.author_totals[author]
            if total >= 30:
                for cid, count in counts.items():
                    tops[cid].append((count, author, total))
        for c in self.concepts:
            cid = c['id']
            occ = self.occurrences[cid]
            top = [dict(author=a, hit_works=h, total_works=t, coverage=h/t)
                   for h,a,t in sorted(tops[cid],key=lambda x:(-x[0],x[1]))[:5]]
            counts = [self.group_hits[g][cid] for g in GROUPS]
            rates = [10000*h/self.groups[g] if self.groups[g] else 0 for h,g in zip(counts,GROUPS)]
            db.execute('INSERT INTO imagery_stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (cid,c['name'],c['category'],'DESCRIPTIVE_STATISTICS',self.hits[cid],occ,
                        *counts,*rates,*(self.positions[cid][p]/occ if occ else 0
                                       for p in ('opening','middle','ending')),dumps(top)))
        for window, threshold, windows in [('clause',15,self.clauses),('work',30,self.total)]:
            batch = []
            for (a,b), support in sorted(self.pairs[window].items()):
                if support < threshold:
                    continue
                ma, mb = self.marginals[window][a], self.marginals[window][b]
                metrics = association(support,ma,mb,windows)
                batch.append((window,'imagery_imagery' if b<self.n else 'imagery_verb',
                              a,self.labels[a],b,self.labels[b],support,ma,mb,windows,
                              *metrics,'DESCRIPTIVE_ASSOCIATION'))
                if len(batch)>=10000:
                    db.executemany('INSERT INTO cooccurrence_pairs VALUES (NULL,'+','.join('?'*15)+')',batch)
                    batch.clear()
            db.executemany('INSERT INTO cooccurrence_pairs VALUES (NULL,'+','.join('?'*15)+')',batch)
        for (a,b), authors in sorted(self.pair_authors.items()):
            support = self.pairs['clause'][a,b]
            npmi = association(support,self.marginals['clause'][a],self.marginals['clause'][b],self.clauses)[3]
            if 5<=support<=25 and len(authors)>=4 and npmi>=.25:
                db.execute('INSERT INTO novel_collocations VALUES (NULL,?,?,?,?,?,?,?,?,?,?)',
                           ('clause',a,self.labels[a],b,self.labels[b],support,len(authors),npmi,
                            dumps(self.pair_examples[a,b]),'CANDIDATE_EXTRACTION'))
        for bucket in self.reservoir.values():
            db.executemany('INSERT INTO expression_candidates VALUES (NULL,'+','.join('?'*13)+')',bucket)
        pivot_totals = Counter()
        for (form,role,pivot,pos),count in self.distribution.items():
            pivot_totals[form,role,pivot] += count
        for (form,role,pivot,pos),count in sorted(self.distribution.items()):
            denominator = pivot_totals[form,role,pivot] if role=='pivot' else self.form_totals[form]
            db.execute('INSERT INTO expression_distribution VALUES (?,?,?,?,?,?,?,?)',
                       (form,role,pivot,pos,count,denominator,count/denominator,'DESCRIPTIVE_STATISTICS'))
        for author in self.selected:
            total = self.author_totals[author]
            features = []
            for cid,h in self.author_hits[author].items():
                lift = log_odds(h,total,self.hits[cid]-h,self.total-total)
                features.append(dict(imagery=self.labels[cid],hit_works=h,
                                     coverage=h/total,log_odds_lift=lift,
                                     example=self.feature_examples[author][cid]))
            features.sort(key=lambda e:(-e['log_odds_lift'],-e['hit_works'],e['imagery']))
            pairs = []
            for (a,b),support in self.profile_pairs[author].items():
                if support < 3:
                    continue
                global_support = self.pairs['clause'][a,b]
                # Share of pair occurrences / author's share of all works.
                enrichment = (support/global_support)/(total/self.total)
                pairs.append(dict(a=self.labels[a],b=self.labels[b],support=support,
                                  global_support=global_support,enrichment_per_work=enrichment))
            pairs.sort(key=lambda e:(-e['enrichment_per_work'],-e['support'],e['a'],e['b']))
            aliases = next(w.split('/') for w in AUTHOR_WORDS if w.split('/')[0]==author)
            db.execute('INSERT INTO author_profiles VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (author,dumps(aliases),dumps(self.observed[author]),total,
                        dumps(self.profile_genres[author]),dumps(self.profile_forms[author]),
                        dumps(features[:15]),dumps(pairs[:15]),
                        dumps([e[1] for e in self.profile_examples[author]]),'DESCRIPTIVE_AUTHOR_PROFILE'))


def export_tsv(db):
    tables = ('imagery_stats','cooccurrence_pairs','novel_collocations',
              'expression_candidates','expression_distribution','author_profiles')
    counts = {}
    for table in tables:
        cursor = db.execute('SELECT * FROM '+table)
        with (HERE/(table+'.tsv')).open('w',encoding='utf-8',newline='') as out:
            writer = csv.writer(out,delimiter='\t',lineterminator='\n')
            writer.writerow([d[0] for d in cursor.description])
            count = 0
            for row in cursor:
                writer.writerow(row)
                count += 1
        counts[table] = count
    return counts


def research_findings(db, miner):
    """Five reproducible leads, each with literal corpus evidence."""
    db.row_factory = sqlite3.Row
    findings = []
    row = db.execute('SELECT * FROM imagery_stats WHERE song_ci_hits>=100 AND tang_poetry_hits>=30 ORDER BY song_ci_per_10000 / tang_per_10000 DESC LIMIT 1').fetchone()
    findings.append(dict(kind='genre_coverage',text=f"“{row['imagery']}”在宋词每万篇覆盖{row['song_ci_per_10000']:.2f}，唐诗为{row['tang_per_10000']:.2f}，比值{row['song_ci_per_10000']/row['tang_per_10000']:.2f}；可比较词与诗的表达语境。",examples=[miner.group_examples['宋词',row['concept_id']]]))
    row = db.execute('SELECT * FROM imagery_stats WHERE hit_works>=100 AND opening_ratio>0 ORDER BY ending_ratio/opening_ratio DESC LIMIT 1').fetchone()
    findings.append(dict(kind='position',text=f"“{row['imagery']}”出现{row['total_occurrences']}次，结句占{row['ending_ratio']:.2%}、起句占{row['opening_ratio']:.2%}；可精读它在收束语意中的实际作用。",examples=[miner.position_examples['ending',row['concept_id']]]))
    pair = db.execute('SELECT * FROM novel_collocations ORDER BY npmi DESC, support DESC LIMIT 1').fetchone()
    if pair:
        findings.append(dict(kind='rare_pair',text=f"分句搭配“{pair['a']}—{pair['b']}”：support={pair['support']}，跨{pair['author_count']}位作者，NPMI={pair['npmi']:.4f}；可精读其语境差异，不能据此认定艺术新颖。",examples=json.loads(pair['examples_json'])))
    for author in ('李白','李清照'):
        profile = db.execute('SELECT * FROM author_profiles WHERE author=?',(author,)).fetchone()
        features = json.loads(profile['top_imagery_json'])
        if not features:
            continue
        feature = features[0]
        findings.append(dict(kind='author_profile',text=f"{author}计{profile['work_count']}篇；文档频率 log-odds 提升度首位为“{feature['imagery']}”（命中{feature['hit_works']}篇，提升度{feature['log_odds_lift']:.4f}），可据原句复核其题材与用法。",examples=[feature['example']]))
    db.row_factory = None
    return findings[:5]


def main():
    started = time.perf_counter()
    lexicon = json.loads((HERE/'imagery_lexicon.json').read_text(encoding='utf-8'))
    miner = Miner(lexicon)
    assert len(miner.selected)==50 and len(set(miner.selected))==50
    print(f'WP-A scan: {len(miner.concepts)} concepts, {len(VERB_WORDS)} verbs',flush=True)
    source = open_source()
    try:
        # The only full source traversal. No pre-count or subsequent corpus queries.
        for row in source.execute('SELECT fingerprint,dynasty,genre,title,author,body FROM works'):
            miner.consume(row)
            if miner.total%25000==0:
                print(f'{miner.total:,} works; {time.perf_counter()-started:.1f}s',flush=True)
    finally:
        source.close()
    scan_seconds = time.perf_counter()-started
    if miner.total != EXPECTED:
        raise RuntimeError(f'Expected {EXPECTED} works, scanned {miner.total}')
    target = HERE/'wenxin_knowledge.sqlite3'
    # Build beside the final output, so a failed rerun cannot destroy the last result.
    temporary = HERE/'wenxin_knowledge.build.sqlite3'
    if temporary.exists():
        temporary.unlink()
    db = sqlite3.connect(temporary)
    try:
        make_schema(db)
        miner.write(db)
        db.executescript('CREATE INDEX pairs_rank ON cooccurrence_pairs(window,relation,npmi DESC); CREATE INDEX expression_source ON expression_candidates(fingerprint);')
        counts = export_tsv(db)
        findings = research_findings(db, miner)
        manifest = dict(version='1.0',status='COMPLETE',created_utc=datetime.now(timezone.utc).isoformat(),
                        source='corpus/wenxin.sqlite3',source_access='mode=ro&immutable=1; fallback mode=ro; query_only=ON',
                        full_source_passes=1,work_count=miner.total,clause_count=miner.clauses,
                        corpus_groups=dict(miner.groups),approximate_forms=dict(miner.form_totals),
                        concept_count=miner.n,category_count=len(lexicon['categories']),verb_count=len(VERB_WORDS),
                        scan_seconds=round(scan_seconds,3),table_rows=counts,
                        parameters=dict(clause_min_support=15,work_min_support=30,novel_min_support=5,
                                        novel_max_support=25,novel_min_authors=4,novel_min_npmi=.25,
                                        expression_reservoir_per_form_role=160,random_seed=20261130),
                        definitions=dict(support='number of windows containing both types, at most once per window',
                                         windows='all nonempty clauses / all works, including windows without lexicon hits',
                                         imagery_position='occurrence-weighted; first/last clause, remaining middle; one-clause fragment opening only',
                                         top_authors='ranked by imagery hit works; authors with total works >=30',
                                         author_log_odds='Jeffreys 0.5 smoothed document Bernoulli log odds versus all other authors; observed imagery only',
                                         distinctive_pairs='author share of clause pair occurrences divided by author share of corpus works; >=3 occurrences',
                                         expression_sample='seeded reservoir within approximate form x role; pivot tokens are lexical cues, not verified rhetorical turns'),
                        findings=findings)
        assert counts['imagery_stats']==537
        assert counts['cooccurrence_pairs']>=5000
        assert counts['expression_candidates']>=1500
        assert counts['author_profiles']==50
        missing = db.execute('SELECT author FROM author_profiles WHERE work_count=0').fetchall()
        if missing:
            raise RuntimeError(f'Missing author aliases: {missing}')
        manifest['elapsed_seconds'] = round(time.perf_counter()-started,3)
        db.execute('INSERT INTO metadata VALUES (?,?)',('manifest',dumps(manifest)))
        db.commit()
    finally:
        db.close()
    temporary.replace(target)
    (HERE/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    lines = ['# WP-A 全量语料挖掘简报','',
             f"实扫 **{miner.total:,} 篇**、**{miner.clauses:,} 个分句**；扫描 {scan_seconds:.3f} 秒，含建库与 TSV 导出 {manifest['elapsed_seconds']:.3f} 秒。",
             f"分层：{dumps(dict(miner.groups))}。537 个意象概念、14 大类；{len(VERB_WORDS)} 个显式古典实动词词项。",'',
             '## 成果表','', '| 表 | 行数 |','|---|---:|']
    lines += [f'| {t} | {n:,} |' for t,n in counts.items()]
    lines += ['', '## 五个值得文学精读的数据线索','']
    for i,finding in enumerate(findings,1):
        lines.append(f"{i}. {finding['text']}")
        for e in finding['examples']:
            lines.append(f"   - {e['author']}《{e['title']}》：“{e['sentence']}”。fingerprint=`{e['fingerprint']}`")
    lines += ['', '## 方法、分层与统计偏差','',
              '- 所有结果都是字面匹配统计或候选提取，绝不把统计高频、PMI、作者提升度当成审美规律。候选仍需文学精读。',
              '- 语料只读、单遍访问 works；源库本身的去重和文本质量未重新校勘。332,867 为独立 fingerprint 录文数，不等于历史实际创作总量。',
              '- 唐诗、宋诗、宋词体量悬殊；覆盖率以各层全部录文为分母，每万篇计算。作者 log-odds 背景为其他全部作者，受时代、体裁、存诗数量影响。',
              '- Trie 左起最长非重叠匹配；仅合并词典显式异体，长词会遮蔽短词。单字月、酒等有歧义；实景、专名、典故、曲牌、否定与引用均未消歧。动词独立匹配，可能落在名词或专名内部。',
              '- 分句按逗号、句号、问叹号、分号、顿号及换行切开；分句不等于完整诗行。单分句残篇意象句位计起句；起句/中段/结句以出现次数计算，非命中篇数。',
              '- 五绝/七绝/五律/七律仅按四/八分句且各句五/七汉字近似分类，未核声律、组诗与标点；词统一归宋词。expression_distribution 是全量计数，候选为固定随机种子的分层蓄水池样本。',
              '- P(B|A)=support/A窗数，PMI=log2(support×总窗数/(A窗数×B窗数))，NPMI=PMI/(-log2(support/总窗数))。包含没有词典命中的窗口；两窗种的 support 不可直接混比。',
              '- 新颖搭配仅筛同分句意象对：support 5–25、至少4位作者、NPMI≥0.25；“新颖”仅为候选标签，未查前代用例。独特搭配按作者共现占比/作者篇数占比排序，会受篇幅影响。',
              '- 名家繁简体仅按显式名单归并；其他作者保留源名，罕见异体仍可能拆分。Top 5 作者按命中篇数排序，非专属性排序。',
              '- 忽、却、犹等仅作枢纽词候选；计数按词项出现，不能自动认定发生转折。引文保持源库文字，不自动校正讹字。',
              '- TSV 为各成果表完整导出；JSON 单元格保留作者、题名及 fingerprint，供复核。', '']
    (HERE/'summary.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({k:manifest[k] for k in ('work_count','elapsed_seconds','table_rows')},ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
