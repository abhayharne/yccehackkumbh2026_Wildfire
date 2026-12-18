"""Train a separate gloss-sequence recognizer on the ISL-CSLTR frame release."""
import argparse, json, os, time
from pathlib import Path
import numpy as np
import paddle
from paddle import nn
from recognizer.normalize import normalize, augment, FRAMES
from recognizer.model import SignNet, HIDDEN
from training.csltr_frames import OUT, ROOT

MODEL=ROOT/'models'/'csltr'
# Folders 1..7 are recording variants, not verified signer IDs. Use unseen
# sentences with in-vocabulary tokens for development and no signer claims.
VAL={'how can i help you','do you need something','why are you angry'}
RESERVE={'can i help you','what you want','why are you crying','do not worry'}
class GlossNet(nn.Layer):
    def __init__(self,n):
        super().__init__()
        base=SignNet(n)
        self.project=base.project
        self.conv1=base.conv1
        self.conv2=base.conv2
        self.gru=base.gru
        self.dropout=nn.Dropout(.15)
        self.head=nn.Linear(HIDDEN*2,n)

    def forward(self,x):
        x=nn.functional.layer_norm(self.project(paddle.clip(x,-6.,6.)),[96]).transpose([0,2,1])
        x=nn.functional.relu(self.conv1(x))
        x=nn.functional.relu(self.conv2(x)).transpose([0,2,1])
        x,_=self.gru(nn.functional.layer_norm(x,[128]))
        return self.head(self.dropout(x))

def collapse(ids):
    return [int(v) for i,v in enumerate(ids) if v and (i==0 or ids[i-1]!=v)]

def distance(ref,hyp):
    row=list(range(len(hyp)+1))
    for i,r in enumerate(ref):
        nxt=[i+1]
        for j,h in enumerate(hyp):
            nxt.append(min(nxt[-1]+1,row[j+1]+1,row[j]+int(r!=h)))
        row=nxt
    return row[-1]

def stable_ctc(logits,target,lengths):
    """Log-domain forward algorithm with blank index zero and no padded time."""
    batch,width=target.shape
    seq=np.zeros((batch,2*width+1),dtype=np.int64)
    seq[:,1::2]=target
    jump=np.zeros_like(seq,dtype=bool)
    jump[:,2:]=(seq[:,2:]!=0)&(seq[:,2:]!=seq[:,:-2])
    penalty=paddle.to_tensor(np.where(jump,0.,-1.e20).astype('float32'))
    state=np.full(seq.shape,-1.e20,dtype='float32')
    state[:,0]=0.
    alpha=paddle.to_tensor(state)
    left=paddle.full([batch,2],-1.e20,dtype='float32')
    indices=paddle.to_tensor(seq).unsqueeze(0).tile([logits.shape[0],1,1])
    probs=paddle.take_along_axis(nn.functional.log_softmax(logits,axis=-1),indices,axis=2)
    for emit in paddle.unstack(probs,axis=0):
        padded=paddle.concat([left,alpha],axis=1)
        alpha=emit+paddle.logsumexp(paddle.stack([alpha,padded[:,1:-1],padded[:,:-2]+penalty]),axis=0)
    end=paddle.to_tensor(np.asarray(lengths,dtype='int64'))
    last=paddle.take_along_axis(alpha,paddle.stack([2*end-1,2*end],axis=1),axis=1)
    return (-paddle.logsumexp(last,axis=1)/end.astype('float32')).mean()

def partition(records):
    train,dev=[],[]
    seen=set()
    for r in records:
        if 'error' in r or r['id'] in seen or r['sentence'] in RESERVE:
            continue
        seen.add(r['id'])
        (dev if r['sentence'] in VAL else train).append(r)
    vocab=sorted({w for r in train for w in r['gloss']})
    dev=[r for r in dev if set(r['gloss']).issubset(vocab)]
    if not dev or not train:
        raise ValueError('Insufficient data for disjoint sentence validation')
    return train,dev,['<blank>']+vocab

def data(rows,vocab):
    return [(np.load(OUT/(r['id']+'.npy'),allow_pickle=False),
             [vocab.index(w) for w in r['gloss']]) for r in rows]

