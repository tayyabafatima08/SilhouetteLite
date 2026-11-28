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

## 3c. Comparison with the Dataset's WTF-PAD Version
The Tik-Tok dataset also ships a WTF-PAD defended copy of the same page loads, under the
same `<site>-<instance>` file names. WTF-PAD (Juarez et al., ESORICS 2016) is an adaptive
padding defense: it watches for gaps in traffic and fills them with dummy cells, so it
hides bursts rather than adding cells at random positions. That lets us test both
defenses on **exactly the same 950 held-out page loads** (10 per site), with the same
attack (random forest trained on undefended traces, not retrained). Overhead is measured
on full-length traces as extra cells relative to the undefended trace.

| Defense | Accuracy | Avg Overhead |
|---------|----------|--------------|
| None    | 0.936    | 0.0%         |
| Our padding, light  | 0.628 | 10.0%  |
| Our padding, medium | 0.261 | 30.0%  |
| Our padding, heavy  | 0.118 | 60.0%  |
| WTF-PAD (dataset)   | **0.043** | 105.7% |

Random-guess baseline is 1/95 = 1.1%. Plot: `defense/results/defense_comparison.png`,
raw numbers: `defense/results/wtfpad_comparison.json`. Reproduce with
`python -m defense.experiments.compare_wtfpad <undefended_raw_dir> <wtfpad_raw_dir>`.

(Our padding is applied here to the full-length trace before truncation, so its rows
differ by a point or two from section 3b, which pads the already-truncated trace.)

**What this shows**
- WTF-PAD pushes the attack down to 4.3%, close to random guessing, which none of our
  strengths reach. But it does so at about 106% extra cells, roughly 1.8x the cost of
  our heavy setting.
- Per unit of overhead, our medium padding is the efficient point: it removes about 67
  points of accuracy for 30% overhead, while going from heavy (60%) to WTF-PAD (106%)
  buys only about 7.5 more points.
- The two defenses are not the same kind of tool: WTF-PAD adds most dummy cells inside
  gaps between bursts and changes the burst structure that our features (`num_runs`,
  `mean_run`, `chunk_out_*`) depend on, which is why it degrades the attack more.
- The WTF-PAD overhead here counts packets/cells. The WTF-PAD paper reports about 54%
  bandwidth overhead on its own data. Our number is higher because of what we count and
  how this dataset was collected, so compare it with our padding only inside this table.

## 3d. The Same Defenses Against the CNN Attack
The same 950 held-out page loads and padding, attacked by the small CNN instead of the
random forest (both trained on undefended traces only, not retrained):

| Defense | Overhead | Random forest | Small CNN |
|---------|----------|---------------|-----------|
| None    | 0%     | 0.936 | **0.963** |
| Our padding, light  | 10%  | 0.628 | **0.736** |
| Our padding, medium | 30%  | **0.261** | 0.132 |
| Our padding, heavy  | 60%  | **0.118** | 0.029 |
| WTF-PAD (dataset)   | 106% | **0.043** | 0.026 |

Plot: `defense/results/defense_comparison_cnn.png`. Reproduce with
`python -m defense.experiments.compare_wtfpad <undefended_raw_dir> <wtfpad_raw_dir> cnn`.

- **Light padding hurts the CNN less.** A few inserted cells barely change what the
  convolution filters see, while they already shift the random forest's position-based
  features (`chunk_out_*`, `cum_*`).
- **Medium and heavy padding hurt the CNN more.** Once many cells are inserted, every
  local pattern the CNN learned is broken up and shifted. At heavy padding it is at 2.9%,
  about the same as WTF-PAD (2.6%) for a bit over half the overhead.
- So "how good is a defense" depends on which attack you measure it against: against
  the stronger attack on clean traffic, our medium/heavy padding looks better, not worse.
- The same caveat applies even more strongly here: a CNN retrained on padded traces
  would learn to ignore the dummy cells, which is exactly what published attacks do
  against WTF-PAD (Deep Fingerprinting reaches about 90% on WTF-PAD when trained on it).

## 4. Limitations
- Section 3 uses synthetic data. Sections 3b and 3c are real-dataset results.
- The attacker does not retrain on defended traces (see the caveat in 3b). Deep-learning
  attacks retrained on WTF-PAD traces are known to recover most of their accuracy
  (Sirinam et al. report about 90% for Deep Fingerprinting), so neither defense should be
  read as safe against an adaptive attacker.
- Overhead is measured in cells, not bytes or time: the dataset has no usable timing
  for our defense, and latency costs are out of scope.

## 5. HTTPS Demo (Task 5)
Feature extraction was verified end-to-end on 5 real HTTPS traffic captures
(example.com, wikipedia.org, github.com, stackoverflow.com, bbc.com), confirming the
pipeline works on real traffic shapes, not just synthetic data. These traces were
used only for this demonstration and were not passed to the classifier for training
or evaluation. See `defense/https_demo_traces/`.