"""Training graph. The call runs the corresponding ONNX graph on CPU."""
import paddle
from paddle import nn
from .normalize import FEATURES

HIDDEN = 128


class SignNet(nn.Layer):
    def __init__(self, classes):
        super().__init__()
        self.project = nn.Linear(FEATURES,96)
        self.conv1 = nn.Conv1D(96,96,5,padding=2)
        self.conv2 = nn.Conv1D(96,128,3,padding=1)
        self.gru = nn.GRU(128,HIDDEN,direction='bidirectional')
        self.attention = nn.Linear(2*HIDDEN,1)
        self.dropout = nn.Dropout(0.25)
        self.head = nn.Linear(2*HIDDEN,classes)

    def forward(self,x):
        x = self.project(x).transpose([0,2,1])
        x = paddle.nn.functional.relu(self.conv1(x))
        x = paddle.nn.functional.relu(self.conv2(x))
        sequence,_ = self.gru(x.transpose([0,2,1]))
        weights = paddle.nn.functional.softmax(self.attention(sequence),axis=1)
        pooled = (weights*sequence).sum(axis=1)
        return self.head(self.dropout(pooled))