def save(model,meta,out):
    out.mkdir(parents=True,exist_ok=True)
    paddle.save(model.state_dict(),str(out/'temp.pdparams'))
    (out/'temp.pdparams').replace(out/'gloss.pdparams')
    (out/'temp.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
    (out/'temp.json').replace(out/'metrics.json')

def fit(manifest,epochs,out,init=None):
    paddle.set_device('cpu')
    paddle.seed(42)
    rng=np.random.default_rng(42)
    records=json.loads(manifest.read_text(encoding='utf8'))
    train,dev,vocab=partition(records)
    a,b=data(train,vocab),data(dev,vocab)
    net=GlossNet(len(vocab))
    if init:
        old=paddle.load(str(init))
        weights=net.state_dict()
        for k in weights:
            if not k.startswith('head.'):
                weights[k]=old[k]
        net.set_state_dict(weights)
    opt=paddle.optimizer.AdamW(learning_rate=.001,parameters=net.parameters(),
                               grad_clip=nn.ClipGradByGlobalNorm(3.0))
    val=paddle.to_tensor(np.stack([normalize(x) for x,_ in b]))
    best=(float('inf'),float('inf'),0,float('inf'))
    print('CTC train',len(a),'dev',len(b),'glosses',len(vocab)-1,flush=True)
    for epoch in range(1,epochs+1):
        net.train()
        losses=[]
        order=rng.permutation(len(a))
        for start in range(0,len(a),24):
            batch=[a[i] for i in order[start:start+24]]
            augmented=[]
            for v,_ in batch:
                if rng.random()<.35:
                    try:
                        augmented.append(normalize(augment(v,rng)))
                        continue
                    except ValueError:
                        # Random frame removal can eliminate a short hand track.
                        pass
                augmented.append(normalize(v))
            x=np.stack(augmented)
            lengths=[len(y) for _,y in batch]
            target=np.zeros((len(batch),max(lengths)),dtype='int32')
            for i,(_,y) in enumerate(batch):
                target[i,:len(y)]=y
            logits=net(paddle.to_tensor(x)).transpose([1,0,2])
            logits=12*paddle.tanh(logits/12)
            loss=stable_ctc(logits,target,lengths)
            if not np.isfinite(loss.item()):
                raise ValueError('Nonfinite CTC loss')
            loss.backward()
            opt.step()
            opt.clear_grad()
            losses.append(loss.item())
        net.eval()
        with paddle.no_grad():
            pred=net(val).argmax(-1).numpy()
        errors=[distance(y,collapse(p)) for (_,y),p in zip(b,pred)]
        ger=sum(errors)/sum(len(y) for _,y in b)
        exact=errors.count(0)/len(b)
        mean=float(np.mean(losses))
        print(f'Epoch {epoch} loss {mean:.4f} dev gloss error {ger:.3f} exact {exact:.3f}',flush=True)
        if epoch==epochs:
            save(net,dict(source='ISL-CSLTR 10.17632/kcmpdxky7p.1',vocab=vocab,epoch=epoch,
                 train_sequences=len(a),validation_sequences=len(b),validation_gloss_error=ger,
                 validation_exact=exact,loss=mean,test_used=False),out/'last')
        distinct=len({tuple(collapse(p)) for p in pred})
        # A collapsed model can minimize edit distance by always emitting a
        # frequent pronoun. Prefer models that actually vary across inputs.
        score=(distinct<3,ger,-exact,mean)
        if score<best:
            best=score
            save(net,dict(source='ISL-CSLTR 10.17632/kcmpdxky7p.1',vocab=vocab,epoch=epoch,
                 init=str(init),train_sequences=len(a),validation_sequences=len(b),
                 training_sentences=len({r['sentence'] for r in train}),
                 validation_sentences=sorted({r['sentence'] for r in dev}),
                 validation_gloss_error=ger,validation_exact=exact,loss=mean,distinct_predictions=distinct,
                 split='sentence-disjoint, signer identities unverified',test_used=False,
                 excluded=sum('error' in r for r in records),manifest=manifest.name),out)

def predict(rows,folder=MODEL):
    vocab=json.loads((folder/'metrics.json').read_text(encoding='utf8'))['vocab']
    net=GlossNet(len(vocab))
    net.set_state_dict(paddle.load(str(folder/'gloss.pdparams')))
    net.eval()
    with paddle.no_grad():
        ids=net(paddle.to_tensor(normalize(rows)[None])).argmax(-1).numpy()[0]
    return [vocab[i] for i in collapse(ids)]

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--epochs',type=int,default=35)
    cli.add_argument('--init',type=Path)
    cli.add_argument('--wait',action='store_true')
    cli.add_argument('--pilot',action='store_true')
    args=cli.parse_args()
    manifest=OUT/('progress.json' if args.pilot else 'manifest.json')
    while args.wait and not manifest.is_file():
        time.sleep(10)
    fit(manifest,args.epochs,MODEL.with_name('csltr-pilot') if args.pilot else MODEL,args.init)
