"""SilhouetteLite web interface.

One user role. The user picks a held-out test trace or uploads one in the
dataset's direction-sequence format, and sees the predicted site, the attack's
confidence, a HIGH / MEDIUM / LOW risk verdict, the feature types the model
relies on most, and how the result changes under light / medium / heavy
dummy-cell padding.

Run from the SilhouetteLite folder:

    python -m webapp.app

Secure-design measures (see docs/threat_model.md):
  * uploads are size-capped, type-checked and parsed as text only (validators.py)
  * uploads are processed in memory and never written to disk or executed
  * every action is written to an append-only action log (action_log.py)
  * CSRF token on every form, strict security headers / CSP, no inline script
  * per-client rate limit on analysis requests
  * binds to 127.0.0.1 with debug mode off
"""

import hmac
import os
import secrets
import time
from collections import defaultdict, deque

from flask import (Flask, abort, render_template, request, send_file, session)

from webapp import analysis
from webapp.action_log import log_action, read_recent, trace_digest
from webapp.validators import (MAX_CELLS, MAX_UPLOAD_BYTES, MIN_CELLS,
                               TraceValidationError, safe_filename,
                               validate_upload)

RATE_LIMIT = 20          # analysis requests ...
RATE_WINDOW = 60         # ... per client per this many seconds

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SILHOUETTE_SECRET_KEY") or secrets.token_hex(32),
    # Flask rejects bodies larger than this with 413 before our code runs.
    MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES + 16 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
)

_requests = defaultdict(deque)


def _client():
    return request.remote_addr or "unknown"


def _rate_limited(client):
    now = time.monotonic()
    window = _requests[client]
    while window and now - window[0] > RATE_WINDOW:
        window.popleft()
    if len(window) >= RATE_LIMIT:
        return True
    window.append(now)
    return False


def _csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _check_csrf():
    sent = request.form.get("csrf", "")
    expected = session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        log_action("analyze", "rejected", _client(), reason="bad or missing CSRF token")
        abort(400, "Your session expired. Reload the page and try again.")


@app.context_processor
def _template_globals():
    return {"csrf_token": _csrf_token}


@app.after_request
def _security_headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _home(error=None, status=200):
    ready = analysis.model_available()
    groups, top = analysis.feature_type_importance() if ready else ([], [])
    return render_template(
        "index.html",
        ready=ready,
        samples=analysis.load_samples() if ready else [],
        metrics=analysis.attack_metrics(),
        groups=groups,
        top_features=top,
        has_plot=analysis.DEFENSE_PLOT.exists(),
        error=error,
        limits={"bytes": MAX_UPLOAD_BYTES, "min": MIN_CELLS, "max": MAX_CELLS},
    ), status


@app.get("/")
def index():
    log_action("view_home", client=_client())
    return _home()


@app.post("/analyze")
def analyze():
    client = _client()
    _check_csrf()
    if _rate_limited(client):
        log_action("analyze", "rejected", client, reason="rate limit")
        return _home("Too many requests. Wait a minute and try again.", 429)
    if not analysis.model_available():
        return _home("No trained model found. Run: python -m attack.model.train_classifier", 503)

    upload = request.files.get("trace_file")
    sample_id = request.form.get("sample_id", "")

    if upload and upload.filename:
        name = safe_filename(upload.filename)
        data = upload.read(MAX_UPLOAD_BYTES + 1)
        try:
            trace = validate_upload(upload.filename, data)
        except TraceValidationError as err:
            log_action("upload", "rejected", client, filename=name, size=len(data), reason=str(err))
            return _home(f"Upload rejected: {err}", 400)
        source = {"kind": "upload", "label": name}
        true_site = None
        log_action("upload", "accepted", client, filename=name, size=len(data),
                   cells=len(trace), trace_sha256=trace_digest(trace))
    elif sample_id:
        sample = analysis.get_sample(sample_id)
        if sample is None:
            log_action("pick_sample", "rejected", client, sample_id=sample_id, reason="unknown sample")
            return _home("That sample does not exist.", 400)
        trace, true_site = sample["trace"], sample["site"]
        source = {"kind": "sample", "label": sample["id"]}
        log_action("pick_sample", "accepted", client, sample_id=sample["id"])
    else:
        return _home("Pick a sample trace or choose a file to upload.", 400)

    result = analysis.analyze(trace, true_site)
    log_action("predict", "ok", client, source=source["kind"], trace_sha256=result["digest"],
               predicted=result["site"], confidence=round(result["confidence"], 3),
               verdict=result["verdict"])
    groups, _ = analysis.feature_type_importance()
    return render_template("result.html", r=result, source=source, groups=groups)


@app.get("/log")
def action_log():
    log_action("view_log", client=_client())
    return render_template("log.html", entries=read_recent(100))


@app.get("/defense-plot.png")
def defense_plot():
    # Fixed server-side path; nothing from the request is used to build it.
    if not analysis.DEFENSE_PLOT.exists():
        abort(404)
    return send_file(analysis.DEFENSE_PLOT, mimetype="image/png")


@app.errorhandler(413)
def _too_large(_err):
    log_action("upload", "rejected", _client(), reason="request body too large")
    return _home(f"Upload rejected: the file is larger than {MAX_UPLOAD_BYTES:,} bytes.", 413)


@app.errorhandler(400)
def _bad_request(err):
    return render_template("error.html", message=err.description), 400


def main():
    if analysis.model_available() and not analysis.SAMPLES_PATH.exists():
        print("No sample traces yet, exporting some from the test split...")
        from webapp.make_samples import make_samples
        make_samples()
    host = os.environ.get("SILHOUETTE_HOST", "127.0.0.1")
    port = int(os.environ.get("SILHOUETTE_PORT", "5000"))
    print(f"SilhouetteLite running at http://{host}:{port}")
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
