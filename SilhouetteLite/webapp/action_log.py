"""Append-only action log for the web interface.

Every request that does something (page view, sample pick, upload, rejection)
is recorded as one JSON line: when, what, who (client address), and the outcome.
Trace contents are never logged, only their length and a short SHA-256 digest,
so the log can show that two requests used the same trace without storing it.
Values are JSON-encoded, so a crafted filename cannot forge extra log lines.
"""

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent / "logs"
LOG_PATH = LOG_DIR / "actions.log"
MAX_FIELD_LEN = 200

_lock = threading.Lock()


def trace_digest(trace):
    raw = ",".join(str(c) for c in trace).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def _clip(value):
    if isinstance(value, str) and len(value) > MAX_FIELD_LEN:
        return value[:MAX_FIELD_LEN] + "..."
    return value


def log_action(action, outcome="ok", client=None, path=None, **details):
    entry = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "action": action,
        "outcome": outcome,
        "client": client,
    }
    entry.update({k: _clip(v) for k, v in details.items()})
    line = json.dumps(entry, ensure_ascii=True)

    path = Path(path) if path else LOG_PATH
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return entry


def read_recent(limit=50, path=None):
    path = Path(path) if path else LOG_PATH
    if not path.exists():
        return []
    with _lock:
        lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    entries = []
    for line in reversed(lines):
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries
