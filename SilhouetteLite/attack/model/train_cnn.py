"""Train the small CNN on the same stratified 80/20 split as the random forest.

10% of the training part is held back for validation (to pick the best epoch);
the test part is only used once, at the end, so the CNN and the random forest
are scored on exactly the same unseen traces.

    python -m attack.model.train_cnn [epochs]

Writes attack/model/cnn_model.pt and attack/results/cnn/ (metrics.json with
accuracy, baseline and per-site precision/recall, plus the confusion matrix).
"""

import json
import sys
import time

import numpy as np
import torch
from sklearn.model_selection import train_test_split
from torch import nn

from attack.config import DATA_DIR, RESULTS_DIR, SEED
from attack.evaluate import evaluate, print_summary, save_results
from attack.load_dataset import _label, split
from attack.model.cnn import CNN_PATH, TRACE_LEN, SmallCNN

BATCH = 128


def batches(X, y, idx, shuffle, rng):
    order = rng.permutation(idx) if shuffle else np.asarray(idx)
    for start in range(0, len(order), BATCH):
        # Keep batch order as given: predict_idx compares outputs to y[idx] in that order.
        b = order[start:start + BATCH]
        xb = torch.from_numpy(X[b, :TRACE_LEN].astype(np.float32)).unsqueeze(1)
        yield xb, torch.from_numpy(y[b])


@torch.no_grad()
def predict_idx(model, X, y, idx):
    model.eval()
    preds = []
    for xb, _ in batches(X, y, idx, False, None):
        preds.append(model(xb).argmax(dim=1).numpy())
    return np.concatenate(preds)


def train(epochs=8):
    torch.manual_seed(SEED)
    rng = np.random.default_rng(SEED)

    X = np.load(DATA_DIR / "X.npy")            # int8, ~0.5 GB in RAM
    labels = [_label(v) for v in np.load(DATA_DIR / "y.npy")]
    sites = sorted(set(labels))
    site_id = {s: i for i, s in enumerate(sites)}
    y = np.array([site_id[s] for s in labels], dtype=np.int64)

    # Same split as train_classifier (same seed and stratification).
    train_idx, test_idx, train_lab, _ = split(list(range(len(labels))), labels)
    fit_idx, val_idx = train_test_split(train_idx, test_size=0.1, random_state=SEED, stratify=train_lab)
    print(f"{len(fit_idx)} train / {len(val_idx)} validation / {len(test_idx)} test traces, {len(sites)} sites")

    model = SmallCNN(len(sites))
    print(f"{sum(p.numel() for p in model.parameters()):,} weights, {torch.get_num_threads()} CPU threads")
    opt = torch.optim.Adam(model.parameters(), lr=2e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=2e-3, total_steps=epochs * ((len(fit_idx) + BATCH - 1) // BATCH))
    loss_fn = nn.CrossEntropyLoss()

    best_val, history = -1.0, []
    for epoch in range(1, epochs + 1):
        model.train()
        t0, total_loss, n = time.time(), 0.0, 0
        for step, (xb, yb) in enumerate(batches(X, y, fit_idx, True, rng), start=1):
            opt.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
            sched.step()
            total_loss += loss.item() * len(yb)
            n += len(yb)
            if step % 100 == 0:
                print(f"  epoch {epoch} step {step}: loss {total_loss / n:.3f} ({time.time() - t0:.0f}s)", flush=True)

        val_acc = float((predict_idx(model, X, y, val_idx) == y[val_idx]).mean())
        history.append({"epoch": epoch, "loss": total_loss / n, "val_acc": val_acc,
                        "seconds": round(time.time() - t0)})
        print(f"epoch {epoch}: loss {total_loss / n:.3f}  val acc {val_acc:.3f}  ({time.time() - t0:.0f}s)", flush=True)
        if val_acc > best_val:
            best_val = val_acc
            CNN_PATH.parent.mkdir(parents=True, exist_ok=True)
            torch.save({"state_dict": model.state_dict(), "sites": sites, "epoch": epoch}, CNN_PATH)

    # Score the best epoch once on the untouched test split.
    ckpt = torch.load(CNN_PATH, map_location="cpu", weights_only=True)
    model.load_state_dict(ckpt["state_dict"])
    pred = predict_idx(model, X, y, test_idx)
    y_true = [sites[i] for i in y[test_idx]]
    y_pred = [sites[i] for i in pred]

    metrics = evaluate(y_true, y_pred)
    metrics["best_epoch"] = ckpt["epoch"]
    metrics["history"] = history
    print()
    print_summary(metrics)
    out_dir = RESULTS_DIR / "cnn"
    save_results(metrics, out_dir, y_true, y_pred)
    print(f"saved model -> {CNN_PATH}\nsaved metrics -> {out_dir}")
    return metrics


if __name__ == "__main__":
    train(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
