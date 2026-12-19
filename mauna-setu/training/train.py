"""Train an isolated-sign model. Use python -m training.train from the project root."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re

import numpy as np

from recognizer.normalize import check, normalize, augment, FEATURES, FRAMES

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
CLASSES = {label for group in json.loads((DATA/'clinical_signs.json').read_text(encoding='utf-8-sig')).values()
           for label in group}
SPLITS = {'train':['S01','S02','S03'],'val':['S04'],'test':['S05']}


def examples(base,split,include='include50'):
    # Phrases are never used for fitting isolated words. Unknown IDs stay excluded.
    for signer in SPLITS[split]:
        for path in sorted((base/'clinical'/signer).glob('*/*.npy')):
            label = path.parent.name
            if label not in CLASSES:
                raise ValueError(f'Unexpected clinical label {label}')
            yield path,label
    if include!='none':
        split_root = base/'include/keypoints'/include/split
        for path in sorted(split_root.rglob('*.npy')):
            category = path.relative_to(split_root).parts[1]
            label = re.sub(r'^\d+\.\s*','',category).strip().upper()
            # Keep the source explicit until a signer verifies cross-dataset equivalences.
            yield path,'INCLUDE/'+label


def load(base=DATA,include='include50',splits=('train','val')):
    result,owners = {},{}
    for split in splits:
        batch = []
        for path,label in examples(base,split,include):
            a = check(np.load(path,allow_pickle=False))
            if len(a)<8:
                raise ValueError(f'Clip too short: {path}')
            digest = hashlib.sha256(a.tobytes()).digest()
            if owners.setdefault(digest,split)!=split:
                raise ValueError(f'Identical clip crosses dataset partitions: {path}')
            try:
                normalize(a)
            except ValueError as error:
                raise ValueError(f'{path}: {error}') from error
            batch.append((a,label))
        result[split] = batch
    return result


def predict(net,inputs,batch_size):
    import paddle
    net.eval()
    with paddle.no_grad():
        return np.concatenate([net(paddle.to_tensor(inputs[i:i+batch_size])).numpy()
                               for i in range(0,len(inputs),batch_size)])


def fit(train_set,validation,epochs=20,batch_size=32,seed=42,featurize=normalize,augmentation=True,log=print,init_from=None,lr=.001):
    """Train SignNet. featurize and augmentation can be switched off for the ablation study."""
    labels = sorted({y for _,y in train_set})
    if len(labels)<2 or not validation:
        raise ValueError('Need at least two training labels and independent validation clips')
    if set(labels)!={y for _,y in validation}:
        raise ValueError('Training and validation must cover the same labels. Check capture progress.')
    import paddle
    from recognizer.model import SignNet
    paddle.seed(seed)
    rng = np.random.default_rng(seed)
    ids = {name:i for i,name in enumerate(labels)}
    net = SignNet(len(labels))
    if init_from:
        # Reuse compatible feature layers; initialise a fresh label head for the new vocabulary.
        old = paddle.load(str(init_from))
        own = net.state_dict()
        keep = {k:v for k,v in old.items() if not k.startswith('head.') and k in own and tuple(own[k].shape)==tuple(v.shape)}
        if not keep:
            raise ValueError('Pretrained checkpoint has no compatible layers')
        own.update(keep)
        net.set_state_dict(own)
        log(f'Initialised {len(keep)} layers from {init_from}',flush=True)
    opt = paddle.optimizer.AdamW(learning_rate=lr,parameters=net.parameters(),
                                  grad_clip=paddle.nn.ClipGradByGlobalNorm(2.0))
    vx = np.stack([featurize(a) for a,_ in validation])
    vy = np.array([ids[y] for _,y in validation])
    best, best_loss, weights = -1, float("inf"), None
    losses = []
    for epoch in range(epochs):
        net.train()
        order = rng.permutation(len(train_set))
        epoch_loss = 0.
        for start in range(0,len(order),batch_size):
            batch = [train_set[i] for i in order[start:start+batch_size]]
            x = np.stack([featurize(augment(a,rng) if augmentation else a) for a,_ in batch])
            y = np.asarray([ids[label] for _,label in batch],dtype=np.int64)
            logits = net(paddle.to_tensor(x))
            loss = paddle.nn.functional.cross_entropy(logits,paddle.to_tensor(y))
            if not np.isfinite(loss.item()):
                raise ValueError('Nonfinite loss')
            loss.backward()
            opt.step()
            opt.clear_grad()
            epoch_loss += loss.item()*len(batch)
        scores = predict(net,vx,batch_size)
        predicted = scores.argmax(axis=1)
        centered = scores-scores.max(axis=1,keepdims=True)
        val_loss = float(np.mean(np.log(np.exp(centered).sum(axis=1))-centered[np.arange(len(vy)),vy]))
        score = float(np.mean(predicted==vy))
        losses.append(epoch_loss/len(order))
        log(f'Epoch {epoch+1}: loss {losses[-1]:.4f}, validation top-1 {score:.3f}',flush=True)
        if score>best or (score==best and val_loss<best_loss):
            best,best_loss = score,val_loss
            weights = {k:v.clone() for k,v in net.state_dict().items()}
    net.set_state_dict(weights)
    return dict(net=net,labels=labels,best=best,losses=losses,vx=vx,rng=rng)


def train(train_set,validation,output,epochs=20,batch_size=32,seed=42,synthetic=False,provenance=None,init_from=None,lr=.001):
    import paddle
    from training.export_onnx import export, field
    result = fit(train_set,validation,epochs,batch_size,seed,init_from=init_from,lr=lr)
    net,labels,best,vx = result['net'],result['labels'],result['best'],result['vx']
    sample = np.concatenate([vx[:4],result['rng'].normal(size=(2,FRAMES,FEATURES)).astype(np.float32)])
    model = export(net,len(labels),sample)
    metadata = dict(version=1,labels=labels,synthetic=synthetic,
                    training_counts=dict(Counter(y for _,y in train_set)),
                    validation_clips=len(vx),validation_top1=best,
                    provenance=provenance or {})
    model += field(14,field(1,'mauna')+field(2,json.dumps(metadata)))
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp = output.with_suffix('.onnx.part')
    tmp.write_bytes(model)
    os.replace(tmp,output)
    paddle.save(net.state_dict(),str(output.with_suffix('.pdparams')))
    print('Checked ONNX output against training graph. Saved',output)
    return result['losses']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--include',choices=['include50','include','none'],default='include50')
    parser.add_argument('--epochs',type=int,default=20)
    parser.add_argument('--batch-size',type=int,default=32)
    parser.add_argument('--output',type=Path,default=ROOT/'models/signs.onnx')
    parser.add_argument('--init-from',type=Path,help='Backbone checkpoint (.pdparams) saved by an earlier run')
    parser.add_argument('--lr',type=float,default=.001,help='Use e.g. 0.0003 when fine-tuning')
    args = parser.parse_args()
    if args.init_from and not args.init_from.is_file():
        parser.error('--init-from file not found')
    if not np.isfinite(args.lr) or args.lr<=0:
        parser.error('--lr must be finite and positive')
    if min(args.epochs,args.batch_size)<1:
        parser.error('Epochs and batch size must be positive')
    counts = {s:sum(1 for _ in examples(DATA,s,args.include)) for s in ('train','val')}
    print('Training and validation clips:',counts)
    if not all(counts.values()):
        parser.error('No training or validation clips. Collect S01-S03 and S04 or extract INCLUDE first.')
    if args.include!='none' and not (DATA/'include/keypoints'/args.include/'train').exists():
        parser.error('Extract INCLUDE first or select --include none for clinical only.')
    sets = load(DATA,args.include)
    # The split definition is stored in the model so the evaluation can prove the test signer was held out.
    train(sets['train'],sets['val'],args.output,args.epochs,args.batch_size,
          provenance=dict(splits=SPLITS,include=args.include,epochs=args.epochs),
          init_from=args.init_from,lr=args.lr)


if __name__=='__main__':
    main()
