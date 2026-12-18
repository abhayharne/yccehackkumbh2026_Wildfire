"""Recompute development predictions from saved models. Never touch the test split."""
import json
import numpy as np
import paddle
from training import train_csltr as c
from training import train_isl500 as h
from recognizer.normalize import normalize

def verify_ctc():
    # The two-frame paths for the single token 1 are 11, 10 and 01.
    logits=paddle.to_tensor(np.log([[[.4,.6]],[[.3,.7]]]).astype('float32'))
    cost=c.stable_ctc(logits,np.array([[1]],dtype='int32'),[1])
    np.testing.assert_allclose(cost.item(),-np.log(1-.4*.3),rtol=1e-5)
    assert c.collapse([1,1,0,1,2,2])==[1,1,2]
    records=json.loads((c.OUT/'manifest.json').read_text(encoding='utf8'))
    train,val,vocab=c.partition(records)
    assert not {r['sentence'] for r in train}&{r['sentence'] for r in val}
    assert not {r['id'] for r in train}&{r['id'] for r in val}
    meta=json.loads((c.MODEL/'metrics.json').read_text(encoding='utf8'))
    assert vocab==meta['vocab']
    net=c.GlossNet(len(vocab))
    net.set_state_dict(paddle.load(str(c.MODEL/'gloss.pdparams')))
    net.eval()
    rows=c.data(val,vocab)
    with paddle.no_grad():
        logits=net(paddle.to_tensor(np.stack([normalize(x) for x,_ in rows]))).numpy()
    assert np.isfinite(logits).all()
    predictions=[]
    for r,ids,(_,ref) in zip(val,logits.argmax(-1),rows):
        hyp=c.collapse(ids)
        predictions.append(dict(id=r['id'],reference=r['gloss'],predicted=[vocab[i] for i in hyp],
                                errors=c.distance(ref,hyp)))
    errors=sum(p['errors'] for p in predictions)
    tokens=sum(len(p['reference']) for p in predictions)
    assert np.isclose(errors/tokens,meta['validation_gloss_error'])
    (c.MODEL/'validation.json').write_text(json.dumps(predictions,indent=2),encoding='utf8')
    print('CSLTR',len(train),'train,',len(val),'dev,',errors,'edits /',tokens,'reference glosses')

def verify_hands():
    meta=json.loads((h.MODEL/'metrics.json').read_text(encoding='utf8'))
    with np.load(h.MODEL/'hands.npz',allow_pickle=False) as saved:
        labels=saved['labels'].tolist()
        assert sorted(meta['counts'])==labels and np.isfinite(saved['centres']).all()
    samples=[]
    for path in sorted(h.CACHE.glob('ISL_DATA_USER*/*.h5')):
        user=int(path.parent.name[-3:])
        if user>13:
            continue
        try:
            raw=h.read(path)
            x=h.embed(raw)
        except (ValueError,KeyError,OSError):
            continue
        samples.append((user,h.label(path.name),x))
    assert samples
    if len(meta['users'])==2:
        # Refit without the evaluated signer. Never evaluate the final refit on itself.
        for rec in meta['common_label_predictions']:
            other=[r for r in samples if r[0]!=rec['signer']]
            labels=sorted({r[1] for r in other}&{r[1] for r in samples if r[0]==rec['signer']})
            centres=h.prototypes(other,labels)
            x=next(x for u,w,x in samples if u==rec['signer'] and w==rec['actual'])
            assert labels[h.rank(x,centres)[0]]==rec['prediction']
    print('ISL500',meta['training_clips'],'clips,',len(meta['counts']),'labels')

if __name__=='__main__':
    verify_ctc()
    verify_hands()
