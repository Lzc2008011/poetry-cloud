"""Contract and real-corpus tests; run with python -B -m unittest discover -s poetry-cloud."""
import json
from collections import Counter
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common import (Corpus, prosody, expand_cue, parse_cues, resolve_form, title_key,
                    VARIANT_GROUPS)
from cento_search import (search, pareto_front, repeated_chars, repeat_allowed, objectives,
                          season_time_conflict, line_signature, cue_exempt_pairs,
                          build_theme, off_topic_domains, off_topic_terms, scene_domains,
                          imagery_categories, theme_coherence, closing_connection,
                          LEXICON_CONCEPTS, CATEGORY_TERMS)

import lianzi
from lianzi import explore
from lineage import Lineage
import tournament


class Contracts(unittest.TestCase):
    def test_pareto_keeps_tradeoffs_not_weighted_winner(self):
        rows = [(1, 0, 1, 0), (0, 1, 0, 1), (0, 0, 0, 0)]
        self.assertEqual(pareto_front(rows, key=lambda x: x), rows[:2])

    def test_common_variants_are_query_only(self):
        self.assertIn('歸', expand_cue('归'))
        self.assertIn('風', expand_cue('风'))

    def test_extended_query_variants(self):
        pairs = {(g[0], c) for g in VARIANT_GROUPS for c in g[1:] if c != g[0]}
        self.assertGreaterEqual(len(pairs), 250)
        for simple, traditional in [('阶', '階'), ('灯', '燈'), ('摇', '搖'), ('临', '臨'),
                                    ('灭', '滅'), ('馆', '館'), ('铃', '鈴'), ('窗', '牕'),
                                    ('发', '發'), ('发', '髮'), ('叹', '歎'), ('叹', '嘆'),
                                    ('花', '華'), ('华', '華'), ('馀', '余')]:
            with self.subTest(simple=simple, traditional=traditional):
                self.assertIn(traditional, expand_cue(simple))
                self.assertIn(simple, expand_cue(traditional))
        self.assertLessEqual(len(expand_cue('发叹钟花绿发叹钟')), 65)

    def test_all_22_tunes_and_bilingual_title_keys(self):
        # poetry-cloud resolves every concrete tune in form/patterns.json; the
        # short name is accepted only when the variant is unique.
        self.assertEqual(len(prosody.PATTERNS), 22)
        for name in prosody.PATTERNS:
            with self.subTest(name=name):
                resolved, book, variants = resolve_form(name)
                self.assertEqual(resolved, name if '/' in name else resolved)
                self.assertIn(name, variants)
                self.assertIn(book, prosody.BOOKS)
        self.assertEqual(resolve_form('临江仙')[0], '临江仙/贺铸体')
        self.assertEqual(resolve_form('水调歌头')[0], '水调歌头/苏轼体')
        self.assertEqual(title_key('楓橋夜泊'), title_key('枫桥夜泊'))
        self.assertEqual(title_key('山居秋暝'), '山居秋暝')
        self.assertEqual(title_key(' 山居 秋暝 '), title_key('山居秋暝'))

    def test_season_time_conflict_filter(self):
        self.assertTrue(season_time_conflict([{'text': '春風桃李花'},
                                              {'text': '寒雪滿山'}]))
        # One attested original line may itself juxtapose the two hints.
        self.assertFalse(season_time_conflict([{'text': '春雪滿山'}]))
        self.assertTrue(season_time_conflict([{'text': '朝辭白帝彩雲間'},
                                              {'text': '夜半鐘聲到客船'}]))
        # Dynasty/court 朝 and 知曉 are masked, so they are not daytime hints.
        self.assertEqual(line_signature('南朝四百八十寺')[1], frozenset())
        self.assertEqual(line_signature('不曉得')[1], frozenset())
        self.assertEqual(line_signature('朝辭白帝彩雲間')[1], frozenset({'晝'}))
        from common import parse_cues
        self.assertIn(frozenset(('春', '冬')), cue_exempt_pairs(parse_cues('春,雪')))
        # Explicit locked lines that supply both sides exempt the pair.
        self.assertIn(frozenset(('晝', '夜')),
                      __import__('cento_search').lines_exempt_pairs(
                          [{'text': '朝辭白帝'}, {'text': '夜半鐘聲'}]))

    def test_lianzi_mining_hint(self):
        def rows(texts):
            return [{'id': i, 'text': text} for i, text in enumerate(texts, 1)]

        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            database = Path(temp) / 'mining.sqlite3'
            connection = sqlite3.connect(database)
            connection.executescript('''
                CREATE TABLE cooccurrence_pairs (
                    a TEXT, b TEXT, support INTEGER, marginal_a INTEGER, marginal_b INTEGER,
                    pmi REAL, npmi REAL, relation TEXT, window TEXT);
                CREATE TABLE novel_collocations (
                    a TEXT, b TEXT, support INTEGER, author_count INTEGER, npmi REAL,
                    examples_json TEXT, window TEXT);
            ''')
            connection.execute(
                "INSERT INTO cooccurrence_pairs VALUES ('清','月',120,2000,3000,1.5,0.2,'imagery_verb','clause')")
            connection.execute(
                "INSERT INTO novel_collocations VALUES ('清','間',6,5,0.31,?, 'clause')",
                (json.dumps([{'sentence': '明月清間照', 'author': '甲'}], ensure_ascii=False),))
            connection.commit()
            connection.close()
            lianzi.imagery_terms.cache_clear()
            with patch('lianzi.MINING_DB', database), patch('lianzi.MINING_LEXICON',
                                                            Path(temp) / 'missing.json'), \
                    patch('lianzi.Corpus') as adapter:
                corpus = adapter.return_value.__enter__.return_value
                corpus.record.side_effect = lambda row: {'line': row['text'], 'line_id': row['id']}
                corpus.rows.side_effect = [rows(['明月清間照', '明月澄間照']), [], []]
                result = explore('明月松間照', 3, tone='平', top_k=1)
                hints = [item['mining_hint'] for group in result['groups'].values()
                         for item in group]
                self.assertTrue(any(hint for hint in hints))
                hit = next(hint for hint in hints if hint)
                self.assertEqual(hit['layer'], 'STATISTICAL_HINT')
                self.assertTrue(hit['familiar_collocation'])
                self.assertTrue(hit['novel_collocation'])
                self.assertTrue(any(row['a'] == '清' for row in hit['familiar']))
                self.assertIn('月', hit['context_terms'])
            with patch('lianzi.MINING_DB', Path(temp) / 'absent.sqlite3'), \
                    patch('lianzi.Corpus') as adapter:
                corpus = adapter.return_value.__enter__.return_value
                corpus.record.side_effect = lambda row: {'line': row['text'], 'line_id': row['id']}
                corpus.rows.side_effect = [rows(['明月清間照']), [], []]
                result = explore('明月松間照', 3, tone='平', top_k=1)
                self.assertTrue(result['groups'])
                self.assertTrue(all(item['mining_hint'] is None
                                    for group in result['groups'].values() for item in group))
            with patch('lianzi.Corpus') as adapter:
                corpus = adapter.return_value.__enter__.return_value
                corpus.record.side_effect = lambda row: {'line': row['text'], 'line_id': row['id']}
                corpus.rows.side_effect = [rows(['明月清間照']), [], []]
                result = explore('明月松間照', 3, tone='平', top_k=1, mining_hint=False)
                self.assertTrue(result['groups'])
                self.assertTrue(all('mining_hint' not in item
                                    for group in result['groups'].values() for item in group))

    def test_tournament_elite_preservation_and_revision_guard(self):
        poems = {
            'D1_clean': '白日依山盡\n黃河入海流\n欲窮千里目\n更上一層樓',
            'D2_gated': '空山新雨後\n天氣晚來秋\n明月松間照\n清泉石上流',
            'R1_surgical': '白日依山盡\n黃河入海流\n欲窮千里目\n更上最高樓',
        }
        pool = {'task_id': 'elite-case', 'form': '五绝', 'forbidden_chars': ['雪'],
                'forbidden_terms': [], 'candidates': [
                    {'id': 'D1_clean', 'role': 'D1_clean', 'text': poems['D1_clean']},
                    {'id': 'D2_gated', 'role': 'D2_gated', 'text': poems['D2_gated']},
                    {'id': 'R1_surgical', 'role': 'R1_surgical', 'parent_id': 'D1_clean',
                     'text': poems['R1_surgical']},
                    {'id': 'X_bad', 'role': 'D3_alt', 'text': '春雪滿山\n寒風吹夜'},
                ]}

        def desired_verdict(key, reviewer, chooser):
            return {'reviewer': reviewer, 'matchups': [
                {'matchup_id': matchup['matchup_id'],
                 'winner': 'Alpha' if matchup['alpha_id'] == chooser(matchup) else 'Beta'}
                for matchup in key['matchups']]}

        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            folder = Path(temp)
            first = tournament.prepare(pool, blind_out=folder / 'blind.json',
                                       key_out=folder / 'key.json')
            self.assertEqual((first['candidates_passed'], first['candidates_rejected']), (3, 1))
            blind = json.loads((folder / 'blind.json').read_text(encoding='utf-8'))
            key = json.loads((folder / 'key.json').read_text(encoding='utf-8'))
            dumped = json.dumps(blind, ensure_ascii=False)
            for hidden in ('D1_clean', 'D2_gated', 'R1_surgical', 'D1 ', 'R1 '):
                self.assertNotIn(hidden, dumped)
            self.assertEqual(set(blind['matchups'][0]['alpha']), {'text'})
            self.assertEqual([row['id'] for row in key['rejected']], ['X_bad'])
            second = tournament.prepare(pool, blind_out=folder / 'blind2.json',
                                        key_out=folder / 'key2.json')
            key2 = json.loads((folder / 'key2.json').read_text(encoding='utf-8'))
            self.assertEqual(key['matchups'], key2['matchups'])
            self.assertEqual(key['seed'], key2['seed'])

            # Revision defeats every initial draft: it may win.
            revision_wins = desired_verdict(
                key, 'judge-r',
                lambda match: 'R1_surgical' if 'R1_surgical' in
                (match['alpha_id'], match['beta_id']) else 'D1_clean')
            (folder / 'revision-wins.json').write_text(
                json.dumps(revision_wins, ensure_ascii=False), encoding='utf-8')
            result = tournament.finalize(folder / 'key.json', folder / 'revision-wins.json')
            self.assertEqual(result['winner_id'], 'R1_surgical')
            self.assertTrue(result['revision_beat_initial'])
            self.assertEqual(result['winner_role'], 'R1_surgical')

            # Revision ties the first initial: elite preservation keeps the initial.
            guarded = {'reviewer': 'judge-g', 'matchups': []}
            for matchup in key['matchups']:
                pair = (matchup['alpha_id'], matchup['beta_id'])
                if 'R1_surgical' in pair and 'D1_clean' in pair:
                    winner = 'Tie'
                elif 'R1_surgical' in pair:
                    winner = 'Alpha' if matchup['alpha_id'] == 'R1_surgical' else 'Beta'
                elif 'D1_clean' in pair:
                    winner = 'Alpha' if matchup['alpha_id'] == 'D1_clean' else 'Beta'
                else:
                    winner = 'Alpha' if matchup['alpha_id'] == 'D2_gated' else 'Beta'
                guarded['matchups'].append({'matchup_id': matchup['matchup_id'],
                                            'winner': winner})
            (folder / 'guarded.json').write_text(json.dumps(guarded, ensure_ascii=False),
                                                 encoding='utf-8')
            result = tournament.finalize(folder / 'key.json', folder / 'guarded.json')
            self.assertEqual(result['winner_id'], 'D1_clean')
            self.assertFalse(result['revision_beat_initial'])
            self.assertTrue(result['elite_guard']['elite_fallback_used'])

            # Two identical reviewers agree perfectly; lineage appends every node.
            (folder / 'guarded2.json').write_text(json.dumps(
                {**guarded, 'reviewer': 'judge-g2'}, ensure_ascii=False), encoding='utf-8')
            result = tournament.finalize(folder / 'key.json',
                                         [folder / 'guarded.json', folder / 'guarded2.json'],
                                         lineage=folder / 'lineage.jsonl')
            self.assertEqual(result['inter_reviewer_agreement'], 1.0)
            nodes = [json.loads(line) for line in
                     (folder / 'lineage.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(nodes), 4)
            self.assertEqual(nodes[-1]['operation'], 'select')
            self.assertEqual(nodes[-1]['parent_id'], 'elite-case:D1_clean')

            # 古风/歌行 are accepted without metrical checking but keep forbidden checks.
            free_pool = {'task_id': 'free-case', 'form': '七言歌行', 'candidates': [
                {'id': 'G1', 'role': 'D1_clean', 'text': '君不見黃河之水天上來\n奔流到海不復回'},
                {'id': 'G2', 'role': 'D2_gated', 'text': '棄我去者昨日之日不可留\n亂我心者今日之日多煩憂'},
            ]}
            free = tournament.prepare(free_pool, blind_out=folder / 'free-blind.json',
                                      key_out=folder / 'free-key.json')
            self.assertEqual(free['candidates_passed'], 2)
            self.assertEqual(free['matchups'], 1)

    def test_repeat_limit_relaxation_and_explicit_repeat_exemption(self):
        lines = [{'text': s, 'author': str(i)} for i, s in enumerate(
            ['秋月一天白', '初秋玉露清', '清霜微月夜'])]
        self.assertEqual(repeated_chars(lines), {'月': 2, '清': 2, '秋': 2})
        self.assertFalse(repeat_allowed(lines, (), 1, {'秋', '月', '清'}))
        self.assertTrue(repeat_allowed(lines, (), 2))
        pair = lines[:2]
        self.assertFalse(repeat_allowed(pair, (), 1))
        self.assertTrue(repeat_allowed(pair, (), 1, {'秋'}))
        self.assertFalse(repeat_allowed(pair, (), 1, {'月'}))
        tripled = pair + [{'text': '秋風', 'author': 'x'}]
        self.assertFalse(repeat_allowed(tripled, (), 1, {'秋'}))
        repeat = [{'text': '春光', 'author': 'a'}, {'text': '春光', 'author': 'a'}]
        self.assertEqual(repeated_chars(repeat, [(1, 2)]), {})
        self.assertTrue(repeat_allowed(repeat, [(1, 2)], 1))
        # Exemption covers only the explicit repeat destination, not other lines.
        self.assertFalse(repeat_allowed(repeat + [{'text': '春山'}], [(1, 2)], 1))
        self.assertLess(objectives(pair, {}, '平水韵')[2], 0)
        for value in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                search('五绝', max_char_repeat=value)

    def test_lianzi_strict_threshold_and_backoff_basis(self):
        # Synthetic adapter rows exercise routing only; never saved as corpus demos.
        def rows(texts):
            return [{'id': i, 'text': text} for i, text in enumerate(texts, 1)]

        with patch('lianzi.Corpus') as adapter:
            corpus = adapter.return_value.__enter__.return_value
            corpus.record.side_effect = lambda row: {'line': row['text'], 'line_id': row['id']}
            corpus.rows.side_effect = [rows(['明月松間照', '明月山間照', '明月江間照'])]
            result = explore('明月人間照', 3, top_k=1)
            self.assertFalse(result['backoff_used'])
            self.assertEqual(result['strict_candidate_count'], 3)
            self.assertEqual(corpus.rows.call_count, 1)
            self.assertTrue(all(result['groups'].values()))
            self.assertTrue(all(x['context_level'] == 'strict_both_neighbors'
                                for group in result['groups'].values() for x in group))
        with patch('lianzi.Corpus') as adapter:
            corpus = adapter.return_value.__enter__.return_value
            corpus.record.side_effect = lambda row: {'line': row['text'], 'line_id': row['id']}
            corpus.rows.side_effect = [[], rows(['清影入階前夜寒']),
                                      rows(['明月山間照', '明月松間照', '明月江間照'])]
            result = explore('人影落阶棱', 3, top_k=2)
            self.assertTrue(result['backoff_used'])
            self.assertEqual(corpus.rows.call_count, 3)
            self.assertTrue(all(result['groups'].values()))
            bases = {e['context_match']['basis'] for group in result['groups'].values()
                     for item in group for e in item['evidence']}
            self.assertEqual(bases, {'single_neighbor', 'same_position_content_word'})

    def test_search_repeat_constraint_and_bounded_relaxation(self):
        # Synthetic locked fixtures validate beam routing, NOT source authenticity.
        clean = ['秋月一天白', '孤舟玉露清', '寒山松石夜', '春岸落霞明']
        cases = [(clean, None, False, {}),
                 ([clean[0], '秋舟玉露清', *clean[2:]], '秋', True, {'秋': 2}),
                 ([clean[0], '秋舟玉露清', *clean[2:]], None, None, {})]
        for texts, cue, relaxed, repeats in cases:
            rows = [{'text': text, 'author': str(i)} for i, text in enumerate(texts)]
            with self.subTest(texts=texts, cue=cue), patch('cento_search.Corpus') as adapter:
                corpus = adapter.return_value.__enter__.return_value
                corpus.exact.side_effect = lambda text, **kw: [r for r in rows if r['text'] == text]
                corpus.rows.side_effect = lambda **kw: iter(rows)
                corpus.record.side_effect = lambda row: {'line': row['text']}
                result = search('五绝', variant='仄起首句不入韵', cues=cue,
                                locks=[f'{i}:{text}' for i, text in enumerate(texts, 1)], top_k=1)
                if relaxed is None:
                    self.assertFalse(result['results'])
                else:
                    self.assertTrue(result['results'])
                    poem = result['results'][0]
                    self.assertEqual(poem['repeat_relaxation_used'], relaxed)
                    self.assertEqual(poem['repeated_non_repeat_chars'], repeats)
                    self.assertEqual(poem['text'].splitlines(), texts)

    def test_source_is_readonly_and_exact(self):
        with Corpus() as corpus:
            rows = corpus.exact('白日依山盡')
            self.assertTrue(rows)
            record = corpus.record(rows[0])
            self.assertEqual(record['line'], '白日依山盡')
            self.assertEqual(record['source_type'], 'VERBATIM_CORPUS_LINE')
            self.assertIn('next', record['context'])
            with self.assertRaises(Exception):
                corpus.db.execute('CREATE TABLE forbidden(x)')

    def test_lock_and_input_failures(self):
        for kwargs in ({'locks': ['1:不存在的原句呀']}, {'locks': ['0:白日依山盡']},
                       {'locks': ['1:白日依山盡', '1:明月松間照']},
                       {'rhyme': '不存在的韵部'}, {'beam_width': 0}, {'variant': '不存在'}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                search('五绝', **kwargs)

    def test_lineage_parent_provenance_and_branch_selection(self):
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            log = Lineage(Path(temp) / 'tree.jsonl')
            root = log.add(session_id='s', draft_id='a', text='山雨欲來',
                           provenance={'source_type': 'HUMAN_ORIGINAL'},
                           literary_intent='起草', aesthetic_axis=['清新'])
            self.assertEqual(root['generation'], 0)
            child = log.add(session_id='s', draft_id='b', parent_id='a',
                            operation='lianzi_char', text='山雨將來',
                            provenance={'source_type': 'AI_GENERATED'}, literary_intent='缓和语势',
                            cost_and_gain='减迫切感，增舒缓', aesthetic_axis=['清新'],
                            evaluation={'clarity': 1, 'vividness': .8})
            self.assertEqual(child['generation'], 1)
            self.assertEqual(log.best('清新')[0]['draft_id'], 'b')
            self.assertIn('b', log.export('markdown'))
            self.assertEqual(len(log.export('json')['nodes']), 2)
            for kwargs in ({'draft_id': 'b'}, {'draft_id': 'c', 'parent_id': 'missing'},
                           {'draft_id': 'c', 'operation': 'invalid'},
                           {'draft_id': 'c', 'provenance': {'source_type': 'VERBATIM_CORPUS_LINE'}},
                           {'draft_id': 'c', 'budget_cost': {'model_calls': -1, 'estimated_tokens': 0}}):
                args = dict(session_id='s', text='山雨', provenance={'source_type': 'HUMAN_ORIGINAL'})
                args.update(kwargs)
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    log.add(**args)

    def test_cli_errors_and_help(self):
        for command in ('cento', 'lianzi', 'lineage', 'tournament'):
            run = subprocess.run([sys.executable, '-B', str(HERE / 'cli.py'), command, '--help'],
                                 capture_output=True, encoding='utf-8')
            self.assertEqual(run.returncode, 0, run.stderr)
            if command == 'cento':
                for flag in ('--max-char-repeat', '--exclude-title', '--allow-season-conflict',
                             '--coherence-filter', '--no-coherence-filter'):
                    self.assertIn(flag, run.stdout)
            if command == 'lianzi':
                self.assertIn('--mining-hint', run.stdout)
        for action in ('prepare', 'finalize'):
            run = subprocess.run([sys.executable, '-B', str(HERE / 'cli.py'), 'tournament',
                                  action, '--help'], capture_output=True, encoding='utf-8')
            self.assertEqual(run.returncode, 0, run.stderr)
        run = subprocess.run([sys.executable, '-B', str(HERE / 'cli.py'), 'cento', '--form', '不存在'],
                             capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, 2)


class CoherenceContracts(unittest.TestCase):
    """v0.4 主题域/末句连贯层：可解释规则、开关与审计字段。"""

    def setUp(self):
        self.theme = build_theme(parse_cues('秋,山,夜,泉,獨'),
                                 [{'text': '明月松間照'}])

    def test_10_cross_scene_off_topic_filter_and_cue_exemption(self):
        self.assertEqual(len(CATEGORY_TERMS), 14)
        self.assertEqual(len(LEXICON_CONCEPTS), 537)
        self.assertIn('秋令', self.theme['domains'])
        self.assertIn('山林泉石', self.theme['domains'])
        self.assertIn('夜月', self.theme['domains'])
        # HO07 败因句：秋山夜泉场景下的夏荷水阁花卉，必须被识别为脱节。
        self.assertIn('水鄉荷塘', off_topic_domains('晚水獨芙蓉', self.theme))
        self.assertIn('芙蓉', off_topic_terms('晚水獨芙蓉', self.theme))
        for line in ('春風桃李花', '荷花池塘', '牡丹花下', '海棠春睡', '一枝紅杏出牆來'):
            with self.subTest(line=line):
                self.assertTrue(off_topic_domains(line, self.theme))
        # 闲适山居场景下无提示的边塞/朝堂词同样剪除。
        for line in ('將軍夜引弓', '烽火照西京', '金鑾殿上人', '帝城春欲暮'):
            with self.subTest(line=line):
                self.assertTrue(off_topic_domains(line, self.theme))
        # 单句原文并用（秋荷）视为作者既有写法而豁免。
        self.assertEqual(off_topic_domains('秋荷', self.theme), frozenset())
        # --cues 显式提到荷/水：水鄉荷塘进入主题核心域，整类自动豁免。
        pond = build_theme(parse_cues('荷,水,秋'), [])
        self.assertIn('水鄉荷塘', pond['domains'])
        self.assertEqual(off_topic_domains('晚水獨芙蓉', pond), frozenset())
        # 无 cues/locks 就没有主题，不做跨场景误剪。
        self.assertEqual(off_topic_domains('晚水獨芙蓉', build_theme({}, [])), frozenset())
        # 14 类意象与场景域确实读得出普通原句。
        self.assertIn('水体舟楫', imagery_categories('寒泉初夜後'))
        self.assertIn('山林泉石', scene_domains('寒泉初夜後'))

    def test_11_closing_coherence_audit_and_switch(self):
        connected = [{'text': text} for text in
                     ('明月松間照', '寒泉初夜後', '秋山落木稀', '夜半鐘聲到客船')]
        self.assertTrue(closing_connection(connected, self.theme)[0])
        disconnected = [{'text': text} for text in
                        ('明月松間照', '寒泉初夜後', '秋山落木稀', '書卷茶甌')]
        self.assertFalse(closing_connection(disconnected, self.theme)[0])
        self.assertLess(theme_coherence(disconnected, self.theme),
                        theme_coherence(connected, self.theme))

        kwargs = dict(locks=['1:明月松間照'], exclude_title='山居秋暝',
                      cues='秋,山,夜,泉,獨', beam_width=12, top_k=1)
        on = search('五绝', **kwargs)
        self.assertTrue(on['coherence_filter']['enabled'])
        self.assertTrue(on['coherence_filter']['active'])
        self.assertGreater(on['coherence_filter']['pruned_candidates'], 0)
        audit = on['results'][0]['coherence_audit']
        for key in ('theme_categories', 'closing_line_connected',
                    'filtered_off_topic_candidates'):
            self.assertIn(key, audit)
        self.assertIn('时令节候', audit['theme_categories'])
        self.assertIn('地理山水', audit['theme_categories'])
        self.assertTrue(audit['closing_line_connected'])
        self.assertEqual(audit['off_topic_terms_in_poem'], [])
        self.assertEqual(audit['filtered_off_topic_candidates'],
                         on['coherence_filter']['pruned_candidates'])

        off = search('五绝', coherence_filter=False, **kwargs)
        self.assertFalse(off['coherence_filter']['enabled'])
        self.assertFalse(off['coherence_filter']['active'])
        self.assertEqual(off['coherence_filter']['pruned_candidates'], 0)
        self.assertIn('coherence_audit', off['results'][0])
        self.assertFalse(off['results'][0]['coherence_audit']['enabled'])
        with self.assertRaises(ValueError):
            search('五绝', coherence_filter='yes')


class RealCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demos = {'cento': [], 'lianzi': []}
        cls.demo_failed = False

    def tearDown(self):
        result = self._outcome.result
        type(self).demo_failed |= bool(result.errors or result.failures)

    def verify_poem(self, result, allow_review=False):
        self.assertTrue(result['results'], result)
        with Corpus() as corpus:
            for poem in result['results']:
                report = prosody.check(result['form'], poem['text'])
                self.assertEqual(poem['prosody_report'], report)
                self.assertIn(report['status'], ['所检项符合', '待人工辨读'] if allow_review else ['所检项符合'])
                selected = next(c for c in report['candidates'] if c['variant'] == poem['variant'])
                self.assertFalse(selected['errors'])
                if report['status'] == '待人工辨读':
                    self.assertTrue(selected['review'])
                for line in poem['lines']:
                    raw = corpus.db.execute('SELECT text,work FROM lines WHERE id=?', (line['line_id'],)).fetchone()
                    self.assertEqual((raw['text'], raw['work']), (line['line'], line['work_id']))
                    self.assertEqual(line['source_type'], 'VERBATIM_CORPUS_LINE')

    def test_01_real_five(self):
        result = search('五绝', cues='秋,月,舟,歸')
        self.verify_poem(result)
        for poem in result['results']:
            counts = Counter(c for line in poem['text'].splitlines() for c in set(line))
            self.assertTrue(all(n <= 1 for n in counts.values()), poem['text'])
            self.assertEqual(poem['repeated_non_repeat_chars'], {})
            self.assertFalse(poem['repeat_relaxation_used'])
        self.demos['cento'].append(result)

    def test_02_real_seven_locked(self):
        # 共享校验器已按繁简回退解析“烏/滿”，《楓橋夜泊》首句第五字严格平仄
        # 不合原谱，故改用同诗合律的“夜半鐘聲到客船”作为真实锁定句。
        result = search('七绝', locks=['1:夜半鐘聲到客船'], cues='月,舟,江,夜',
                        beam_width=20, top_k=3)
        self.verify_poem(result, allow_review=True)
        for poem in result['results']:
            self.assertEqual(poem['lines'][0]['line'], '夜半鐘聲到客船')
        self.demos['cento'].append(result)

    def test_03_real_lianzi(self):
        with Corpus() as corpus:
            for draft, position, tone in [('春風又綠江南岸', 4, '仄'), ('孤舟獨泊寒江夜', 3, '仄')]:
                result = explore(draft, position, tone=tone)
                self.assertTrue(any(result['groups'].values()), result)
                for group in result['groups'].values():
                    for item in group:
                        self.assertTrue(any(r.polarity == tone for r in prosody.BOOKS['平水韵'][item['char']]))
                        self.assertTrue(1 <= len(item['evidence']) <= 3)
                        for source in item['evidence']:
                            raw = corpus.db.execute('SELECT text FROM lines WHERE id=?', (source['line_id'],)).fetchone()
                            self.assertEqual(raw['text'], source['line'])
                            self.assertIn(item['char'], source['line'])
                            self.assertIn(source['dynasty'], ['唐', '宋'])
                self.demos['lianzi'].append(result)

    def test_04_any_lock_and_ci_repeat(self):
        result = search('五绝', locks=['any:白日依山盡'], cues='山,江', beam_width=12, top_k=1)
        self.verify_poem(result, allow_review=True)
        self.assertIn('白日依山盡', [x['line'] for x in result['results'][0]['lines']])
        self.demos['cento'].append(result)
        result = search('如梦令', variant='后唐庄宗体', cues='春,花', beam_width=20, top_k=1)
        self.verify_poem(result)
        self.assertEqual(result['results'][0]['lines'][4]['line'], result['results'][0]['lines'][5]['line'])
        self.demos['cento'].append(result)

    def test_05_remaining_forms_and_rhyme_filter(self):
        for form in ['五律', '七律', *prosody.PATTERNS]:
            with self.subTest(form=form):
                result = search(form, cues='春,花', beam_width=8, top_k=1)
                # Some tune changes need human review even with individually certain readings.
                self.verify_poem(result, allow_review=True)
                self.demos['cento'].append(result)
        result = search('五绝', rhyme='七阳', dynasty='唐,宋',
                        exclude_author=['杜甫'], beam_width=8, top_k=1)
        self.verify_poem(result)
        for poem in result['results']:
            self.assertTrue(all(r['dynasty'] in ['唐', '宋'] and r['author'] != '杜甫' for r in poem['lines']))
            selected = next(c for c in poem['prosody_report']['candidates'] if c['variant'] == poem['variant'])
            self.assertTrue(all(d['shared'][0]['group'] == '七阳' for d in selected['rhymes']))

    def test_06_simplified_modern_drafts(self):
        with Corpus() as corpus:
            for draft, position, tone in [('人影落阶棱', 3, '仄'), ('灯摇临岸水', 2, '平'),
                                          ('屏暗惊倦影', 3, '平')]:
                with self.subTest(draft=draft):
                    result = explore(draft, position, tone=tone)
                    self.assertTrue(all(result['groups'].values()), result)
                    self.assertTrue(result['backoff_used'])
                    self.assertEqual(result['context_level'], 'single_neighbor_backoff')
                    for group in result['groups'].values():
                        for item in group:
                            self.assertTrue(item['compatible_readings'])
                            self.assertTrue(all(r['polarity'] == tone for r in item['compatible_readings']))
                            self.assertEqual(item['replacement'][:position-1], draft[:position-1])
                            self.assertEqual(item['replacement'][position:], draft[position:])
                            self.assertIn(item['context_level'],
                                          ['strict_both_neighbors', 'single_neighbor_backoff'])
                            self.assertTrue(item['evidence'])
                            for source in item['evidence']:
                                corpus.verify(source)
                                match = source['context_match']
                                idx = match['position'] - 1
                                text = source['line']
                                self.assertEqual(text[idx], item['char'])
                                left = expand_cue(draft[position-2]) if position > 1 else ()
                                right = expand_cue(draft[position]) if position < len(draft) else ()
                                if match['basis'] == 'both_neighbors_same_length_position':
                                    self.assertEqual(len(text), len(draft))
                                    self.assertEqual(idx, position - 1)
                                    self.assertTrue(not left or text[idx-1] in left)
                                    self.assertTrue(not right or text[idx+1] in right)
                                elif match['basis'] == 'single_neighbor':
                                    self.assertTrue((idx > 0 and text[idx-1] in left) or
                                                    (idx+1 < len(text) and text[idx+1] in right))
                                else:
                                    self.assertEqual(match['basis'], 'same_position_content_word')
                                    self.assertEqual(len(text), len(draft))
                                    self.assertEqual(idx, position - 1)
                    self.demos['lianzi'].append(result)

    def test_07_configurable_repeat_limit(self):
        result = search('五绝', cues='秋,月,舟,歸', max_char_repeat=2, top_k=1)
        self.verify_poem(result)
        for poem in result['results']:
            self.assertTrue(all(n <= 2 for n in repeated_chars(
                [{'text': line['line']} for line in poem['lines']]).values()))
            self.assertFalse(poem['repeat_relaxation_used'])

    def test_08_exclude_title_mingyue_and_bilingual_title(self):
        result = search('五绝', locks=['1:明月松間照'], exclude_title='山居秋暝',
                        cues='月,松,泉,石', beam_width=16, top_k=2)
        self.verify_poem(result, allow_review=True)
        self.assertEqual(result['exclude_titles'], ['山居秋暝'])
        with Corpus() as corpus:
            for poem in result['results']:
                self.assertEqual(poem['lines'][0]['line'], '明月松間照')
                self.assertEqual(poem['repeated_non_repeat_chars'], {})
                self.assertFalse(poem['repeat_relaxation_used'])
                for line in poem['lines'][1:]:
                    title = corpus.db.execute(
                        'SELECT w.title FROM lines l JOIN works w ON w.id=l.work WHERE l.id=?',
                        (line['line_id'],)).fetchone()['title']
                    self.assertNotEqual(title_key(title), title_key('山居秋暝'))
        self.demos['cento'].append(result)

        # 繁简兼容：标题“楓橋夜泊”可用简体“枫桥夜泊”排除。
        result = search('七绝', locks=['1:夜半鐘聲到客船'], exclude_title='枫桥夜泊',
                        cues='江,月,舟,夜', beam_width=12, top_k=1)
        self.verify_poem(result, allow_review=True)
        with Corpus() as corpus:
            for poem in result['results']:
                for line in poem['lines'][1:]:
                    title = corpus.db.execute(
                        'SELECT w.title FROM lines l JOIN works w ON w.id=l.work WHERE l.id=?',
                        (line['line_id'],)).fetchone()['title']
                    self.assertNotEqual(title_key(title), title_key('楓橋夜泊'))
        self.demos['cento'].append(result)

    def test_09_linjiangxian_tune(self):
        result = search('临江仙/贺铸体', cues='春,花', beam_width=10, top_k=1)
        self.verify_poem(result, allow_review=True)
        self.assertEqual(result['form'], '临江仙/贺铸体')
        self.assertTrue(result['season_conflict_filter']['enabled'])
        for poem in result['results']:
            self.assertFalse(season_time_conflict(
                [{'text': line['line']} for line in poem['lines']]))
        self.demos['cento'].append(result)

    def test_10_mingyue_topk8_coherence_and_diversity(self):
        # R6-W2A 指定实测：秋山夜泉独行 + 锁定“明月松間照”，Top-8 互异候选。
        result = search('五绝', locks=['1:明月松間照'], exclude_title='山居秋暝',
                        cues='秋,山,夜,泉,獨', top_k=8)
        # 锁定句“間”等字需按韵书辨读，整篇状态为“待人工辨读”，
        # 但所选谱式不得有错误；与既有 test_08 的锁定用法一致。
        self.verify_poem(result, allow_review=True)
        poems = result['results']
        self.assertEqual(len(poems), 8, result)
        self.assertTrue(result['coherence_filter']['enabled'])
        self.assertGreater(result['coherence_filter']['pruned_candidates'], 0)
        theme = build_theme(parse_cues('秋,山,夜,泉,獨'), [{'text': '明月松間照'}])
        flowers = ('芙蓉', '荷', '蓮', '莲', '菱', '藕', '桃', '杏', '梨', '海棠', '牡丹')
        for poem in poems:
            with self.subTest(text=poem['text']):
                self.assertEqual(poem['lines'][0]['line'], '明月松間照')
                self.assertEqual(poem['repeated_non_repeat_chars'], {})
                self.assertFalse(poem['repeat_relaxation_used'])
                counts = Counter(c for line in poem['text'].splitlines() for c in set(line))
                self.assertTrue(all(n == 1 for n in counts.values()), poem['text'])
                audit = poem['coherence_audit']
                self.assertTrue(audit['theme_categories'])
                self.assertTrue(audit['closing_line_connected'])
                self.assertEqual(audit['off_topic_terms_in_poem'], [])
                self.assertGreater(audit['filtered_off_topic_candidates'], 0)
                self.assertNotIn('晚水獨芙蓉', poem['text'])
                for line in poem['text'].splitlines():
                    self.assertFalse([term for term in flowers if term in line], line)
                    self.assertEqual(off_topic_terms(line, theme), ())
        # 第 2/3/4 句互不雷同：任意两首最多共用一句正文。
        bodies = [tuple(line['line'] for line in poem['lines'][1:]) for poem in poems]
        for first in range(len(bodies)):
            for second in range(first + 1, len(bodies)):
                self.assertLessEqual(len(set(bodies[first]) & set(bodies[second])), 1,
                                     (bodies[first], bodies[second]))
        self.demos['cento'].append(result)

    @classmethod
    def tearDownClass(cls):
        # Saved demonstrations are exactly the freshly executed integration cases.
        # Do not replace a usable demonstration with a partial/failed run.
        if not cls.demo_failed:
            (HERE / 'demo_outputs.json').write_text(json.dumps(cls.demos, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    unittest.main(verbosity=2)
