"""Run from mauna-setu with the recognition environment and PYTHONPATH set to ."""
from collections import Counter
import json
from pathlib import Path
import numpy as np
import paddle

from training.landmarks import validate
from training.export_onnx import export, field
from recognizer.model import SignNet
from recognizer.normalize import augment, normalize
from recognizer.segmenter import Classifier, Segmenter

root = Path(__file__).parent
labels = dict(allery='ALLERGY', cold='COLD_UNVERIFIED', fever='FEVER',
              head='HEAD', pain='PAIN', pain2='PAIN')
classes = sorted(set(labels.values()))
seed = 42
epochs = 40
full = {}
clips = {}
for key in labels:
    stem = 'head_recovered' if key == 'head' else key
    rows = np.load(root / (stem + '.npy'), allow_pickle=False)
    full[key] = rows
    hands = np.flatnonzero(rows[:, :2].any(axis=1))
    clips[key] = validate(rows[hands[0]:hands[-1]+1])
    print(key, len(rows), len(clips[key]), len(hands))

def train(names, output):
    paddle.seed(seed)
    rng = np.random.default_rng(seed)
    net = SignNet(len(classes))
    optimizer = paddle.optimizer.AdamW(learning_rate=.001, parameters=net.parameters(),
                                      grad_clip=paddle.nn.ClipGradByGlobalNorm(2.0))
    for epoch in range(epochs):
        batch = []
        for label in classes:
            group = [name for name in names if labels[name] == label]
            for i in range(4):
                name = group[(epoch+i) % len(group)]
                rows = clips[name]
                if i:
                    left, right = rng.integers(0, max(2, len(rows)//8), 2)
                    rows = augment(rows[left:len(rows)-right],rng)
                batch.append((normalize(rows), classes.index(label)))
        rng.shuffle(batch)
        x, y = zip(*batch)
        logits = net(paddle.to_tensor(np.stack(x)))
        loss = paddle.nn.functional.cross_entropy(logits,paddle.to_tensor(np.array(y,dtype='int64')))
        assert np.isfinite(loss.item())
        loss.backward()
        optimizer.step()
        optimizer.clear_grad()
    print(output.name, 'loss', loss.item(), flush=True)
    data = export(net, len(classes), np.stack([normalize(clips[n]) for n in names]))
    meta = dict(version=1, labels=classes, synthetic=False,
                training_counts=dict(Counter(labels[n] for n in names)),
                validation_clips=0, validation_top1=None,
                provenance=dict(pilot=True, files=[n+'.mp4' for n in names],
                                epochs=epochs, seed=seed, clinical_use=False))
    output.write_bytes(data+field(14,field(1,'mauna')+field(2,json.dumps(meta))))
    return Classifier(output)

def evaluate(classifier, name):
    top = classifier.ranked(clips[name])
    segmenter = Segmenter(classifier)
    emitted = []
    for i,row in enumerate(full[name]):
        phrase = segmenter.feed(i*40,row)
        if phrase:
            emitted.extend(item[0] for item in phrase)
    return dict(file=name+'.mp4',expected=labels[name],predicted=top[0][0],
                correct=top[0][0]==labels[name],stream=emitted,
                active_frames=len(clips[name]),frames=len(full[name]),
                hand_frames=int(full[name][:,:2].any(axis=1).sum()))
results = dict(pain_holdouts=[],training_replay=[])
for test in ('pain','pain2'):
    model = train([n for n in labels if n!=test],root/f'holdout-{test}.onnx')
    results['pain_holdouts'].append(evaluate(model,test))
model = train(list(labels),root/'signs.onnx')
for name in labels:
    results['training_replay'].append(evaluate(model,name))
(root/'results.json').write_text(json.dumps(results,indent=2))
print(results)
