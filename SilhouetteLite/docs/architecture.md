# Architecture

SilhouetteLite has three parts that meet at one small contract, `interfaces.py`:

```
                         ┌─────────────────────────── interfaces.py ───────────────────────────┐
                         │  predict(trace) -> {site, confidence}                                │
                         │  apply_padding(trace, strength) -> padded trace                      │
                         │  risk_verdict(confidence) -> HIGH | MEDIUM | LOW                     │
                         └───────▲───────────────────────▲───────────────────────▲─────────────┘
                                 │                       │                       │
   ATTACK (attack/)              │      DEFENSE (defense/)                WEB INTERFACE (webapp/)
   load_dataset.py   ─┐          │      padding/apply_padding.py ─┘      app.py        routes, CSRF, headers
   prepare_dataset.py │          │      experiments/run_defense_eval.py  validators.py upload checks
   features/          ├─► model/predict.py  experiments/plot_overhead_curve.py  action_log.py JSON-lines log
     extract_features │   model/train_classifier.py ─► rf_model.joblib   analysis.py   glue + feature types
   evaluate.py       ─┘   results/metrics.json, confusion_matrix.csv     make_samples.py test-split samples
                                        https_demo_traces/  (pcap -> features demo only)  templates/, static/
```

## Data flow

1. **Prepare.** `attack/prepare_dataset.py` converts the raw Tor dataset (one file per page load) into
   `data/X.npy` (traces of +1/-1, padded to 5,000 cells) and `data/y.npy` (site ids).
   Without a dataset, `load_dataset()` falls back to synthetic traces so every script still runs.
2. **Train.** `attack/model/train_classifier.py` extracts 67 traffic-shape features per trace, trains a
   random forest on a stratified 80/20 split (seed 42), and saves the model, metrics, per-site
   precision/recall, the confusion matrix and the top feature importances.
3. **Defend.** `defense/experiments/run_defense_eval.py` pads traces at light / medium / heavy strength,
   re-runs `predict()`, and reports accuracy against bandwidth overhead; `plot_overhead_curve.py` draws the curve.
4. **Show.** `webapp/make_samples.py` exports a few held-out test traces. `webapp/app.py` lets the user pick
   one or upload a trace, then shows the predicted site, confidence, risk verdict, the model's most
   relied-on feature types, and the same attack on padded copies of the trace.

## Web request path

```
POST /analyze
  ├─ CSRF token check ─────────────── fail → 400, logged
  ├─ rate limit (20/min/client) ───── fail → 429, logged
  ├─ body size cap (Flask) ────────── fail → 413, logged
  ├─ upload?  validators.validate_upload (type, size, UTF-8, +1/-1 only, 50..10,000 cells)
  │           fail → 400 with reason, logged          (file never touches disk)
  │  sample?  look up id in samples.json               fail → 400, logged
  ├─ analysis.analyze(trace)
  │     predict(trace) → site, confidence → risk_verdict
  │     for light/medium/heavy: apply_padding (seeded from trace hash) → predict → risk_verdict
  ├─ log "predict" (trace length + SHA-256 prefix, prediction, verdict)
  └─ render result.html (autoescaped, CSP script-src 'none')
```

## Feature types shown in the interface

The model's 67 features are grouped into five types, and the interface shows each type's share of the
random forest's total feature importance (model-wide, not per trace):

| Type | Features |
|---|---|
| Volume | `total`, `out`, `in`, `out_ratio` |
| Bursts | `num_runs`, `mean_run`, `max_run` |
| Opening sequence | `first_0` ... `first_19` |
| Direction spread over the load | `chunk_out_0` ... `chunk_out_19` |
| Cumulative shape | `cum_0` ... `cum_19` |

## Files not in git

`data/`, `attack/model/rf_model.joblib`, `attack/results/`, `defense/results/`, `webapp/samples/` and
`webapp/logs/` are generated locally (see `how_to_run.md`). The model trained on the full dataset is
about 61 MB, so it is shared outside the repository.
