# How to Run SilhouetteLite

All commands run from the `SilhouetteLite` folder (the one that holds `interfaces.py`).

## 1. Set up

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Get the data (optional but recommended)

Without data, every step below still runs on synthetic traces, which is enough to check the pipeline.
For real results, put the dataset in `data/`:

- **Raw Tor traces** (one file per page load, named `<site>-<instance>`):
  `python -m attack.prepare_dataset <raw_folder>` writes `data/X.npy` and `data/y.npy`.
- **Already converted:** copy `X.npy` and `y.npy` (or the DF `X_train*.pkl` / `y_train*.pkl` files) into `data/`.

Check what was loaded: `python -m attack.load_dataset`

## 3. Train the attack

```powershell
python -m attack.model.train_classifier
```

Prints accuracy against the 1/N baseline and the top leaking features, and writes
`attack/model/rf_model.joblib` and `attack/results/` (metrics, per-site precision/recall, confusion matrix).
On the full dataset this takes several minutes and a few GB of RAM.

### Optional: the small CNN attack

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m attack.model.train_cnn
```

Trains for 8 epochs (about 1.5 hours on a laptop CPU, faster with more cores), writes
`attack/model/cnn_model.pt` and `attack/results/cnn/`. Pass a number to change the epochs,
e.g. `python -m attack.model.train_cnn 4`.

## 4. Run the defense experiments

```powershell
python -m defense.experiments.run_defense_eval
python -m defense.experiments.plot_overhead_curve
```

See `how_to_run_defense.md` for the padding tests and the HTTPS capture demo.

## 5. Start the web interface

```powershell
python -m webapp.make_samples
python -m webapp.app
```

Open http://127.0.0.1:5000. `make_samples` exports 2 held-out test traces for each of up to 20 sites
(the app does this on its own if they are missing). Rerun it whenever you retrain on different data.

- **Pick a test trace** to see the prediction, whether it is correct, the risk verdict, and the
  before/after-padding table.
- **Upload a trace**: a `.txt` or `.csv` file of `1` / `-1` values (50 to 10,000 cells, at most 64 KB).
  A quick way to make one from the dataset:

  ```powershell
  python -c "import numpy as np; x=np.load('data/X.npy')[0]; np.savetxt('trace.txt', x[x!=0], fmt='%d')"
  ```

- **Action log** at http://127.0.0.1:5000/log, full file in `webapp/logs/actions.log`.

Optional settings (environment variables): `SILHOUETTE_PORT` (default 5000), `SILHOUETTE_HOST`
(default `127.0.0.1`; do not expose it on a network, see `threat_model.md`), `SILHOUETTE_SECRET_KEY`
(default: random per start).

## 6. Run the tests

```powershell
python -m unittest webapp.test_webapp -v
python defense/padding/test_padding.py
```

The web route tests need a trained model and are skipped without one.
