"""Evaluation pipeline. Artificial motion patterns only: these tests prove the machinery, not ISL accuracy."""
import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from training import evaluate
from training.stitch import rest_row, stitch
from training.train import SPLITS, load, train

try:
    from test_recognition import motion, rest
except ImportError:                                    # run as python -m unittest tests.test_evaluate
    from tests.test_recognition import motion, rest

LABELS = ['HEAD', 'PAIN', 'FEVER', 'COUGH']             # real sign names so the label check passes
TRAINING = importlib.util.find_spec('paddle') and importlib.util.find_spec('onnxruntime') \
    and importlib.util.find_spec('setuptools')


def make_base(root):
    for signer in range(1, 6):
        for kind, label in enumerate(LABELS):
            folder = root / f'clinical/S0{signer}/{label}'
            folder.mkdir(parents=True)
            for take in range(3):
                np.save(folder / f'{take:03d}.npy', motion(kind, frames=28 + 2 * take, phase=signer * .1 + take * .05))
    phrases = [dict(id='T1', glosses=['HEAD', 'PAIN'], cue=''),
               dict(id='T2', glosses=['FEVER', 'COUGH', 'HEAD'], cue='')]
    (root / 'phrases.json').write_text(json.dumps(phrases))
    for phrase in phrases:
        folder = root / 'phrases/S05' / phrase['id']
        folder.mkdir(parents=True)
        parts = []
        for gloss in phrase['glosses']:
            parts += [motion(LABELS.index(gloss), frames=30), rest(5)]
        np.save(folder / '001.npy', np.concatenate(parts[:-1]))
    return phrases


class TestMetrics(unittest.TestCase):
    def test_edit_ops(self):
        self.assertEqual(evaluate.edit_ops(list('ABC'), list('ABC')), (0, 0, 0))
        self.assertEqual(evaluate.edit_ops(list('ABC'), list('AC')), (0, 1, 0))
        self.assertEqual(evaluate.edit_ops(list('AC'), list('ABC')), (0, 0, 1))
        self.assertEqual(evaluate.edit_ops(list('ABC'), list('AXC')), (1, 0, 0))
        self.assertEqual(evaluate.edit_ops(list('ABC'), []), (0, 3, 0))
        s, d, i = evaluate.edit_ops(list('ABCD'), list('XBDE'))
        self.assertEqual(s + d + i, 3)

    def test_intervals_and_percentiles(self):
        low, high = evaluate.wilson(8, 10)
        self.assertTrue(low < .8 < high and 0 <= low and high <= 1)
        self.assertIsNone(evaluate.wilson(0, 0))
        self.assertEqual(evaluate.wilson(10, 10)[1], 1.)
        self.assertEqual(evaluate.percentile([5, 1, 3], 50), 3)
        self.assertEqual(evaluate.percentile(list(range(1, 21)), 95), 19)
        self.assertIsNone(evaluate.percentile([], 95))

    def test_isolated_scoring_counts_unknown_labels_as_errors(self):
        clips = [(None, 'A'), (None, 'B'), (None, 'C'), (None, 'Z')]
        ranks = {'A': ['A', 'B', 'C'], 'B': ['C', 'B', 'A'], 'C': ['A', 'B', 'D'], 'Z': ['A', 'B', 'C']}
        # rank receives the clip rows, so use the clip index as the rows.
        result = evaluate.isolated(lambda i: [(n, 1.) for n in ranks[clips[i][1]]],
                                   [(i, c[1]) for i, c in enumerate(clips)], {'A', 'B', 'C'})
        self.assertEqual((result['n'], result['top1'], result['top3']), (4, 1, 2))
        self.assertEqual(result['labels_unknown_to_model'], ['Z'])
        self.assertIn(['B', 'C', 1], result['confusions'])

    def test_judge_flags_wrong_sentences_and_silent_ones(self):
        good = [('HEAD', .9, []), ('PAIN', .9, []), ('TWO', .9, []), ('DAY', .9, [])]
        right = evaluate.judge(['HEAD', 'PAIN', 'TWO', 'DAY'], set(), good, set())
        self.assertEqual((right['s'], right['d'], right['i']), (0, 0, 0))
        self.assertTrue(right['text_correct'] and not right['wrong_offered'])
        swapped = evaluate.judge(['HEAD', 'PAIN', 'TWO', 'DAY'], set(), [('CHEST', .9, [])] + good[1:], set())
        self.assertEqual(swapped['s'], 1)
        self.assertTrue(swapped['wrong_offered'])
        self.assertFalse(swapped['wrong_unconfirmed'])          # high-risk words always need confirmation
        missed = evaluate.judge(['HEAD', 'PAIN'], set(), None, set())
        self.assertEqual((missed['d'], missed['action']), (2, 'none'))
        negated = evaluate.judge(['MEDICINE', 'ALLERGY', 'NO'], {'NEG'},
                                 [('MEDICINE', .9, []), ('ALLERGY', .9, []), ('NO', .9, [])], {'NEG'})
        self.assertTrue(negated['text_correct'])
        vomit = [('VOMIT', .9, []), ('NIGHT', .9, []), ('TWO', .9, [])]
        ambiguous = evaluate.judge(['VOMIT', 'NIGHT', 'TWO'], set(), vomit, set())
        self.assertIsNone(ambiguous['text'])
        self.assertTrue(ambiguous['text_correct'] and not ambiguous['wrong_offered'])
        wrong = evaluate.judge(['VOMIT', 'NIGHT', 'TWO'], set(), [('FEVER', .9, [])] + vomit[1:], set())
        self.assertFalse(wrong['text_correct'])
        with self.assertRaises(ValueError):
            evaluate.expected_cues('Winking')

    def test_latency_aggregation_ignores_reported_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'doctor.csv'
            with path.open('w', newline='') as handle:
                writer = csv.writer(handle)
                writer.writerow(['time', 'source', 'metric', 'ms', 'note'])
                for ms in (800, 900, 1000, 1100, 1700):
                    writer.writerow(['t', 'local', 'p2d_machine', ms, ''])
                writer.writerow(['t', 'reported', 'p2d_machine', 99999, ''])
                writer.writerow(['t', 'local', 'p2d_machine', 'garbage', ''])
            result = evaluate.latency(folder)
            row = result['metrics']['p2d_machine']
            self.assertEqual((row['n'], row['p50'], row['p95'], row['target']), (5, 1000, 1700, 1500))
            self.assertIsNone(evaluate.latency(Path(folder) / 'missing'))


