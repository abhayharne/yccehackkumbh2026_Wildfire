"""Preflight checks and the rehearsal drill, against temporary folders."""
import importlib.util
import json
import socket
import tempfile
import unittest
from pathlib import Path

import numpy as np

import preflight
from training import drill

TRAINING = importlib.util.find_spec('paddle') and importlib.util.find_spec('onnxruntime') \
    and importlib.util.find_spec('setuptools')


class TestPreflight(unittest.TestCase):
    def test_missing_pieces_fail_with_a_fix(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(preflight.check_vendor(root)['status'], preflight.FAIL)
            self.assertIn('setup_tracking', preflight.check_vendor(root)['fix'])
            model = preflight.check_model(root)
            self.assertEqual(model[0]['status'], preflight.FAIL)
            self.assertEqual(preflight.check_clips(root)['status'], preflight.WARN)
            self.assertEqual(preflight.check_report(root)['status'], preflight.WARN)
            self.assertEqual(preflight.check_recordings(root)['status'], preflight.WARN)

    def test_clips_and_report_states(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'web/src/avatar').mkdir(parents=True)
            clips = root / 'web/src/avatar/clips.json'
            clips.write_text(json.dumps(dict(clips={f'S{i}': [] for i in range(45)})))
            self.assertEqual(preflight.check_clips(root)['status'], preflight.PASS)
            clips.write_text(json.dumps(dict(clips={'A': []})))
            self.assertEqual(preflight.check_clips(root)['status'], preflight.WARN)
            clips.write_text('{broken')
            self.assertEqual(preflight.check_clips(root)['status'], preflight.FAIL)
            report = root / 'EVAL_REPORT.md'
            report.write_text('# EVAL_REPORT\n\n> **SYNTHETIC TEST MODEL.\n')
            self.assertEqual(preflight.check_report(root)['status'], preflight.FAIL)
            report.write_text('All sections done.')
            self.assertEqual(preflight.check_report(root)['status'], preflight.PASS)
            report.write_text('Latency: Not evaluated. Top-1: not evaluated.')
            self.assertIn('2 sections', preflight.check_report(root)['detail'])

    def test_recordings_need_five_signers_and_phrases(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for s in range(1, 6):
                (root / f'data/clinical/S0{s}/HEAD').mkdir(parents=True)
                np.save(root / f'data/clinical/S0{s}/HEAD/001.npy', np.zeros((2, 2)))
            self.assertEqual(preflight.check_recordings(root)['status'], preflight.WARN)
            (root / 'data/phrases/S05/P01').mkdir(parents=True)
            np.save(root / 'data/phrases/S05/P01/001.npy', np.zeros((2, 2)))
            self.assertEqual(preflight.check_recordings(root)['status'], preflight.PASS)

    def test_busy_port_is_a_failure(self):
        with socket.socket() as holder:
            holder.bind(('127.0.0.1', 0))
            holder.listen()
            busy = holder.getsockname()[1]
            result = preflight.check_ports([busy])[0]
            self.assertEqual(result['status'], preflight.FAIL)
            self.assertIn('old MAUNA server', result['detail'])
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            free = probe.getsockname()[1]
        self.assertEqual(preflight.check_ports([free])[0]['status'], preflight.PASS)

    def test_main_reports_and_sets_exit_code(self):
        self.assertIn(preflight.main(['--role', 'doctor', '--offline']), (0, 1))
        results = preflight.run('patient', Path(tempfile.gettempdir()) / 'does-not-exist', offline=True)
        self.assertTrue(any(r['status'] == preflight.FAIL for r in results))      # no model, no vendor files
        self.assertTrue(all(r['fix'] for r in results if r['status'] == preflight.FAIL))

    @unittest.skipUnless(TRAINING, 'Training environment required')
    def test_synthetic_model_is_refused_for_the_stage(self):
        from training.train import train
        try:
            from test_recognition import motion
        except ImportError:
            from tests.test_recognition import motion
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = [(motion(i % 2, frames=28 + j, phase=j / 10), 'HEAD' if i % 2 == 0 else 'PAIN')
                    for i in range(4) for j in range(4)]
            train(data, data[:4] + data[-4:], root / 'models/signs.onnx', epochs=1, batch_size=8, synthetic=True)
            (root / 'data').mkdir()
            (root / 'data/phrases15.json').write_text('[]')
            result = preflight.check_model(root)[0]
            self.assertEqual(result['status'], preflight.FAIL)
            self.assertIn('Synthetic', result['detail'])


class TestDrill(unittest.TestCase):
    def test_phrases_use_only_recorded_signs_and_are_never_a_test_prompt(self):
        words = drill.vocabulary()
        allowed = {s for group in words.values() for s in group}
        tested = [p['glosses'] for p in json.loads((drill.ROOT / 'data/phrases15.json').read_text(encoding='utf-8-sig'))]
        import random
        rng = random.Random(3)
        for _ in range(300):
            phrase = drill.draw(words, rng, avoid=tested)
            self.assertTrue(3 <= len(phrase) <= 5)
            self.assertEqual(len(set(phrase)), len(phrase))
            self.assertTrue(set(phrase) <= allowed)
            self.assertNotIn(phrase, tested)
            self.assertFalse({'HELLO', 'THANK-YOU'} & set(phrase))

    def test_seed_repeats_and_length_is_respected(self):
        import random
        words = drill.vocabulary()
        a = [drill.draw(words, random.Random(9), 4) for _ in range(3)]
        b = [drill.draw(words, random.Random(9), 4) for _ in range(3)]
        self.assertEqual(a, b)
        self.assertTrue(all(len(p) == 4 for p in a))


if __name__ == '__main__':
    unittest.main()
