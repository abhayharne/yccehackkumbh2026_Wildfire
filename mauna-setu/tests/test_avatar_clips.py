"""Avatar clip builder. Uses temporary synthetic recordings only."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from training.build_avatar_clips import SHOULDER_WIDTH, build, prepare


def recording(frames=30, shift=(0, 0), scale=1., drift=.2, hands=True, seed=0):
    """A fake 253-column take: shoulders fixed, right hand sweeping across the chest."""
    rng = np.random.default_rng(seed)
    rows = np.zeros((frames, 253), dtype=np.float32)
    xyz = np.zeros((frames, 83, 3), dtype=np.float32)
    xyz[:, 45] = [.5 - .1 * scale, .5, 0]
    xyz[:, 46] = [.5 + .1 * scale, .5, 0]
    for t in range(frames):
        xyz[t, 21:42, 0] = .5 + drift * (t / frames - .5) * scale
        xyz[t, 21:42, 1] = .5 - .05 * scale + rng.normal(0, .001)
    xyz[:, :, :2] += shift
    rows[:, 1:3] = 1
    rows[:, 3] = 1
    rows[:, 0] = 0
    if not hands:
        rows[:, 1] = 0
    rows[:, 4:] = (xyz * rows[:, [0, 1, 2, 3]][:, np.repeat(np.arange(4), [21, 21, 11, 30]), None]).reshape(frames, -1)
    return rows


def write(root, signer, sign, number, rows):
    folder = Path(root) / signer / sign
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / f'{number:03d}.npy', rows)


class TestAvatarClips(unittest.TestCase):
    def test_canonical_size_and_position_do_not_depend_on_the_recording(self):
        flags_a, a = prepare(recording(scale=1., shift=(0, 0)), 4 / 3, 40)
        flags_b, b = prepare(recording(scale=.6, shift=(.15, -.05)), 4 / 3, 40)
        self.assertEqual(a.shape, (40, 83, 2))
        for points in (a, b):
            width = np.linalg.norm((points[:, 45] - points[:, 46]).mean(axis=0))
            self.assertAlmostEqual(float(width), SHOULDER_WIDTH, places=2)
            self.assertAlmostEqual(float(points[:, 45:47, 0].mean()), .5, places=2)
        self.assertLess(float(np.abs(a[:, 21:42] - b[:, 21:42]).max()), .02)

    def test_builds_the_medoid_and_reports_missing_signs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for n, drift in enumerate((.2, .21, .9)):        # the third take is the outlier
                write(root, 'S01', 'HEAD', n, recording(drift=drift, seed=n))
            write(root, 'S02', 'HEAD', 0, recording(seed=7))
            write(root, 'S01', 'PAIN', 0, recording(seed=3))
            out = root / 'clips.json'
            report = build(root, out)
            self.assertEqual(sorted(report['built']), ['HEAD', 'PAIN'])
            self.assertEqual(report['takes']['HEAD'], 4)
            self.assertIn('FEVER', report['missing'])
            library = json.loads(out.read_text())
            self.assertEqual((library['frames'], library['width'], library['aspect']), (40, 170, 1.0))
            clip = np.array(library['clips']['HEAD']).reshape(40, 170)
            # The outlier (.9 sweep) must not be chosen as the representative sign.
            sweep = np.ptp(clip[:, 4 + 2 * 21:4 + 2 * 42][:, 0::2].mean(axis=1))
            self.assertLess(float(sweep), .5)

    def test_signer_filter_and_bad_takes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root, 'S01', 'HEAD', 0, recording())
            write(root, 'S05', 'HEAD', 0, recording())
            write(root, 'S01', 'PAIN', 0, recording(hands=False))
            write(root, 'S01', 'FEVER', 0, recording(frames=4))
            report = build(root, root / 'clips.json', signers={'S01'})
            self.assertEqual(report['built'], ['HEAD'])
            self.assertEqual(report['takes']['HEAD'], 1)
            self.assertEqual(len(report['skipped']), 2)
            self.assertIn('PAIN', report['missing'])

    def test_nothing_is_written_without_recordings(self):
        with tempfile.TemporaryDirectory() as folder:
            report = build(folder, Path(folder) / 'clips.json')
            self.assertEqual(report['built'], [])
            self.assertFalse((Path(folder) / 'clips.json').exists())


if __name__ == '__main__':
    unittest.main()
