"""Build the CPU inference graph from AI4Bharat OpenHands checkpoints_v1."""
import csv
import hashlib
import io
import json
import os
import pickle
import re
import urllib.request
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parent / 'models' / 'openhands'
URL = 'https://github.com/AI4Bharat/OpenHands/releases/download/checkpoints_v1/'
HASHES = {
    'include_metadata.zip':'f4d229aaf56cc85266feb9d8526407513382113294dbe75fc3772f881d0fc6e3',
    'include_stgcn.zip':'bf79d52c168c5db98ad6c403846abd8712241eae7f5f1d40233eb3eae8c9346e',
}


def archive(name):
    path = ROOT / name
    if not path.exists():
        print('Downloading', name, flush=True)
        with urllib.request.urlopen(URL+name, timeout=120) as response:
            data = response.read(34000000)
    else:
        data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != HASHES[name]:
        raise ValueError('Unexpected SHA-256 for '+name+'. Check the original checkpoints_v1 release.')
    if not path.exists():
        path.write_bytes(data)
    return zipfile.ZipFile(io.BytesIO(data))


def vocabulary():
    # OpenHands INCLUDEDataset sorts the original Word field before cleaning.
    with archive('include_metadata.zip') as z:
        def read(split):
            data=z.read('Train_Test_Split/'+split+'_include.csv').decode('utf-8-sig')
            return sorted({r['Word'] for r in csv.DictReader(io.StringIO(data))})
        raw=read('train')
        test=read('test')
    clean=lambda s:re.sub(r'^\d+\.\s*','',s).strip().upper()
    if len(raw)!=263 or len(test)!=263:
        raise ValueError('Unexpected vocabulary size')
    labels=[]
    for a,b in zip(raw,test):
        name=clean(a)
        if name==clean(b).replace(' ',''):
            name=clean(b)
        labels.append(name)
    if len(set(labels))!=263:
        raise ValueError('Duplicate display labels')
    return labels


def rebuild(storage,offset,shape,strides,*unused):
    if offset or storage.size!=int(np.prod(shape)):
        raise ValueError('Unsupported checkpoint view')
    view=storage.reshape(shape)
    if shape and tuple(v//view.itemsize for v in view.strides)!=tuple(strides):
        raise ValueError('Non-contiguous checkpoint tensor')
    return view


class TensorReader(pickle.Unpickler):
    """Only the pinned release's tensor records, no arbitrary imports or callbacks."""
    def find_class(self,module,name):
        allowed={('collections','OrderedDict'):OrderedDict,
                 ('torch','FloatStorage'):'<f4',('torch','LongStorage'):'<i8',
                 ('torch._utils','_rebuild_tensor_v2'):rebuild,
                 ('pytorch_lightning.callbacks.early_stopping','EarlyStopping'):'early',
                 ('pytorch_lightning.callbacks.model_checkpoint','ModelCheckpoint'):'checkpoint'}
        if (module,name) not in allowed:
            raise pickle.UnpicklingError('Unexpected checkpoint object')
        return allowed[module,name]

    def persistent_load(self,ref):
        kind,dtype,key,_,count=ref
        if kind!='storage' or dtype not in ('<f4','<i8') or not key.isdigit():
            raise ValueError('Unsupported storage')
        return np.frombuffer(self.z.read('archive/data/'+key),dtype=dtype,count=count)


def weights():
    with archive('include_stgcn.zip') as outer:
        data=outer.read('include/st_gcn/epoch=215-step=23543.ckpt')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        reader=TensorReader(io.BytesIO(z.read('archive/data.pkl')))
        reader.z=z
        return {k.removeprefix('model.'):v for k,v in reader.load()['state_dict'].items()}


def convert(w, labels):
    # AI4Bharat/OpenHands ST-GCN inference, checkpoints_v1. The adjacency
    # and edge importance come from this checkpoint, not a guessed graph.
    from training.export_onnx import field, many, attr, info
    nodes, tensors = [], []

    def constant(data):
        name='c'+str(len(tensors))
        a=np.asarray(data)
        code=7 if a.dtype==np.int64 else 1
        if code==1 and a.dtype!=np.float32:
            raise ValueError('Unexpected weight type')
        tensors.append(many(1,a.shape)+field(2,code)+field(8,name)+field(9,a.tobytes()))
        return name

    def op(kind,*args,**params):
        name='x'+str(len(nodes)) if kind!='Softmax' else 'probabilities'
        nodes.append(many(1,args)+field(2,name)+field(4,kind)+many(5,[attr(k,v) for k,v in params.items()]))
        return name

    def reshape(x,dims):
        return op('Reshape',x,constant(np.asarray(dims,dtype=np.int64)))

    def bn(x,base):
        params=[constant(w[base+'.'+key]) for key in ('weight','bias','running_mean','running_var')]
        return op('BatchNormalization',x,*params)

    def conv(x,base,stride=1,pad=0):
        return op('Conv',x,constant(w[base+'.weight']),constant(w[base+'.bias']),
                  strides=[stride,1],pads=[pad,0,pad,0])

    x=op('Transpose','pose',perm=[0,3,1,2])
    x=bn(reshape(x,[1,54,-1]),'encoder.data_bn')
    x=op('Transpose',reshape(x,[1,27,2,-1]),perm=[0,2,3,1])
    for i in range(10):
        base='encoder.st_gcn_networks.'+str(i)+'.'
        stride=2 if i in (4,7) else 1
        res=x
        if stride==2:
            res=bn(conv(x,base+'residual.0',stride),base+'residual.1')
        adj=w['encoder.A']*w['encoder.edge_importance.'+str(i)]
        channels=w[base+'tcn.0.weight'].size
        x=reshape(conv(x,base+'gcn.conv'),[1,len(adj),channels,-1,27])
        x=op('Einsum',x,constant(adj),equation='nkctv,kvw->nctw')
        x=op('Relu',bn(x,base+'tcn.0'))
        x=bn(conv(x,base+'tcn.2',stride,4),base+'tcn.3')
        x=op('Relu',op('Add',x,res) if i else x)
    x=op('Flatten',op('GlobalAveragePool',x),axis=1)
    x=op('Gemm',x,constant(w['decoder.classifier.weight']),constant(w['decoder.classifier.bias']),transB=1)
    op('Softmax',x,axis=1)
    graph=(many(1,nodes)+field(2,'OpenHands-INCLUDE-ST-GCN')+many(5,tensors)
           +field(11,info('pose',[1,2,None,27]))+field(12,info('probabilities',[1,len(labels)])))
    meta=json.dumps(dict(labels=labels,source=URL,sha256=HASHES,layout='minimal_27'))
    return field(1,8)+field(2,'mauna-setu')+field(7,graph)+field(8,field(2,13))+field(14,field(1,'openhands')+field(2,meta))


def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    labels=vocabulary()
    data=convert(weights(),labels)
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    engine=ort.InferenceSession(data,opts,providers=['CPUExecutionProvider'])
    for t in (16,43):
        scores=engine.run(None,{'pose':np.zeros((1,2,t,27),dtype=np.float32)})[0]
        if scores.shape!=(1,263) or not np.isclose(scores.sum(),1):
            raise ValueError('Smoke test failed')
    tmp=ROOT/'include_stgcn.onnx.part'
    tmp.write_bytes(data)
    os.replace(tmp,ROOT/'include_stgcn.onnx')
    (ROOT/'vocabulary.txt').write_text('\n'.join(sorted(labels))+'\n',encoding='utf-8')
    print('Installed OpenHands INCLUDE ST-GCN, 263 isolated signs. Run python run.py --openhands.')


if __name__=='__main__':
    main()
