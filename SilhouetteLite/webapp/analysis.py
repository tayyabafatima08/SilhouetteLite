"""Glue between the web interface and the attack/defense modules.

The web app only talks to the shared contract in interfaces.py (predict,
apply_padding, risk_verdict) plus the saved model bundle for feature
importances. Nothing here trains or changes the model.
"""

import json
import random
import threading
from pathlib import Path

from attack.config import MODEL_PATH, RESULTS_DIR
from attack.model.predict import _load as _model_bundle
from defense.padding.apply_padding import PADDING_RATES, padding_overhead
from interfaces import apply_padding, predict, risk_verdict
from webapp.action_log import trace_digest

WEBAPP_DIR = Path(__file__).resolve().parent
SAMPLES_PATH = WEBAPP_DIR / "samples" / "samples.json"
_DEFENSE_RESULTS = WEBAPP_DIR.parent / "defense" / "results"
# Prefer the comparison with WTF-PAD (compare_wtfpad.py); fall back to our curve alone.
DEFENSE_PLOT = next((p for p in (_DEFENSE_RESULTS / "defense_comparison.png",
                                 _DEFENSE_RESULTS / "accuracy_vs_overhead.png") if p.exists()),
                    _DEFENSE_RESULTS / "accuracy_vs_overhead.png")
SAMPLES_PER_SITE = 2
MAX_SAMPLE_SITES = 20

# Feature name prefix -> the human-readable "feature type" it belongs to.
FEATURE_GROUPS = [
    ("first_", "Opening sequence",
     "Direction of the first 20 cells (how the page load starts)."),
    ("chunk_out_", "Direction spread over the load",
     "Share of outgoing cells in each 5% slice of the trace."),
    ("cum_", "Cumulative shape",
     "Running sum of directions sampled along the trace."),
    ("num_runs", "Bursts", "Number, mean and max length of same-direction bursts."),
    ("mean_run", "Bursts", ""),
    ("max_run", "Bursts", ""),
    ("", "Volume", "Total, outgoing and incoming cell counts and the out/in ratio."),
]

_padding_lock = threading.Lock()
_cache = {}


def _group_of(name):
    for prefix, group, _ in FEATURE_GROUPS:
        if name.startswith(prefix):
            return group
    return "Volume"


def _group_help():
    return {group: text for _, group, text in FEATURE_GROUPS if text}


def model_available():
    return MODEL_PATH.exists()


def feature_type_importance():
    """Model-wide importance per feature type (what the model relies on most)."""
    if "groups" not in _cache:
        # Reuse the copy predict() already holds: the full model is large, and
        # loading it twice can exhaust memory on a small machine.
        bundle = _model_bundle()
        names = bundle.get("feature_names")
        importances = bundle["model"].feature_importances_
        totals = {}
        for name, imp in zip(names, importances):
            group = _group_of(name)
            totals[group] = totals.get(group, 0.0) + float(imp)
        helptext = _group_help()
        rows = [{"group": g, "importance": v, "help": helptext.get(g, "")}
                for g, v in totals.items()]
        rows.sort(key=lambda r: r["importance"], reverse=True)
        top = sorted(zip(names, importances), key=lambda p: p[1], reverse=True)[:5]
        _cache["groups"] = rows
        _cache["top_features"] = [{"feature": n, "importance": float(i)} for n, i in top]
    return _cache["groups"], _cache["top_features"]


def attack_metrics():
    """Headline attack metrics written by train_classifier, if present."""
    path = RESULTS_DIR / "metrics.json"
    if not path.exists():
        return None
    try:
        m = json.loads(path.read_text())
        return {"accuracy": m["accuracy"], "baseline": m["baseline"], "n_sites": m["n_sites"]}
    except (OSError, ValueError, KeyError):
        return None


def load_samples():
    if "samples" not in _cache:
        if not SAMPLES_PATH.exists():
            return []
        _cache["samples"] = json.loads(SAMPLES_PATH.read_text())
    return _cache["samples"]


def get_sample(sample_id):
    for s in load_samples():
        if s["id"] == sample_id:
            return s
    return None


def _seeded_padding(trace, strength):
    """apply_padding uses the global RNG; seed it per trace so the same trace
    always gets the same padding (reproducible demo), then restore the RNG."""
    seed = f"{trace_digest(trace)}:{strength}"
    with _padding_lock:
        state = random.getstate()
        random.seed(seed)
        try:
            return apply_padding(trace, strength)
        finally:
            random.setstate(state)


def analyze(trace, true_site=None):
    """Run the attack on a trace, then on padded copies of it."""
    base = predict(trace)
    result = {
        "cells": len(trace),
        "outgoing": sum(1 for c in trace if c == 1),
        "digest": trace_digest(trace),
        "true_site": true_site,
        "site": base["site"],
        "confidence": base["confidence"],
        "verdict": risk_verdict(base["confidence"]),
        "correct": (base["site"] == true_site) if true_site else None,
        "defense": [],
    }

    for strength in PADDING_RATES:
        padded = _seeded_padding(trace, strength)
        out = predict(padded)
        result["defense"].append({
            "strength": strength,
            "overhead": padding_overhead(trace, padded),
            "site": out["site"],
            "confidence": out["confidence"],
            "verdict": risk_verdict(out["confidence"]),
            "correct": (out["site"] == true_site) if true_site else None,
            "changed": out["site"] != base["site"],
        })
    return result
