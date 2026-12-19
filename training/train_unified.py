"""Train one sign model on every dataset we have, linked by sign (see training/unified_data.py).

    python -m training.train_unified --experiment     # held-out tests, nothing is saved
    python -m training.train_unified --final          # train on everything -> models/signs-unified.onnx

The experiment answers two questions with videos the model never trained on:
  * Is ISL500 worth adding? Compare "with ISL500" against "without" on the same held-out clips.
  * Does one English name mean one sign across datasets? The "without ISL500" run is evaluated on ISL500
    clips it never saw, so its score is pure cross-dataset transfer.
Accuracies are the mean of the last 5 epochs, so no epoch is chosen with a peek at the test clips.
"""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np

from recognizer.normalize import FEATURES, FRAMES, augment, normalize
from training import unified_data as U

ROOT = U.ROOT
BACKBONE = ROOT/'data/include/progressive/rounds/05/signs.pdparams'


def make_net(classes, init_from):
    from recognizer.model import SignNet
    import paddle
    net = SignNet(classes)
    if init_from:
        old, own = paddle.load(str(init_from)), net.state_dict()
        keep = {k: v for k, v in old.items() if not k.startswith('head.') and k in own and tuple(own[k].shape) == tuple(v.shape)}
        if not keep:
            raise ValueError('Pretrained checkpoint has no compatible layers')
        net.set_state_dict(keep)
    return net


def features(clips):
    return np.stack([normalize(c.rows) for c in clips])


def scores(net, x, batch=64):
    import paddle
    net.eval()
    with paddle.no_grad():
        return np.concatenate([net(paddle.to_tensor(x[i:i+batch])).numpy() for i in range(0, len(x), batch)])


def accuracy(logits, y):
    top3 = np.argsort(-logits, axis=1)[:, :3]
    return float((top3[:, 0] == y).mean()), float((top3 == y[:, None]).any(1).mean())


def fit(train, evals, ids, epochs, seed, init_from, lr, batch_size=32):
    """Train and return (net, {eval name: [(top1, top3) per epoch]})."""
    import paddle
    paddle.seed(seed)
    rng = np.random.default_rng(seed)
    net = make_net(len(ids), init_from)
    opt = paddle.optimizer.AdamW(learning_rate=lr, parameters=net.parameters(),
                                 grad_clip=paddle.nn.ClipGradByGlobalNorm(2.0))
    y = np.array([ids[c.key] for c in train])
    # Rare signs are drawn more often (inverse square root of frequency) so 3 patient clips are not drowned out.
    weight = np.array([Counter(y)[v] for v in y], dtype=float)**-0.5
    weight /= weight.sum()
    held = {name: (features(clips), np.array([ids[c.key] for c in clips])) for name, clips in evals.items() if clips}
    curves = {name: [] for name in held}
    for epoch in range(epochs):
        net.train()
        order = rng.choice(len(train), len(train), p=weight)
        total = 0.
        for start in range(0, len(order), batch_size):
            idx = order[start:start+batch_size]
            x = np.stack([normalize(augment(train[i].rows, rng)) for i in idx])
            loss = paddle.nn.functional.cross_entropy(net(paddle.to_tensor(x)), paddle.to_tensor(y[idx].astype(np.int64)))
            if not np.isfinite(loss.item()):
                raise ValueError('Nonfinite loss')
            loss.backward()
            opt.step()
            opt.clear_grad()
            total += loss.item()*len(idx)
        for name, (x, truth) in held.items():
            curves[name].append(accuracy(scores(net, x), truth))
        print(f'    epoch {epoch+1}: loss {total/len(order):.3f}  ' +
              '  '.join(f'{n} {c[-1][0]:.0%}' for n, c in curves.items()), flush=True)
    return net, curves


