"""Validation for uploaded traces.

An upload is untrusted input. It is checked for type, size and structure
before any of it reaches the classifier, and it is parsed as plain text only:
we never unpickle, np.load or eval anything a user sends.

Accepted format (the dataset's direction-sequence format): a text file of
+1 / -1 values, one per cell, separated by whitespace, commas or newlines.
Trailing 0s (the dataset's zero padding) are allowed and stripped.
"""

import re
from pathlib import PurePath

ALLOWED_EXTENSIONS = {".txt", ".csv"}
MAX_UPLOAD_BYTES = 64 * 1024   # 64 KB is plenty for a 5,000-cell trace
MIN_CELLS = 50                 # too short to say anything meaningful
MAX_CELLS = 10_000             # dataset traces are capped at 5,000

_SEPARATORS = re.compile(r"[\s,;]+")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]")


class TraceValidationError(ValueError):
    """Raised when an upload is rejected. The message is safe to show the user."""


def safe_filename(name):
    """Strip any path and unusual characters so a name is safe to log or show."""
    base = PurePath(str(name or "")).name.replace("\\", "/").split("/")[-1]
    cleaned = _SAFE_NAME.sub("_", base)[:80]
    return cleaned or "unnamed"


def check_filename(name):
    if not name:
        raise TraceValidationError("No file was selected.")
    ext = PurePath(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise TraceValidationError(f"File type '{ext or 'none'}' is not allowed. Use {allowed}.")


def check_size(data):
    if len(data) == 0:
        raise TraceValidationError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise TraceValidationError(
            f"The file is too large ({len(data):,} bytes). The limit is {MAX_UPLOAD_BYTES:,} bytes.")


def parse_trace(text):
    """Turn text into a list of +1/-1 cells, or raise TraceValidationError."""
    tokens = [t for t in _SEPARATORS.split(text.strip()) if t]
    if not tokens:
        raise TraceValidationError("The file contains no cells.")
    if len(tokens) > MAX_CELLS * 2:
        raise TraceValidationError("The file contains far too many values to be a trace.")

    cells = []
    for pos, tok in enumerate(tokens, start=1):
        try:
            value = float(tok)
        except ValueError:
            raise TraceValidationError(
                f"Value {pos} is not a number. A trace holds only +1 and -1.") from None
        if value not in (1.0, -1.0, 0.0):
            raise TraceValidationError(
                f"Value {pos} is {tok[:12]!r}. A trace holds only +1, -1 (and trailing 0 padding).")
        cells.append(int(value))

    # Zero padding is only legal at the end of a trace.
    while cells and cells[-1] == 0:
        cells.pop()
    if 0 in cells:
        raise TraceValidationError("0 may only appear as padding at the end of the trace.")

    if len(cells) < MIN_CELLS:
        raise TraceValidationError(
            f"The trace has {len(cells)} cells. At least {MIN_CELLS} are needed.")
    if len(cells) > MAX_CELLS:
        raise TraceValidationError(
            f"The trace has {len(cells):,} cells. The limit is {MAX_CELLS:,}.")
    if len(set(cells)) < 2:
        raise TraceValidationError("The trace has cells in only one direction, so it is not a page load.")
    return cells


def validate_upload(filename, data):
    """Check an uploaded file end to end. Returns the trace as list[int]."""
    check_filename(filename)
    check_size(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TraceValidationError("The file is not plain UTF-8 text.") from None
    if "\x00" in text:
        raise TraceValidationError("The file contains binary data.")
    return parse_trace(text)
