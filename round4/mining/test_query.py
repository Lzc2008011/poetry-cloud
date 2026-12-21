"""Real-database acceptance; no generated fixtures or database writes."""
import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import query


class QueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = query.QueryEngine()
        source_db = query.HERE.parent.parent / 'corpus' / 'wenxin.sqlite3'
        cls.source = query.open_readonly(source_db) if source_db.exists() else None

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()
        if cls.source is not None:
            cls.source.close()

    def run_query(self, command, **kwargs):
        start = time.perf_counter()
        result = self.engine.query(command, **kwargs)
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(result['layer'], 'STATISTICAL_HINT')
        self.assertEqual(result['command'], command)
        self.assertIsInstance(result['data'], dict)
        self.assertEqual(json.loads(json.dumps(result, ensure_ascii=False)), result)
        return result['data']

    def assert_evidence(self, e):
        if self.source is None:
            return
        row = self.source.execute('SELECT author,title,body FROM works WHERE fingerprint=?',
                                  (e['fingerprint'],)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual((e['author'], e['title']), (row['author'], row['title']))
        self.assertIn(e['sentence'], [s.strip() for s in query.SPLIT.split(row['body']) if s.strip()])
        if 'relative_position' in e:
            self.assertAlmostEqual(e['relative_position'], e['clause_index'] / (e['clause_count'] - 1)
                                   if e['clause_count'] > 1 else 0.0)

    def test_cliche_matches_preserve_input_and_offsets(self):
        text = '秋风萧瑟月明时，独倚阑干断肠悲'
        d = self.run_query('cliche', text=text)
        self.assertEqual(d['text'], text)
        self.assertTrue(d['matches'])
        for m in d['matches']:
            self.assertEqual(m['surface'], text[m['start']:m['end']])
        self.assertIn('倚', [m['term'] for m in d['matches'] if m['kind'] == 'verb'])
        self.assertTrue(any(r['a'] == '闌干' and r['b'] == '倚' for r in d['warnings']))
        for r in d['warnings']:
            self.assertGreaterEqual(r['support'], 100)
            self.assertEqual(r['window'], 'clause')

    def test_cliche_no_cross_clause_false_positive(self):
        d = self.run_query('cliche', text='阑干，倚')
        self.assertEqual(d['warnings'], [])

    def test_cliche_empty_and_longest_match(self):
        self.assertEqual(self.run_query('cliche', text='')['matches'], [])
        matches = self.run_query('cliche', text='明月')['matches']
        self.assertEqual([m['term'] for m in matches if m['kind'] == 'imagery'], ['明月'])

    def test_cross_author_recommendations_and_real_sources(self):
        d = self.run_query('cliche', text='秋风萧瑟月明时，独倚阑干断肠悲', limit=20)
        self.assertTrue(d['recommendations'])
        self.assertEqual({r['source'] for r in d['recommendations']},
                         {'novel_collocations', 'cooccurrence_pairs'})
        for r in d['recommendations']:
            self.assertEqual(r['layer'], 'STATISTICAL_HINT')
            self.assertGreaterEqual(len({self.engine.key(e['author']) for e in r['examples']}), 2)
            for e in r['examples']:
                self.assert_evidence(e)
                ids = self.engine._ids(e['sentence'])
                self.assertIn(r['a_id'], ids)
                self.assertIn(r['b_id'], ids)
            if r['source'] == 'cooccurrence_pairs':
                self.assertGreaterEqual(r['author_count_lower_bound'], 2)
                self.assertNotIn('author_count', r)

    def test_author_actual_counts_and_features(self):
        d = self.run_query('author', name='杜甫')
        r = self.engine.db.execute('SELECT * FROM author_profiles WHERE author=?', ('杜甫',)).fetchone()
        self.assertEqual(d['work_count'], r['work_count'])
        if self.source is not None:
            count = self.source.execute('SELECT count(*) FROM works WHERE dynasty=? AND genre=? AND author=?',
                                        ('唐', '诗', '杜甫')).fetchone()[0]
            self.assertEqual(d['work_count'], count)
        else:
            count = r['work_count']
        self.assertEqual(sum(d['genre_distribution'].values()), count)
        self.assertEqual(sum(d['form_distribution'].values()), count)
        self.assertTrue(d['top_imagery'])
        for f in d['top_imagery']:
            self.assertIn('log_odds_lift', f)
            self.assert_evidence(f['example'])
        for e in d['representative_examples'] + d['expression_candidates']:
            self.assert_evidence(e)

    def test_all_50_author_aliases(self):
        self.assertEqual(len(self.engine.profiles), 50)
        for p in self.engine.profiles:
            for alias in p['aliases']:
                with self.subTest(alias=alias):
                    self.assertEqual(self.engine.author(alias)['author'], p['author'])
        self.assertEqual(self.run_query('author', name='苏轼')['author'], '蘇軾')

    def test_author_boat_filter(self):
        d = self.run_query('author', name='杜甫', imagery='舟', limit=20)
        self.assertIn('扁舟', d['matched_imagery'])
        for e in d['representative_examples'] + d['expression_candidates']:
            self.assertIn('舟', e['sentence'])
            self.assert_evidence(e)
        for r in d['distinctive_collocations']:
            self.assertTrue('舟' in r['a'] or '舟' in r['b'])
        self.assertEqual(d['work_count'], 1489)

    def test_author_simplified_imagery_filter(self):
        a = self.run_query('author', name='苏轼', imagery='秋风')
        b = self.run_query('author', name='蘇軾', imagery='秋風')
        for field in ('top_imagery', 'distinctive_collocations', 'expression_candidates'):
            self.assertEqual(a[field], b[field])

    def test_pivot_simplified_and_exact_denominators(self):
        a = self.run_query('pivot', form='七绝', word='却')
        b = self.run_query('pivot', form='七絕', word='卻')
        self.assertEqual(a['distributions'], b['distributions'])
        self.assertEqual(a['examples'], b['examples'])
        self.assertTrue(a['examples'])
        g, = a['distributions']
        rows = self.engine.db.execute('SELECT * FROM expression_distribution WHERE approximate_form=? AND pivot=?',
                                      ('七绝', '卻')).fetchall()
        self.assertEqual(g['denominator'], sum(r['count'] for r in rows))
        for r in rows:
            self.assertEqual(g['counts'][r['position']], r['count'])
            self.assertEqual(g['proportions'][r['position']], r['proportion'])
        self.assertEqual(sum(g['counts'].values()), g['denominator'])
        self.assertAlmostEqual(sum(g['proportions'].values()), 1)
        for e in a['examples']:
            self.assert_evidence(e)

    def test_opening_and_ending(self):
        for role in ('opening', 'ending'):
            d = self.run_query('pivot', form='七绝', role=role)
            g, = d['distributions']
            self.assertEqual(g['denominator'], 83229)
            self.assertEqual(g['proportions'][role], 1)
            for e in d['examples']:
                self.assert_evidence(e)
                self.assertEqual(e['relative_position'], 0 if role == 'opening' else 1)

    def test_pivot_all_and_unknown(self):
        self.assertGreater(len(self.run_query('pivot', form='七绝')['distributions']), 1)
        d = self.run_query('pivot', form='七绝', word='不存在')
        self.assertEqual(d['distributions'], [])
        self.assertEqual(d['examples'], [])

    def test_imagery_coverage_positions_authors_and_pairs(self):
        d = self.run_query('imagery', term='海棠')
        groups = json.loads(self.engine.db.execute('SELECT value_json FROM metadata WHERE key=?', ('manifest',)).fetchone()[0])['corpus_groups']
        for hits, rate, group in [('tang_poetry_hits', 'tang_per_10000', '唐诗'),
                                  ('song_poetry_hits', 'song_poetry_per_10000', '宋诗'),
                                  ('song_ci_hits', 'song_ci_per_10000', '宋词')]:
            self.assertAlmostEqual(d[rate], d[hits] / groups[group] * 10000)
        self.assertAlmostEqual(sum(d[k] for k in ('opening_ratio', 'middle_ratio', 'ending_ratio')), 1)
        self.assertEqual(d['position_denominator'], d['total_occurrences'])
        self.assertEqual(len(d['top_authors']), 5)
        self.assertEqual(len(d['collocations']), 5)
        if self.source is not None:
            self.assertTrue(d['novel_collocations'])
        for r in d['novel_collocations']:
            for e in r['examples']:
                self.assert_evidence(e)

    def test_imagery_aliases_and_no_synonym_character_fusion(self):
        a = self.run_query('imagery', term='秋风')
        b = self.run_query('imagery', term='秋風')
        self.assertEqual(a['concept_id'], b['concept_id'])
        self.assertEqual(a['collocations'], b['collocations'])
        alias = next(c for c in self.engine.concepts if len(c['aliases']) > 1)
        self.assertEqual(self.engine.concept(alias['aliases'][0]), self.engine.concept(alias['aliases'][-1]))
        self.assertNotEqual(self.engine.key('兔'), self.engine.key('蟾'))

    def test_limits_and_invalid_queries(self):
        d = self.run_query('cliche', text='秋风阑干倚断肠', limit=1)
        self.assertLessEqual(len(d['recommendations']), 1)
        with self.assertRaises(ValueError):
            self.engine.query('author', name='杜甫', limit=0)
        for cmd, kwargs in [('imagery', dict(term='不存在')), ('author', dict(name='不存在')),
                            ('pivot', dict(form='七绝', role='ending', word='却'))]:
            with self.subTest(command=cmd), self.assertRaises(ValueError):
                self.engine.query(cmd, **kwargs)

    def test_read_only_connection(self):
        # Read the enforcement flag without attempting any database mutation.
        self.assertEqual(self.engine.db.execute('PRAGMA query_only').fetchone()[0], 1)

    def test_readonly_immutable_fallback(self):
        first, second = MagicMock(), MagicMock()
        first.execute.side_effect = sqlite3.OperationalError('immutable unavailable')
        with patch.object(query.sqlite3, 'connect', side_effect=[first, second]) as connect:
            self.assertIs(query.open_readonly(), second)
        self.assertTrue(connect.call_args_list[0].args[0].endswith('?mode=ro&immutable=1'))
        self.assertTrue(connect.call_args_list[1].args[0].endswith('?mode=ro'))
        self.assertTrue(all(c.kwargs['uri'] for c in connect.call_args_list))
        first.close.assert_called_once()
        second.execute.assert_called_with('PRAGMA query_only=ON')

    def test_four_cli_utf8_json_and_cold_latency(self):
        cases = [('cliche', '--text', '秋风萧瑟月明时，独倚阑干断肠悲'),
                 ('author', '--name', '杜甫', '--imagery', '舟'),
                 ('pivot', '--form', '七绝', '--word', '却'), ('imagery', '--term', '海棠')]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        for args in cases:
            with self.subTest(command=args[0]):
                start = time.perf_counter()
                p = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(query.HERE / 'query.py'), *args],
                                   capture_output=True, encoding='utf-8', env=env, timeout=5,
                                   cwd=query.HERE.parent.parent)
                elapsed = time.perf_counter() - start
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                r = json.loads(p.stdout)
                self.assertEqual(r['command'], args[0])
                self.assertEqual(r['layer'], 'STATISTICAL_HINT')
                self.assertLess(elapsed, 1.0)
                self.assertLess(r['elapsed_seconds'], 1.0)

    def test_cli_error_json(self):
        p = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(query.HERE / 'query.py'),
                            'imagery', '--term', '不存在'], capture_output=True, encoding='utf-8', timeout=5)
        self.assertEqual(p.returncode, 2)
        self.assertIn('error', json.loads(p.stdout))


if __name__ == '__main__':
    unittest.main()
