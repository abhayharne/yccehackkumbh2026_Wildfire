"""Evaluate and train on the imported patient-video clips (data/clinical/S01..S03).

1. Leave-one-signer-out: train on two people, test on the third, for every choice of third person.
   This is the honest estimate of how well a sign transfers to someone the model never saw.
   Accuracy is read from the last epochs (no best-epoch picking), so tiny test sets are not flattered.
2. Final model: train on all people. Its own validation numbers are meaningless (it has seen those clips);
   trust the leave-one-signer-out numbers.

    .\\.venv\\Scripts\\python.exe -m training.train_patient_videos --init-from data/include/progressive/rounds/05/signs.pdparams
The final model is written to models/signs-patient.onnx and never replaces the live models/signs.onnx.
"""
import argparse
import contextlib
import io
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np

from training import train as T

ROOT = T.ROOT
CLINICAL = ROOT/'data/clinical'
PEOPLE = ['S01', 'S02', 'S03']
EPOCH = re.compile(r'Epoch (\d+): loss ([\d.]+), validation top-1 ([\d.]+)')


def stage(root, mapping):
    """Copy clips into a throwaway data root: {source signer: slot} where slot is S01..S04."""
    for source, slot in mapping.items():
        shutil.copytree(CLINICAL/source, root/'clinical'/slot)


def run(mapping, output, epochs, batch_size, seed, init_from, lr):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        stage(root, mapping)
        sets = T.load(root, 'none')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            T.train(sets['train'], sets['val'], output, epochs, batch_size, seed, init_from=init_from, lr=lr)
    curve = [float(m[3]) for m in EPOCH.finditer(out.getvalue())]
    return curve, len(sets['train']), len(sets['val'])


def main():
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--epochs', type=int, default=60)
    cli.add_argument('--batch-size', type=int, default=4)
    cli.add_argument('--seeds', type=int, default=3)
    cli.add_argument('--init-from', type=Path, help='Pretrained backbone (.pdparams). Omit to train from scratch.')
    cli.add_argument('--lr', type=float)
    cli.add_argument('--output', type=Path, default=ROOT/'models/signs-patient.onnx')
    cli.add_argument('--skip-final', action='store_true')
    args = cli.parse_args()
    lr = args.lr or (3e-4 if args.init_from else 1e-3)
    have = {p: sorted(d.name for d in (CLINICAL/p).glob('*') if d.is_dir()) for p in PEOPLE if (CLINICAL/p).exists()}
    if len(have) < 3 or len({tuple(v) for v in have.values()}) != 1:
        raise SystemExit(f'Need the same signs for S01, S02 and S03. Found {have}')
    labels = next(iter(have.values()))
    print(f'Signs {labels}; chance is {1/len(labels):.0%}; init {args.init_from or "scratch"}; lr {lr}; '
          f'{args.epochs} epochs; batch {args.batch_size}; {args.seeds} seeds', flush=True)

    tail, per_person = [], {}
    with tempfile.TemporaryDirectory() as scratch:
        for held in PEOPLE:
            train_people = [p for p in PEOPLE if p != held]
            mapping = {train_people[0]: 'S01', train_people[1]: 'S02', held: 'S04'}
            for seed in range(args.seeds):
                curve, n_train, n_val = run(mapping, Path(scratch)/'fold.onnx', args.epochs, args.batch_size,
                                            42+seed, args.init_from, lr)
                last = float(np.mean(curve[-10:]))
                per_person.setdefault(held, []).append((curve[-1], last))
                tail.append(last)
                print(f'  hold out {held} seed {seed}: {n_train} train / {n_val} test clips, '
                      f'last epoch {curve[-1]:.0%}, mean of last 10 epochs {last:.0%}', flush=True)
    print('\nLeave-one-signer-out accuracy on an unseen person (mean of last 10 epochs, chance '
          f'{1/len(labels):.0%}):')
    for held, values in per_person.items():
        print(f'  {held}: {np.mean([v[1] for v in values]):.0%}')
    print(f'  overall: {np.mean(tail):.0%}')

    if not args.skip_final:
        # Every person trains. The trainer needs a validation set, so one person's clips appear in both;
        # that is why this model's own validation score says nothing about unseen people.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage(root, {'S01': 'S01', 'S02': 'S02', 'S03': 'S04'})
            sets = T.load(root, 'none')
        everyone = sets['train']+sets['val']
        T.train(everyone, sets['val'], args.output, args.epochs, args.batch_size, 42,
                init_from=args.init_from, lr=lr)
        print(f'Final model trained on all {len(everyone)} clips -> {args.output}')


if __name__ == '__main__':
    main()
