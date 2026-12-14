import torch.nn as nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence
from .url_encoding import VOCAB_SIZE


class URLBiLSTM(nn.Module):
    def __init__(self, emb=64, hidden=128, layers=2, dropout=0.3):
        super().__init__()
        self.embed = nn.Embedding(VOCAB_SIZE, emb, padding_idx=0)
        self.lstm = nn.LSTM(
            emb,
            hidden,
            layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout if layers > 1 else 0.0,
        )
        self.drop = nn.Dropout(dropout)
        self.fc = nn.Linear(hidden * 2, 1)

    def forward(self, x):  # x: (B, L) int64
        lengths = (x != 0).sum(1).clamp(min=1).cpu()
        packed = pack_padded_sequence(
            self.embed(x), lengths, batch_first=True, enforce_sorted=False
        )
        packed_h, _ = self.lstm(packed)
        h, _ = pad_packed_sequence(packed_h, batch_first=True, total_length=x.size(1))
        mask = (x != 0).unsqueeze(-1)
        pooled = (h * mask).sum(1) / mask.sum(1).clamp(min=1)  # masked mean pooling
        return self.fc(self.drop(pooled)).squeeze(-1)  # logit
