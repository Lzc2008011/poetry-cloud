"""Algorithm and delivered-corpus acceptance tests; no writes outside mining/."""
import csv
import json
import math
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import mine_corpus as mining


class Algorithms(unittest.TestCase):
    def test_leftmost_longest_and_nonoverlap(self):
        trie = mining.Trie([('月',0),('明月',1),('月光',2),('光',3)])
        self.assertEqual(list(trie.match('明月光月光')),[(1,0,2),(3,2,3),(2,3,5)])

    def test_explicit_aliases_only(self):
        trie = mining.word_trie(['歸/归','月'])
        self.assertEqual([m[0] for m in trie.match('歸归月')],[0,0,1])
        with self.assertRaises(ValueError):
            mining.Trie([('月',1),('月',2)])

    def test_independent_window_support(self):
        miner = mining.Miner({'concepts':[
            dict(id=0,name='月',category='天象',aliases=['月']),
            dict(id=1,name='山',category='山水',aliases=['山'])]})
        miner.consume(('fp','唐','诗','题','李白','月月山，月山。'))
        self.assertEqual(miner.hits[0],1)
        self.assertEqual(miner.occurrences[0],3)
        self.assertEqual(miner.pairs['clause'][0,1],2)
        self.assertEqual(miner.pairs['work'][0,1],1)
        self.assertEqual(miner.marginals['clause'][0],2)
        self.assertEqual(miner.positions[0],{'opening':2,'ending':1})

    def test_association_and_log_odds(self):
        pab,pba,pmi,npmi = mining.association(10,20,25,100)
        self.assertEqual((pab,pba,pmi),(.5,.4,1.))
        self.assertAlmostEqual(npmi,1/math.log2(10))
        self.assertEqual(mining.log_odds(2,10,2,10),0)
        self.assertGreater(mining.log_odds(5,10,2,10),0)

    def test_approximate_form_and_fragment(self):
        self.assertEqual(mining.approximate_form('诗',['明月照高楼']*4),'五绝')
        self.assertEqual(mining.approximate_form('诗',['明月照高楼']*8),'五律')
        self.assertEqual(mining.approximate_form('诗',['一二三四五六七']*4),'七绝')
        self.assertEqual(mining.approximate_form('诗',['一二三四五六七']*8),'七律')
        self.assertEqual(mining.approximate_form('诗',['明月','照高楼']),'其他诗')
        self.assertEqual(mining.approximate_form('词',['明月']),'宋词')
        self.assertEqual(mining.position(0,1),'opening')
        self.assertEqual(mining.split_clauses('月，山。\n风；雨！'),['月','山','风','雨'])

    def test_readonly_fallback(self):
        first, second = MagicMock(), MagicMock()
        first.execute.side_effect = sqlite3.OperationalError('immutable unavailable')
        with patch.object(mining.sqlite3,'connect',side_effect=[first,second]) as connect:
            self.assertIs(mining.open_source(),second)
        uris = [c.args[0] for c in connect.call_args_list]
        self.assertTrue(uris[0].endswith('?mode=ro&immutable=1'))
        self.assertTrue(uris[1].endswith('?mode=ro'))
        first.close.assert_called_once()
        second.execute.assert_called_with('PRAGMA query_only=ON')


class FullCorpusAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((mining.HERE/'manifest.json').read_text(encoding='utf-8'))
        cls.db = sqlite3.connect((mining.HERE/'wenxin_knowledge.sqlite3').as_uri()+'?mode=ro',uri=True)
        cls.db.row_factory = sqlite3.Row
        source_db = mining.HERE.parent.parent / 'corpus' / 'wenxin.sqlite3'
        cls.source = mining.open_source() if source_db.exists() else None
        cls.lexicon = json.loads((mining.HERE/'imagery_lexicon.json').read_text(encoding='utf-8'))
        cls.aliases = {c['name']:c['aliases'] for c in cls.lexicon['concepts']}

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        if cls.source is not None:
            cls.source.close()

    def assert_source(self, evidence):
        if self.source is None:
            return
        row = self.source.execute('SELECT author,title,body FROM works WHERE fingerprint=?',
                                  (evidence['fingerprint'],)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual((row[0],row[1]),(evidence['author'],evidence['title']))
        self.assertIn(evidence['sentence'],mining.split_clauses(row[2]))

    def test_full_scan_and_deliverables(self):
        m = self.manifest
        self.assertEqual(m['work_count'],332867)
        self.assertEqual(m['corpus_groups'],{'唐诗':57603,'宋诗':254218,'宋词':21046})
        self.assertEqual((m['full_source_passes'],m['concept_count'],m['category_count']),(1,537,14))
        for table,count in m['table_rows'].items():
            self.assertEqual(self.db.execute('SELECT count(*) FROM '+table).fetchone()[0],count)
            with (mining.HERE/(table+'.tsv')).open(encoding='utf-8',newline='') as handle:
                reader = csv.reader(handle,delimiter='\t')
                next(reader)
                self.assertEqual(sum(1 for _ in reader),count)
            self.assertEqual(self.db.execute('SELECT count(*) FROM '+table+" WHERE layer IS NULL OR layer='' ").fetchone()[0],0)
        self.assertGreaterEqual(m['table_rows']['cooccurrence_pairs'],5000)
        self.assertGreaterEqual(m['table_rows']['expression_candidates'],1500)
        self.assertGreater(m['table_rows']['novel_collocations'],0)
        self.assertGreater(m['elapsed_seconds'],0)

    def test_imagery_denominators_and_authors(self):
        for r in self.db.execute('SELECT * FROM imagery_stats'):
            self.assertEqual(r['hit_works'],r['tang_poetry_hits']+r['song_poetry_hits']+r['song_ci_hits'])
            for hits,rate,denom in [('tang_poetry_hits','tang_per_10000',57603),
                                    ('song_poetry_hits','song_poetry_per_10000',254218),
                                    ('song_ci_hits','song_ci_per_10000',21046)]:
                self.assertAlmostEqual(r[rate],10000*r[hits]/denom)
            self.assertAlmostEqual(sum(r[k] for k in ('opening_ratio','middle_ratio','ending_ratio')),
                                   1 if r['total_occurrences'] else 0)
            for a in json.loads(r['top_authors_json']):
                self.assertGreaterEqual(a['total_works'],30)
                self.assertLessEqual(a['hit_works'],a['total_works'])

    def test_pair_metrics_all_rows(self):
        for r in self.db.execute('SELECT * FROM cooccurrence_pairs'):
            self.assertGreaterEqual(r['support'],15 if r['window']=='clause' else 30)
            self.assertLessEqual(r['support'],min(r['marginal_a'],r['marginal_b']))
            self.assertEqual(r['window_count'],self.manifest['clause_count'] if r['window']=='clause' else 332867)
            metrics = mining.association(r['support'],r['marginal_a'],r['marginal_b'],r['window_count'])
            for key,value in zip(('p_b_given_a','p_a_given_b','pmi','npmi'),metrics):
                self.assertAlmostEqual(r[key],value)
            self.assertTrue(-1.0000001<=r['npmi']<=1.0000001)

    def test_novel_candidates_provenance(self):
        for r in self.db.execute('SELECT * FROM novel_collocations'):
            self.assertTrue(5<=r['support']<=25)
            self.assertGreaterEqual(r['author_count'],4)
            self.assertGreaterEqual(r['npmi'],.25)
            examples = json.loads(r['examples_json'])
            self.assertTrue(1<=len(examples)<=2)
            for e in examples:
                self.assert_source(e)
                self.assertTrue(any(a in e['sentence'] for a in self.aliases[r['a']]))
                self.assertTrue(any(b in e['sentence'] for b in self.aliases[r['b']]))

    def test_expression_samples_and_distributions(self):
        forms, roles = set(), set()
        for r in self.db.execute('SELECT * FROM expression_candidates'):
            self.assertEqual(r['layer'],'CANDIDATE_EXTRACTION')
            self.assert_source(r)
            self.assertTrue(0<=r['relative_position']<=1)
            if r['role']=='opening':
                self.assertEqual(r['clause_index'],0)
            elif r['role']=='ending':
                self.assertEqual(r['clause_index'],r['clause_count']-1)
            else:
                variants = next(w.split('/') for w in mining.PIVOT_WORDS if w.split('/')[0]==r['pivot'])
                self.assertTrue(any(w in r['sentence'] for w in variants))
            forms.add(r['approximate_form'])
            roles.add(r['role'])
        self.assertEqual(forms,set(mining.FORMS))
        self.assertEqual(roles,{'opening','ending','pivot'})
        for r in self.db.execute('SELECT * FROM expression_distribution'):
            self.assertAlmostEqual(r['proportion'],r['count']/r['denominator'])

    def test_fifty_author_profiles(self):
        rows = self.db.execute('SELECT * FROM author_profiles').fetchall()
        self.assertEqual(len(rows),50)
        for r in rows:
            self.assertGreater(r['work_count'],0,r['author'])
            self.assertEqual(sum(json.loads(r['genre_distribution_json']).values()),r['work_count'])
            self.assertEqual(sum(json.loads(r['form_distribution_json']).values()),r['work_count'])
            features = json.loads(r['top_imagery_json'])
            self.assertEqual(len(features),15,r['author'])
            self.assertEqual([f['log_odds_lift'] for f in features],sorted([f['log_odds_lift'] for f in features],reverse=True))
            for f in features:
                self.assert_source(f['example'])
                self.assertTrue(any(a in f['example']['sentence'] for a in self.aliases[f['imagery']]))
            examples = json.loads(r['representative_examples_json'])
            self.assertEqual(len(examples),3,r['author'])
            for e in examples:
                self.assert_source(e)

    def test_five_research_leads_have_real_quotes(self):
        self.assertEqual(len(self.manifest['findings']),5)
        for f in self.manifest['findings']:
            self.assertTrue(f['text'])
            for e in f['examples']:
                self.assert_source(e)


if __name__=='__main__':
    unittest.main()
