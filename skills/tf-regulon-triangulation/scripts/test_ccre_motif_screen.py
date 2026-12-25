"""Offline behavior tests for ccre_motif_screen.py using synthetic data only."""
import contextlib
import io
import itertools
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import pandas as pd
import ccre_motif_screen as w


class WorkflowTests(unittest.TestCase):
    def test_threshold_against_exhaustive_background(self):
        matrix = np.array([[2, -1, -1, 0], [0, 2, -2, -1], [-1, 1, 3, 0]])
        scores = np.array([sum(matrix[j, b] for j, b in enumerate(word))
                           for word in itertools.product(range(4), repeat=3)])
        for fpr in [1e-4, .02, .1, .25]:
            cutoff, tail = w.threshold(matrix, fpr)
            self.assertAlmostEqual(tail, (scores >= cutoff).mean())
            self.assertLessEqual(tail, fpr)
            self.assertGreater((scores >= cutoff - 1).mean(), fpr)

    def test_reverse_complement_and_ambiguous_bases(self):
        matrix = np.array([[5, -5, -5, -5], [5, -5, -5, -5], [-5, 5, -5, -5]])
        hits = list(w.scan_sequence('AACNGTT', matrix, 15))
        self.assertEqual(hits, [(0, '+', 'AAC', 15), (4, '-', 'AAC', 15)])
        self.assertEqual(list(w.scan_sequence('NNN', matrix, -999)), [])

    def test_upstream_strands_and_duplicate_tss(self):
        tx = pd.DataFrame([['G', 't1', 'chr1', '+', 3000, 4000],
                           ['G', 't2', 'chr1', '+', 3000, 4500],
                           ['H', 't3', 'chr1', '-', 5000, 6000]],
                          columns=['gene', 'transcript', 'chrom', 'strand', 'start', 'end'])
        cc = pd.DataFrame(columns=['chrom', 'start', 'end', 'ccre', 'class'])
        r = w.make_regions(tx, cc, 'upstream', 2000)
        self.assertEqual(list(zip(r.start, r.end)), [(1000, 3000), (6000, 8000)])
        self.assertEqual(r.iloc[0].transcripts, 't1|t2')

    def test_dedup_compound_exact_match_and_support(self):
        row = ['G', 'chr1', 10, 17, '+', 'MA0001.1', 'FOSL2::JUN', 'AAAAAAA', 13.0]
        raw = pd.DataFrame([row + ['c1', 'ccre'], row + ['up1', 'upstream']], columns=w.HIT_COLS)
        cc = pd.DataFrame([['chr1', 9, 18, 'full', 'PLS'], ['chr1', 11, 20, 'partial', 'pELS']],
                          columns=['chrom', 'start', 'end', 'ccre', 'class'])
        h = w.unique_hits(raw, cc)
        self.assertEqual(len(h), 1)
        self.assertEqual(h.iloc[0].source_types, 'ccre|upstream')
        self.assertEqual(h.iloc[0].supporting_ccres, 'full')
        de = pd.DataFrame([['Fosl2', 'FOSL2', -1., .01], ['Jun', 'JUN', -2., .02], ['Jund', 'JUND', -3., .01]],
                          columns=['Symbol', 'key', 'log2FC', 'padj'])
        m = w.match_tf(h, de)
        self.assertEqual(set(m.Symbol), {'Fosl2', 'Jun'})
        self.assertEqual(m.hit_id.nunique(), 1)

    def test_offline_pipeline_and_zero_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pd.DataFrame([['G', 't1', 'chr1', '+', 20, 40], ['H', 't2', 'chr1', '-', 50, 70]],
                         columns=['gene', 'transcript', 'chrom', 'strand', 'start', 'end']).to_csv(root/'tx.csv', index=False)
            pd.DataFrame([['chr1', 15, 30, 'c1', 'PLS'], ['chr1', 60, 80, 'c2', 'pELS'], ['chr1', 30, 35, 'c3', 'dELS']],
                         columns=['chrom', 'start', 'end', 'ccre', 'class']).to_csv(root/'cc.csv', index=False)
            pd.DataFrame([['Fos', -1., .01], ['Jun', -2., .01], ['Jund', -1., .01]],
                         columns=['Symbol', 'log2FoldChange', 'padj']).to_csv(root/'de.csv', index=False)
            motif = '>MA0001.1 FOS::JUN\n' + '\n'.join(b+' [ '+' '.join(['100' if b=='A' else '0']*7)+' ]' for b in 'ACGT')
            (root/'motif.txt').write_text(motif)
            cache = root/'cache'
            cache.mkdir()
            for start, end in [(15, 30), (60, 80), (10, 20), (70, 80)]:
                w.cache_path(cache, 'mm10', 'chr1', start, end).write_text(json.dumps(
                    dict(genome='mm10', chrom='chr1', start=start, end=end, dna='A'*(end-start))))
            params = ['--genes', 'G', 'H', '--de', str(root/'de.csv'), '--mode', 'combined', '--upstream-bp', '10',
                      '--transcripts', str(root/'tx.csv'), '--ccres', str(root/'cc.csv'), '--motifs', str(root/'motif.txt'),
                      '--expected-models', '1', '--sequence-cache', str(cache), '--offline']
            with contextlib.redirect_stdout(io.StringIO()):
                manifest = w.run(w.parser().parse_args(params + ['--out', str(root/'out')]))
            self.assertEqual(manifest['region_count'], 4)
            self.assertEqual(manifest['views']['combined']['down_candidates'], 2)
            self.assertLess(manifest['unique_hits'], manifest['raw_hits'])
            self.assertEqual(manifest['DE_matched_rows'], manifest['unique_hits']*2)
            with contextlib.redirect_stdout(io.StringIO()):
                empty = w.run(w.parser().parse_args(params + ['--out', str(root/'empty'), '--fpr', '1e-9']))
            self.assertEqual(empty['unique_hits'], 0)
            self.assertEqual(empty['views']['combined']['candidates'], 0)
            self.assertIn('Symbol', pd.read_csv(root/'empty/combined_candidates_all.csv').columns)
            path = w.cache_path(cache, 'mm10', 'chr1', 15, 30)
            obj = json.loads(path.read_text())
            obj['start'] = 14
            path.write_text(json.dumps(obj))
            with self.assertRaisesRegex(ValueError, 'metadata mismatch'):
                w.run(w.parser().parse_args(params + ['--out', str(root/'bad')]))


if __name__ == '__main__':
    unittest.main(verbosity=2)