class TestStitch(unittest.TestCase):
    def test_stream_shape_transitions_and_rest(self):
        rng = np.random.default_rng(1)
        clips = [motion(0, frames=30), motion(1, frames=34)]
        stream = stitch(clips, rng, gap=(6, 6), lead=5, tail=20, jitter=0)
        self.assertEqual(len(stream), 5 + 4 + 30 + 6 + 34 + 6 + 20)
        self.assertEqual(stream.shape[1], 253)
        self.assertFalse(stream[:5, :2].any() or stream[-20:, :2].any())     # hands out of view at both ends
        self.assertTrue(np.isfinite(stream).all())
        np.testing.assert_allclose(stream[9:39], clips[0], atol=1e-6)         # the clip itself is untouched
        self.assertGreater(stream[-1, 4 + 3 * 49 + 1], .9)                    # wrist low = hands down
        with self.assertRaises(ValueError):
            stitch([], rng)

    def test_rest_row_has_no_hands(self):
        row = rest_row(motion(0)[3])
        self.assertEqual(list(row[:2]), [0, 0])
        self.assertFalse(row[4:4 + 126].any())


@unittest.skipUnless(TRAINING, 'Training environment required')
class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        make_base(cls.root)
        sets = load(cls.root, 'none')
        cls.model = cls.root / 'fixture.onnx'
        train(sets['train'], sets['val'], cls.model, epochs=12, batch_size=8, synthetic=True,
              provenance=dict(splits=SPLITS, include='none', epochs=12))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_eval(self, *extra, model=None):
        out = self.root / 'EVAL_REPORT.md'
        results = evaluate.main(['--model', str(model or self.model), '--data', str(self.root), '--include', 'none',
                                 '--phrases', str(self.root / 'phrases.json'), '--latency', str(self.root / 'none'),
                                 '--out', str(out), '--artifacts', str(self.root / 'eval'), '--fps', '20',
                                 '--stitch-repeats', '2', *extra])
        return results, out.read_text(encoding='utf-8')

    def test_synthetic_models_are_refused_by_default(self):
        results, text = self.run_eval()
        self.assertIsNone(results['model'])
        self.assertIn('Refused', text)
        self.assertNotIn('Top-1 |', text)

    def test_full_report_from_a_synthetic_model_is_clearly_labelled(self):
        results, text = self.run_eval('--allow-synthetic')
        self.assertTrue(results['synthetic'])
        self.assertTrue(text.startswith('# EVAL_REPORT\n\n> **SYNTHETIC TEST MODEL.'))
        self.assertTrue(results['model']['signer_check'].startswith('Passed'))
        clinical = results['isolated_clinical']
        self.assertEqual(clinical['n'], 12)
        self.assertGreaterEqual(clinical['top1'] / clinical['n'], .75)
        self.assertGreaterEqual(clinical['top3'], clinical['top1'])
        live = results['continuous']
        self.assertEqual((live['takes'], live['reference_glosses']), (2, 5))
        self.assertLessEqual(live['wer'], .6)
        self.assertEqual(live['wrong_unconfirmed'], 0)
        self.assertEqual(results['stitched']['takes'], 4)
        self.assertIn('Not evaluated. No CSV files in eval/latency', text)
        self.assertIn('Plan B', text)
        self.assertTrue((self.root / 'eval/results.json').is_file())
        self.assertTrue((self.root / 'eval/phrases.csv').is_file())
        json.loads((self.root / 'eval/results.json').read_text())

    def test_split_check_detects_a_leaky_model_record(self):
        sets = load(self.root, 'none')
        leaky = self.root / 'leaky.onnx'
        train(sets['train'], sets['val'], leaky, epochs=1, batch_size=8, synthetic=True,
              provenance=dict(splits=dict(train=['S01', 'S05'], val=['S04'], test=['S05'])))
        results, text = self.run_eval('--allow-synthetic', model=leaky)
        self.assertTrue(results['model']['signer_check'].startswith('FAILED'))
        self.assertIn('FAILED', text)

    def test_ablation_trains_every_variant(self):
        results, text = self.run_eval('--allow-synthetic', '--ablate', '--epochs', '2', '--seeds', '0', '1')
        names = [row['name'] for row in results['ablation']['rows']]
        self.assertEqual(len(names), 5)
        self.assertEqual(names[0], 'Raw image coordinates')
        for row in results['ablation']['rows']:
            self.assertEqual(len(row['runs']), 2)
            self.assertEqual(row['runs'][0]['clinical']['n'], 12)
        self.assertIn('over 2 seeds', text)


if __name__ == '__main__':
    unittest.main()