def experiment(clips, vocab, args):
    ids = {k: i for i, k in enumerate(vocab)}
    include = [c for c in clips if c.source == 'include']
    patient = [c for c in clips if c.source == 'patient']
    isl500 = [c for c in clips if c.source == 'isl500']
    shared = {c.key for c in include+patient}
    results = {}
    for held in U.PATIENT[:args.folds]:
        evals = {
            f'patient {held}': [c for c in patient if c.group == held],
            'INCLUDE val': [c for c in include if c.group == 'val'],
            'ISL500 u003 shared': [c for c in isl500 if c.group == '003' and c.key in shared],
            'ISL500 u003 all': [c for c in isl500 if c.group == '003'],
        }
        base = [c for c in include if c.group == 'train']+[c for c in patient if c.group != held]
        for config, extra in (('without ISL500', []), ('with ISL500', [c for c in isl500 if c.group != '003'])):
            print(f'\n== hold out patient {held} | {config} | {len(base)+len(extra)} training clips', flush=True)
            for seed in range(args.seeds):
                _, curves = fit(base+extra, evals, ids, args.epochs, 42+seed, args.init_from, args.lr)
                for name, curve in curves.items():
                    label = 'patient (unseen person)' if name.startswith('patient') else name
                    results.setdefault((config, label), []).append(np.mean(curve[-5:], axis=0))
    print('\nHeld-out accuracy, mean of last 5 epochs, over', args.folds, 'folds x', args.seeds, 'seeds. top-1 / top-3')
    for label in ('patient (unseen person)', 'INCLUDE val', 'ISL500 u003 shared', 'ISL500 u003 all'):
        row = []
        for config in ('without ISL500', 'with ISL500'):
            r = np.mean(results[(config, label)], axis=0)
            row.append(f'{config}: {r[0]:.0%} / {r[1]:.0%}')
        print(f'  {label:26} ' + '   '.join(row))
    print(f'  chance is about {1/len(vocab):.1%} (one in {len(vocab)} signs)')


def final(clips, vocab, args):
    from training.export_onnx import export, field
    ids = {k: i for i, k in enumerate(vocab)}
    print(f'Training on all {len(clips)} clips, {len(vocab)} signs, {args.epochs} epochs', flush=True)
    net, _ = fit(clips, {}, ids, args.epochs, 42, args.init_from, args.lr)
    labels = [vocab[k] for k in vocab]
    rng = np.random.default_rng(0)
    sample = np.concatenate([features(clips[:4]), rng.normal(size=(2, FRAMES, FEATURES)).astype(np.float32)])
    model = export(net, len(labels), sample)
    metadata = dict(version=1, labels=labels, synthetic=False,
                    sources=dict(Counter(c.source for c in clips)),
                    training_counts=dict(Counter(vocab[c.key] for c in clips)),
                    note='Trained on every clip. No independent validation; see the experiment for held-out accuracy.')
    model += field(14, field(1, 'mauna')+field(2, json.dumps(metadata)))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix('.onnx.part')
    tmp.write_bytes(model)
    os.replace(tmp, args.output)
    import paddle
    paddle.save(net.state_dict(), str(args.output.with_suffix('.pdparams')))
    print('Saved', args.output)


def main():
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--experiment', action='store_true')
    cli.add_argument('--final', action='store_true')
    cli.add_argument('--epochs', type=int, default=30)
    cli.add_argument('--folds', type=int, default=3)
    cli.add_argument('--seeds', type=int, default=1)
    cli.add_argument('--lr', type=float, default=5e-4)
    cli.add_argument('--init-from', type=Path, default=BACKBONE)
    cli.add_argument('--output', type=Path, default=ROOT/'models/signs-unified.onnx')
    args = cli.parse_args()
    if not (args.experiment or args.final):
        cli.error('Choose --experiment and/or --final')
    if not args.init_from.exists():
        args.init_from = None
    clips, vocab, skipped = U.build()
    print(f'{len(clips)} clips from {dict(Counter(c.source for c in clips))}; {len(vocab)} linked signs; '
          f'{len(skipped)} ISL500 clips skipped; backbone {args.init_from}', flush=True)
    if args.experiment:
        experiment(clips, vocab, args)
    if args.final:
        final(clips, vocab, args)


if __name__ == '__main__':
    main()
