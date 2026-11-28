# Attack Results

## Setup
- Dataset: undefended closed-world Tor traces (Wang / Tik-Tok "Undefended"), 95 sites,
  all ~105,000 traces (about 1,100 per site).
- Each trace is reduced to its +1 / -1 direction sequence (the sign of each packet),
  truncated and padded to 5,000 cells.
- Features: 67 traffic-shape features (counts, bursts, first-20 directions,
  20 chunk out-fractions, 20 cumulative samples).
- Model: random forest, 150 trees, min_samples_leaf=5, stratified 80/20 split,
  seed 42. Saved compressed (the model file is ~61 MB).

## Headline result
- Accuracy: 0.918
- Random-guess baseline (1/95): 0.011
- The attack beats the baseline by +0.908. It identifies the visited site about
  92% of the time from encrypted traffic shape alone, without decrypting anything.

## Per-site performance
Results are even across sites, not driven by a few easy ones:

| Metric (macro-averaged over 95 sites) | Value |
|---|---|
| Precision | 0.919 |
| Recall | 0.918 |
| F1 | 0.918 |

Hardest sites (lowest F1):

| Site | Precision | Recall | F1 |
|---|---|---|---|
| site_58 | 0.82 | 0.77 | 0.80 |
| site_13 | 0.79 | 0.82 | 0.80 |
| site_62 | 0.82 | 0.79 | 0.80 |
| site_76 | 0.82 | 0.79 | 0.81 |
| site_67 | 0.85 | 0.80 | 0.82 |

Easiest sites (highest F1):

| Site | Precision | Recall | F1 |
|---|---|---|---|
| site_69 | 1.00 | 0.99 | 0.99 |
| site_52 | 1.00 | 0.98 | 0.99 |
| site_24 | 0.98 | 0.98 | 0.98 |
| site_07 | 0.98 | 0.98 | 0.98 |
| site_43 | 0.98 | 0.98 | 0.98 |

The full per-site table is in `attack/results/metrics.json`; the confusion matrix is
in `attack/results/confusion_matrix.csv`.

## What leaks the most
Top random-forest feature importances:

| Feature | Importance |
|---|---|
| out | 0.042 |
| out_ratio | 0.041 |
| chunk_out_1 | 0.038 |
| chunk_out_19 | 0.036 |
| in | 0.035 |
| chunk_out_18 | 0.034 |
| chunk_out_0 | 0.032 |
| cum_2 | 0.031 |
| total | 0.031 |
| cum_1 | 0.030 |

The outgoing/incoming balance (`out`, `out_ratio`, `in`, `total`), how the outgoing
share is spread across the load (`chunk_out_*`), and the cumulative shape (`cum_*`)
are the strongest signals. Direction distribution dominates on this dataset.

## Notes and limitations
- This is the undefended baseline. The defense track measures how much dummy-cell
  padding lowers this accuracy and what it costs in bandwidth — that is the
  privacy-versus-cost result.
- A random forest on summary features is deliberately simple; deep models in the
  literature reach higher accuracy but are out of scope here.
- The model is lightly regularised (min_samples_leaf=5) and compressed to keep the
  saved file small enough to share; this trades ~1.5% accuracy for a ~50x smaller
  model.
## Optional extension: small 1D CNN
A second attack that learns its own features from the raw direction sequence instead of
using our 67 hand-made features (`attack/model/cnn.py`, `attack/model/train_cnn.py`).

- Model: 3 strided 1D convolution blocks (32 / 64 / 128 filters, kernel 8) with batch
  norm and max pooling, then max- and mean-pooling over time and one linear layer.
  About 107k weights, kept small so it trains on a laptop CPU (the Deep Fingerprinting
  CNN is far larger and needs a GPU).
- Input: the first 5,000 cells (+1 / -1, zero-padded).
- Training: same stratified 80/20 split and seed as the random forest; 10% of the
  training part held back to pick the best epoch. Adam with a one-cycle learning rate,
  batch 128, 8 epochs (about 11 minutes per epoch on 2 CPU threads). Best validation
  accuracy at epoch 7.

| Attack (same 21,146 test traces) | Accuracy | Macro precision | Macro recall | Macro F1 |
|---|---|---|---|---|
| Random forest, 67 features | 0.918 | 0.919 | 0.918 | 0.918 |
| Small CNN, raw sequence | **0.949** | 0.950 | 0.949 | 0.949 |

The CNN beats the random forest by about 3 points without any hand-made features,
which matches the literature's finding that deep models are the stronger attack.
Hardest sites for the CNN: site_49 (F1 0.79), site_35 (0.82), site_72 (0.83).
Full results: `attack/results/cnn/metrics.json` and `confusion_matrix.csv`.

The web interface still uses the random forest, because its feature importances are
what the interface reports as "the feature types the model relies on most"; the CNN
has no equivalent built in.
