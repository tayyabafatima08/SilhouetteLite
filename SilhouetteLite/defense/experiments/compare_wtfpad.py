"""Compare our dummy-cell padding with the dataset's own WTF-PAD defended traces.

WTF-PAD (Juarez et al., ESORICS 2016) is an adaptive padding defense; the Tik-Tok
dataset ships a WTF-PAD version of the same page loads as the undefended set,
with the same <site>-<instance> file names. That lets us test both defenses on
exactly the same held-out page loads:

  * the attack is the random forest trained on undefended traces (not retrained),
    the same setting as run_defense_eval.py;
  * traces are the held-out test split, 10 per site (same sample and padding seed
    as run_defense_eval.py);
  * overhead = extra cells relative to the undefended trace, on full-length traces.

    python -m defense.experiments.compare_wtfpad <undefended_raw_dir> <wtfpad_raw_dir> [rf|cnn]

The optional last argument picks the attack: the random forest (default) or the
small CNN from attack/model/train_cnn.py. CNN results get a "_cnn" file suffix.
"""

import json
import random
import sys
import warnings
from collections import defaultdict
from pathlib import Path

import numpy as np

from attack.config import DATA_DIR, SEED
from attack.load_dataset import _label, split
from attack.prepare_dataset import MAX_LEN
from defense.padding.apply_padding import PADDING_RATES, apply_padding, padding_overhead
from interfaces import predict

# predict() is called once per trace; sklearn warns on every call otherwise.
warnings.filterwarnings("ignore", message=".*sklearn.utils.parallel.delayed.*")

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
PER_SITE = 10


def read_directions(path):
    """All cell directions in a raw trace file (lines: '<time>\t<signed size>')."""
    dirs = []
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) < 2:
                continue
            try:
                value = float(parts[1])
            except ValueError:
                continue
            dirs.append(1 if value > 0 else -1)  # same rule as prepare_dataset
    return dirs


def raw_files(raw_dir):
    """Same file order attack.prepare_dataset used to build data/X.npy."""
    files = sorted(p for p in Path(raw_dir).iterdir() if p.is_file() and "-" in p.name)
    return [p for p in files if p.name.split("-")[0].isdigit()]


def held_out_sample(labels):
    _, test_idx, _, _ = split(list(range(len(labels))), labels)
    by_site = defaultdict(list)
    for i in sorted(test_idx):
        by_site[labels[i]].append(i)
    return [i for site in sorted(by_site) for i in by_site[site][:PER_SITE]]


def _predictor(attack):
    if attack == "cnn":
        from attack.model.cnn import predict_batch
        return lambda traces: [p["site"] for p in predict_batch(traces)]
    return lambda traces: [predict(t)["site"] for t in traces]


def compare(undefended_dir, wtfpad_dir, attack="rf"):
    predict_sites = _predictor(attack)
    labels = [_label(v) for v in np.load(DATA_DIR / "y.npy")]
    X = np.load(DATA_DIR / "X.npy", mmap_mode="r")
    files = raw_files(undefended_dir)
    if len(files) != len(labels):
        raise SystemExit(f"{len(files)} raw files but {len(labels)} rows in data/: "
                         "rebuild data/ from this folder with attack.prepare_dataset")

    random.seed(SEED)
    names = ["none", *PADDING_RATES, "wtf-pad"]
    stats = {n: {"correct": 0, "total": 0, "overhead": 0.0} for n in names}
    missing = 0

    sample = held_out_sample(labels)
    for k, i in enumerate(sample, start=1):
        if k % 100 == 0:
            print(f"  {k}/{len(sample)} traces...")
        und_path = files[i]
        wtf_path = Path(wtfpad_dir) / und_path.name
        if not wtf_path.exists():
            missing += 1
            continue

        und_full = read_directions(und_path)
        wtf_full = read_directions(wtf_path)
        und = und_full[:MAX_LEN]
        # Guard: the raw file must be the trace that data/X.npy holds at row i.
        row = X[i]
        assert list(row[: len(und)]) == und, f"row {i} does not match {und_path.name}"

        truth = labels[i]
        variants = {"none": (und, 0.0)}
        for strength in PADDING_RATES:
            padded = apply_padding(und_full, strength)
            variants[strength] = (padded[:MAX_LEN], padding_overhead(und_full, padded))
        variants["wtf-pad"] = (wtf_full[:MAX_LEN], padding_overhead(und_full, wtf_full))

        guesses = predict_sites([trace for trace, _ in variants.values()])
        for (name, (_, overhead)), guess in zip(variants.items(), guesses):
            s = stats[name]
            s["total"] += 1
            s["overhead"] += overhead
            s["correct"] += guess == truth

    rows = []
    for name in names:
        s = stats[name]
        rows.append({
            "defense": name,
            "accuracy": s["correct"] / s["total"],
            "overhead_pct": s["overhead"] / s["total"],
            "traces": s["total"],
        })

    print(f"\n{'defense':<10} {'accuracy':<10} {'avg overhead %':<15}")
    for r in rows:
        print(f"{r['defense']:<10} {r['accuracy']:<10.3f} {r['overhead_pct']:<15.1f}")
    if missing:
        print(f"({missing} sampled traces had no WTF-PAD counterpart and were skipped)")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = {"attack": attack, "rows": rows, "baseline": 1 / len(set(labels)), "skipped": missing,
           "per_site": PER_SITE, "seed": SEED}
    (RESULTS_DIR / f"wtfpad_comparison{_suffix(attack)}.json").write_text(json.dumps(out, indent=2))
    plot(rows, out["baseline"], attack)
    return out


def _suffix(attack):
    return "" if attack == "rf" else f"_{attack}"


def plot(rows, baseline, attack="rf"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ours = [r for r in rows if r["defense"] != "wtf-pad"]
    wtf = next(r for r in rows if r["defense"] == "wtf-pad")

    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot([r["overhead_pct"] for r in ours], [r["accuracy"] * 100 for r in ours],
            marker="o", color="#2f5bd3", label="Our dummy-cell padding")
    for r in ours:
        ax.annotate(r["defense"], (r["overhead_pct"], r["accuracy"] * 100),
                    textcoords="offset points", xytext=(6, 4), fontsize=9)
    ax.scatter([wtf["overhead_pct"]], [wtf["accuracy"] * 100], marker="D", s=60,
               color="#b42318", zorder=3, label="WTF-PAD (dataset's defended version)")
    ax.annotate("WTF-PAD", (wtf["overhead_pct"], wtf["accuracy"] * 100),
                textcoords="offset points", xytext=(6, 4), fontsize=9)
    ax.axhline(baseline * 100, color="#5b6470", linestyle="--", linewidth=1,
               label=f"Random guess (1/95 = {baseline * 100:.1f}%)")
    ax.set_xlabel("Bandwidth overhead (% extra cells)")
    ax.set_ylabel("Attack accuracy (%)")
    ax.set_ylim(0, 100)
    who = "random forest" if attack == "rf" else "small CNN"
    ax.set_title(f"{who} attack: accuracy vs defense overhead (950 held-out traces)")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right", fontsize=9)
    fig.tight_layout()
    path = RESULTS_DIR / f"defense_comparison{_suffix(attack)}.png"
    fig.savefig(path, dpi=150)
    print(f"saved plot -> {path}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or (len(sys.argv) == 4 and sys.argv[3] not in ("rf", "cnn")):
        print("usage: python -m defense.experiments.compare_wtfpad <undefended_raw_dir> <wtfpad_raw_dir> [rf|cnn]")
        raise SystemExit(1)
    compare(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else "rf")
