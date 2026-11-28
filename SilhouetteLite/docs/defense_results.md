# Defense Track — Results (SilhouetteLite)

## Overview
This document summarizes the dummy-cell padding defense results: how much it reduces
classifier accuracy, at what bandwidth cost, tested on 200 synthetic-data samples
across 20 sites (real-dataset results pending).

## 1. Padding Overhead (Task 1-2)
`apply_padding()` inserts dummy cells at three strengths:

| Strength | Target rate | Observed avg overhead |
|----------|------------|------------------------|
| Light    | 10%        | ~10.0%                 |
| Medium   | 30%        | ~29.9%                 |
| Heavy    | 60%        | ~60.0%                 |

Overhead scales predictably with strength, confirmed across traces of varying length
(tested at lengths 8, 10, and 12 cells, see `defense/padding/test_padding.py`).

## 2. Attack Accuracy Under Padding (Task 3-4)
Classifier accuracy on 200 samples, 20 sites (random baseline = 5%):

| Strength | Accuracy | Avg Overhead |
|----------|----------|---------------|
| None     | 0.820    | 0.0%          |
| Light    | 0.165    | 10.0%         |
| Medium   | 0.105    | 29.9%         |
| Heavy    | 0.065    | 60.0%         |

See plot: `defense/results/accuracy_vs_overhead.png`

## 3. Key Finding
Even light padding (10% bandwidth overhead) is enough to collapse classifier accuracy
from 82% to 16.5% — a disproportionately large drop relative to the overhead cost.
This happens because several extracted features (chunk-based direction ratios,
cumulative-sum samples at fixed positions) are sensitive to the exact trace length.
Padding shifts these feature values even with a small number of inserted cells,
which is enough to flip the classifier's prediction in most cases.

Diminishing returns are visible past light padding: medium and heavy padding reduce
accuracy further, but at a steeper bandwidth cost for a smaller additional accuracy
drop (light→medium: -6.0pp accuracy for +19.9pp overhead; medium→heavy: -4.0pp
accuracy for +30.4pp overhead). This suggests light padding may already capture most
of the practical defensive benefit on this feature set.

## 3b. Real-Dataset Results
Re-run on the real undefended Tor dataset (Tik-Tok "Undefended", 95 sites, 105,730
traces; random forest retrained, 91.8% test accuracy). The evaluation now uses 950
**held-out test traces, 10 per site**. The earlier version took the first 200 traces,
which on the real data are all `site_00` and mostly training traces. Padding is seeded
(seed 42) so the numbers can be reproduced.

| Strength | Accuracy | Avg Overhead |
|----------|----------|--------------|
| None     | 0.936    | 0.0%         |
| Light    | 0.662    | 10.1%        |
| Medium   | 0.251    | 29.9%        |
| Heavy    | 0.116    | 60.0%        |

Random-guess baseline is 1/95 = 1.1%.

On real traffic the curve is more gradual than on synthetic data. Light padding removes
about 27 points of accuracy (93.6% → 66.2%) for 10% extra bandwidth, which still leaves
the attacker right two times in three. Medium padding is where most of the benefit lands
(→ 25.1% for 30% overhead). Heavy padding doubles the cost again for a further 13.5-point
drop (→ 11.6%), still about 10x the random baseline. So on real data the best
privacy-per-byte trade-off is around medium padding, not light padding as the synthetic
run suggested.

Caveat: the attack was trained on undefended traces and tested on padded ones. An
attacker who retrains on padded traces would likely recover part of the lost accuracy,
so these numbers overstate the defense's real strength.

## 4. Limitations
- Section 3 uses synthetic data. Section 3b is the real-dataset result.
- Baseline comparison against the dataset's own pre-defended trace versions (e.g.
  WTF-PAD) is not yet done.
- The attacker does not retrain on padded traces (see the caveat in 3b).

## 5. HTTPS Demo (Task 5)
Feature extraction was verified end-to-end on 5 real HTTPS traffic captures
(example.com, wikipedia.org, github.com, stackoverflow.com, bbc.com), confirming the
pipeline works on real traffic shapes, not just synthetic data. These traces were
used only for this demonstration and were not passed to the classifier for training
or evaluation. See `defense/https_demo_traces/`.