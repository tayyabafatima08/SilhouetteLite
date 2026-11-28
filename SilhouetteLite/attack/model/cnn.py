"""Small 1D CNN attack (optional extension to the random forest).

Input is the raw direction sequence itself (+1 / -1 per cell, zero-padded to
5,000 cells), so unlike the random forest it learns its own features. It is
deliberately small (about 100k weights, strided first layers) so it trains on
a laptop CPU; the Deep Fingerprinting CNN [Sirinam et al. 2018] is far larger
and needs a GPU.
"""

import numpy as np
import torch
from torch import nn

from attack.config import ATTACK_DIR

CNN_PATH = ATTACK_DIR / "model" / "cnn_model.pt"
TRACE_LEN = 5000


class SmallCNN(nn.Module):
    def __init__(self, n_classes):
        super().__init__()

        def block(c_in, c_out, kernel, stride, pool):
            layers = [nn.Conv1d(c_in, c_out, kernel, stride=stride, padding=kernel // 2),
                      nn.BatchNorm1d(c_out), nn.ReLU()]
            if pool:
                layers.append(nn.MaxPool1d(pool))
            return layers

        self.features = nn.Sequential(
            *block(1, 32, 8, 4, None),    # 5000 -> 1250
            *block(32, 64, 8, 2, 4),      # 1250 -> 625 -> 156
            *block(64, 128, 8, 1, 4),     # 156 -> 39
            nn.Dropout(0.1),
        )
        # Max and mean over time: "did this pattern happen" and "how much of it".
        self.classifier = nn.Sequential(nn.Dropout(0.3), nn.Linear(256, n_classes))

    def forward(self, x):
        h = self.features(x)
        pooled = torch.cat([h.amax(dim=2), h.mean(dim=2)], dim=1)
        return self.classifier(pooled)


def to_tensor(traces):
    """list/array of traces -> float tensor (batch, 1, TRACE_LEN), zero-padded."""
    batch = np.zeros((len(traces), TRACE_LEN), dtype=np.float32)
    for i, t in enumerate(traces):
        t = np.asarray(t, dtype=np.float32)[:TRACE_LEN]
        batch[i, : len(t)] = t
    return torch.from_numpy(batch).unsqueeze(1)


_loaded = None


def load():
    global _loaded
    if _loaded is None:
        if not CNN_PATH.exists():
            raise FileNotFoundError(f"No CNN at {CNN_PATH}. Run: python -m attack.model.train_cnn")
        ckpt = torch.load(CNN_PATH, map_location="cpu", weights_only=True)
        model = SmallCNN(len(ckpt["sites"]))
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        _loaded = (model, ckpt["sites"])
    return _loaded


@torch.no_grad()
def predict_batch(traces, batch_size=256):
    """Returns a list of {"site", "confidence"} like attack.model.predict.predict."""
    model, sites = load()
    out = []
    for start in range(0, len(traces), batch_size):
        probs = torch.softmax(model(to_tensor(traces[start:start + batch_size])), dim=1)
        conf, idx = probs.max(dim=1)
        out.extend({"site": sites[i], "confidence": float(c)} for i, c in zip(idx.tolist(), conf))
    return out
