# Threat Model

SilhouetteLite has two threat models, and they point in opposite directions:

1. **The privacy threat we study.** A passive observer tries to learn which website a Tor user visits
   from encrypted traffic. This is the attack the project measures, and padding is the defense.
2. **Threats to our own tool.** The web interface takes files from users. It must not become a way to
   attack the machine it runs on.

## 1. The website fingerprinting attacker (what we measure)

| | |
|---|---|
| **Who** | A passive observer on the path between the user and the Tor network: someone on the same Wi-Fi, the user's ISP, or a malicious Tor entry (guard) node. |
| **Can** | See every encrypted Tor cell: its direction (to or from the user) and its position in the sequence. Collect traffic for a known set of sites in advance and train a classifier on it. |
| **Cannot** | Decrypt, modify, delay, drop or inject traffic. See timing in our setting (the dataset has no timestamps). |
| **Goal** | Name the website, out of a known closed world of 95 sites, that produced a trace. |
| **Asset at risk** | The user's browsing privacy, which matters most to journalists, activists and anyone relying on Tor for anonymity. |

**Assumptions that favour the attacker** (so our numbers are an upper bound on real-world risk):
closed world (the user only visits the 95 known sites), one page load per trace, clean trace boundaries,
and training data collected under the same conditions as the test traces.

**Defense evaluated:** dummy-cell padding, inserting extra cells at random positions at three strengths
(light 10%, medium 30%, heavy 60%). Its cost is bandwidth overhead, the share of extra cells sent.
Results are in `defense_results.md`.

**Risk verdict.** The attack's confidence in its top guess is reported as HIGH (> 70%), MEDIUM (40% to 70%)
or LOW (< 40%) risk.

## 2. Threats to the SilhouetteLite web interface

### Scope and trust boundaries

```
 Browser (untrusted input)                  Server (trusted)
 ─────────────────────────   HTTP form    ──────────────────────────────────────────────
  picks a sample id    ───────────────►  app.py ─► validators.py ─► analysis.py ─► model
  or uploads a file                         │                                    (read-only)
                                            └──► action_log.py ─► webapp/logs/actions.log
```

- **One user role.** The app is a local, single-user tool. It binds to `127.0.0.1` and has no accounts.
  Multi-role access control and production hosting are out of scope.
- **Assets:** the host machine, the trained model file, the action log, and the integrity of results shown.
- **Untrusted inputs:** the uploaded file (name, size, content), the chosen sample id, and all form fields.

### STRIDE analysis

| Threat | Example against this app | Mitigation in SilhouetteLite |
|---|---|---|
| **Spoofing** | A malicious page makes the user's browser post to the app (CSRF). | Per-session CSRF token on every form, checked with a constant-time compare. Session cookie is `HttpOnly` and `SameSite=Strict`. |
| **Tampering** | Upload a pickle / `.npy` file to get code run on deserialization. Upload a name like `../../app.py` to overwrite files. | Only `.txt` / `.csv` accepted. Content is parsed as UTF-8 text into numbers; nothing is unpickled, `np.load`-ed or `eval`-ed. Uploads are processed **in memory and never written to disk**, so path traversal has nothing to write. Filenames are reduced to a safe basename before they are logged or shown. The model file is only read. |
| **Repudiation** | A user denies having uploaded a file, or rejected attempts go unnoticed. | Append-only action log of every page view, sample pick, upload (accepted or rejected, with reason), prediction and CSRF / rate-limit rejection, with UTC time and client address. Viewable at `/log`. |
| **Information disclosure** | Error pages leak stack traces. The log leaks uploaded traces. | Debug mode is off, so errors show a short message only. The log stores a trace's length and a SHA-256 prefix, never its contents. `Cache-Control: no-store` and `Referrer-Policy: no-referrer` on every response. |
| **Denial of service** | Upload a huge file, a file with millions of values, or hammer the analyze endpoint. | Request body capped (Flask `MAX_CONTENT_LENGTH`, 413 above it); 64 KB file limit; 50 to 10,000 cells; total value count capped; 20 analysis requests per client per minute (429 above it). |
| **Elevation of privilege** | Stored or reflected XSS through a filename or the trace, then acting as the user. | Jinja2 autoescaping on all output. Content-Security-Policy `script-src 'none'` (the app ships no JavaScript at all), `object-src 'none'`, `frame-ancestors 'none'`, plus `X-Frame-Options: DENY` against clickjacking and `X-Content-Type-Options: nosniff`. |

### Upload validation rules (`webapp/validators.py`)

| Check | Rule |
|---|---|
| Type | extension must be `.txt` or `.csv`; content must decode as UTF-8 and contain no NUL bytes |
| Size | 1 byte to 64 KB |
| Structure | only `+1`, `-1`, and trailing `0` padding, separated by whitespace, commas or semicolons |
| Length | 50 to 10,000 cells after padding is stripped |
| Sanity | must contain both directions (a one-direction "trace" is not a page load) |

Every rejection gives the user a plain reason and is logged with that reason. These rules are covered by
`webapp/test_webapp.py`.

### Residual risks and limitations

- **Model file trust.** `attack/model/rf_model.joblib` is loaded with joblib, which uses pickle. It is
  trusted because we train it ourselves; never load a model file from someone else.
- **Rate limit is in memory** and per process: it resets on restart and is keyed on client address.
  Fine for a local tool, not for public hosting.
- **No authentication.** Acceptable only because the app binds to localhost. Exposing it on a network
  (`SILHOUETTE_HOST=0.0.0.0`) would need login, HTTPS and a production server.
- **The log is append-only by convention**, not by OS permission; a local admin can edit it.
- **The tool itself is dual-use.** It is a measuring instrument for privacy risk. It only analyzes the
  public dataset and our own captures, works in a closed world, and is not built to deanonymize real users.
