"""Small fixed graph exporter for SignNet, opset 13.

No conversion service is needed. This writes just the ONNX protobuf fields used
by the graph below. Every export must match the training backend numerically.
Schema: https://github.com/onnx/onnx/blob/main/onnx/onnx.proto
"""
import numpy as np
import onnxruntime as ort

from recognizer.normalize import FRAMES, FEATURES



def varint(n):
    buf = bytearray()
    while n>=128:
        buf.append((n & 127)|128)
        n >>= 7
    return bytes(buf)+bytes([n])


def field(tag,value):
    if isinstance(value,int):
        return varint(tag<<3)+varint(value)
    if isinstance(value,str):
        value = value.encode()
    return varint((tag<<3)|2)+varint(len(value))+value


def many(tag,items):
    return b''.join(field(tag,x) for x in items)


def info(name,shape):
    dims = many(1,[field(2,'batch') if n is None else field(1,n) for n in shape])
    return field(1,name)+field(2,field(1,field(1,1)+field(2,dims)))


def attr(name,value):
    if isinstance(value,list):
        return field(1,name)+field(20,7)+many(8,value)
    if isinstance(value,str):
        return field(1,name)+field(20,3)+field(4,value)
    return field(1,name)+field(20,2)+field(3,value)


def graph_bytes(net,classes):
    from recognizer.model import HIDDEN
    params = {k:v.numpy() for k,v in net.state_dict().items()}
    nodes, tensors = [],[]

    def constant(key,value=None):
        a = params[key] if value is None else value
        code = 7 if a.dtype==np.int64 else 1
        tensors.append(many(1,a.shape)+field(2,code)+field(8,key)+field(9,a.tobytes()))
        return key

    def op(kind,name,*args,**opts):
        attrs = [attr(k,v) for k,v in opts.items()]
        nodes.append(many(1,args)+field(2,name)+field(4,kind)+many(5,attrs))
        return name

    def linear(key,x):
        y = op('MatMul',key+'_mm',x,constant(key+'.weight'))
        return op('Add',key,y,constant(key+'.bias'))

    x = linear('project','features')
    x = op('Transpose','channels',x,perm=[0,2,1])
    for key,pad in [('conv1',2),('conv2',1)]:
        x = op('Conv',key,x,constant(key+'.weight'),constant(key+'.bias'),pads=[pad,pad])
        x = op('Relu',key+'_relu',x)
    x = op('Transpose','time',x,perm=[2,0,1])

    def gates(key):
        # Paddle stores reset, update, candidate. ONNX expects update first.
        t = np.stack([params['gru.'+key+'_l0'+suffix] for suffix in ('','_reverse')])
        r,z,h = np.split(t,3,axis=1)
        return np.concatenate([z,r,h],axis=1)

    weights = constant('W',gates('weight_ih'))
    recurrent = constant('R',gates('weight_hh'))
    bias = constant('B',np.concatenate([gates('bias_ih'),gates('bias_hh')],axis=1))
    x = op('GRU','gru',x,weights,recurrent,bias,direction='bidirectional',
           hidden_size=HIDDEN,linear_before_reset=1)
    x = op('Transpose','sequence',x,perm=[2,0,1,3])
    x = op('Reshape','encoded',x,constant('dims',np.array([0,FRAMES,HIDDEN*2],dtype=np.int64)))
    scores = op('Softmax','weights',linear('attention',x),axis=1)
    weighted = op('Mul','weighted',x,scores)
    pooled = op('ReduceSum','pool',weighted,constant('axis',np.array([1],dtype=np.int64)),keepdims=0)
    op('Softmax','probabilities',linear('head',pooled),axis=1)
    graph = (many(1,nodes)+field(2,'MAUNA-Setu')+many(5,tensors)
             +field(11,info('features',[None,FRAMES,FEATURES]))
             +field(12,info('probabilities',[None,classes])))
    return field(1,8)+field(2,'mauna-setu')+field(7,graph)+field(8,field(2,13))


def export(net,classes,sample):
    import paddle
    net.eval()
    data = graph_bytes(net,classes)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    engine = ort.InferenceSession(data,options,providers=['CPUExecutionProvider'])
    with paddle.no_grad():
        expected = paddle.nn.functional.softmax(net(paddle.to_tensor(sample)),axis=-1).numpy()
    actual = engine.run(None,{'features':sample})[0]
    np.testing.assert_allclose(actual,expected,atol=1e-5,rtol=1e-4)
    return data
