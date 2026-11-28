"""Export a few held-out test traces for the web interface's "pick a trace" list.

Samples come from the same stratified test split the classifier was evaluated
on, so picking one is a fair demo (the model never trained on it).

    python -m webapp.make_samples
"""

import json
from collections import defaultdict

from attack.load_dataset import load_dataset, split
from webapp.analysis import MAX_SAMPLE_SITES, SAMPLES_PATH, SAMPLES_PER_SITE


def make_samples():
    traces, labels, using_real = load_dataset()

    # Split indices the same way train_classifier splits the feature rows
    # (same seed, same stratification), so these are test-set traces.
    _, test_idx, _, _ = split(list(range(len(traces))), labels)

    picked = defaultdict(list)
    for i in sorted(test_idx):
        site = labels[i]
        if len(picked[site]) < SAMPLES_PER_SITE:
            picked[site].append(i)

    samples = []
    for site in sorted(picked)[:MAX_SAMPLE_SITES]:
        for n, i in enumerate(picked[site], start=1):
            samples.append({
                "id": f"{site}-{n}",
                "site": site,
                "source": "real" if using_real else "synthetic",
                "trace": [int(c) for c in traces[i]],
            })

    SAMPLES_PATH.parent.mkdir(parents=True, exist_ok=True)
    SAMPLES_PATH.write_text(json.dumps(samples))
    print(f"saved {len(samples)} sample traces ({'real' if using_real else 'synthetic'} data) -> {SAMPLES_PATH}")
    return samples


if __name__ == "__main__":
    make_samples()
