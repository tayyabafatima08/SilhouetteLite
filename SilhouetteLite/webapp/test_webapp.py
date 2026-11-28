"""Tests for the web interface: validation, risk verdict, action log, routes.

Run from the SilhouetteLite folder (needs a trained model for the route tests):

    python -m unittest webapp.test_webapp -v
"""

import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from interfaces import risk_verdict
from webapp import action_log, analysis
from webapp.validators import (MAX_UPLOAD_BYTES, MIN_CELLS,
                               TraceValidationError, safe_filename,
                               validate_upload)

GOOD = ("1 -1 " * 100).encode()


class TestRiskVerdict(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(risk_verdict(0.95), "HIGH")
        self.assertEqual(risk_verdict(0.71), "HIGH")
        self.assertEqual(risk_verdict(0.70), "MEDIUM")
        self.assertEqual(risk_verdict(0.40), "MEDIUM")
        self.assertEqual(risk_verdict(0.39), "LOW")
        self.assertEqual(risk_verdict(0.0), "LOW")


class TestValidators(unittest.TestCase):
    def test_accepts_space_comma_and_newline_separated(self):
        self.assertEqual(len(validate_upload("t.txt", GOOD)), 200)
        self.assertEqual(len(validate_upload("t.csv", b",".join([b"1", b"-1"] * 30))), 60)
        self.assertEqual(len(validate_upload("t.txt", b"\n".join([b"+1", b"-1.0"] * 30))), 60)

    def test_strips_trailing_zero_padding(self):
        self.assertEqual(len(validate_upload("t.txt", GOOD + b"0 " * 500)), 200)

    def test_rejects_zero_in_the_middle(self):
        with self.assertRaises(TraceValidationError):
            validate_upload("t.txt", b"1 -1 0 " * 40)

    def test_rejects_bad_extensions(self):
        for name in ("x.pkl", "x.npy", "x.exe", "x.txt.py", "noext", ""):
            with self.assertRaises(TraceValidationError, msg=name):
                validate_upload(name, GOOD)

    def test_rejects_size_and_length_limits(self):
        with self.assertRaises(TraceValidationError):
            validate_upload("t.txt", b"")
        with self.assertRaises(TraceValidationError):
            validate_upload("t.txt", b"1 " * (MAX_UPLOAD_BYTES // 2 + 10))
        with self.assertRaises(TraceValidationError):
            validate_upload("t.txt", b"1 -1 " * (MIN_CELLS // 2 - 1))

    def test_rejects_wrong_values_and_binary(self):
        bad_inputs = [
            b"1 -1 2 " * 30,
            b"1 -1 abc " * 30,
            b"1 " * 100,                     # one direction only
            b"\x80\x81\x82" * 50,            # not UTF-8
            b"1 -1 \x00 " * 40,              # NUL bytes
            b"1 -1 nan " * 30,
            b"<script>alert(1)</script>",
        ]
        for data in bad_inputs:
            with self.assertRaises(TraceValidationError, msg=data[:20]):
                validate_upload("t.txt", data)

    def test_safe_filename_strips_paths(self):
        self.assertEqual(safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(safe_filename("C:\\Windows\\evil.txt"), "evil.txt")
        self.assertEqual(safe_filename("a b<c>.txt"), "a_b_c_.txt")
        self.assertEqual(safe_filename(""), "unnamed")


class TestActionLog(unittest.TestCase):
    def test_one_line_per_action_even_with_newlines(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.log"
            action_log.log_action("upload", "rejected", "1.2.3.4", path=path,
                                  filename='x\n{"action": "forged"}')
            lines = path.read_text().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["action"], "upload")
            self.assertEqual(action_log.read_recent(path=path)[0]["outcome"], "rejected")

    def test_digest_is_stable_and_short(self):
        self.assertEqual(action_log.trace_digest([1, -1]), action_log.trace_digest([1, -1]))
        self.assertNotEqual(action_log.trace_digest([1, -1]), action_log.trace_digest([-1, 1]))
        self.assertEqual(len(action_log.trace_digest([1])), 16)


@unittest.skipUnless(analysis.model_available(), "no trained model; run attack.model.train_classifier")
class TestRoutes(unittest.TestCase):
    def setUp(self):
        from webapp.app import _requests, app
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(action_log, "LOG_PATH", Path(self.tmp.name) / "a.log")
        self.patch.start()
        _requests.clear()
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def _csrf(self):
        html = self.client.get("/").get_data(as_text=True)
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def _upload(self, data, name="t.txt", csrf=None):
        return self.client.post("/analyze", data={
            "csrf": csrf if csrf is not None else self._csrf(),
            "trace_file": (io.BytesIO(data), name),
        }, content_type="multipart/form-data")

    def test_home_has_security_headers(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("script-src 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")

    def test_post_without_csrf_is_rejected(self):
        r = self._upload(GOOD, csrf="")
        self.assertEqual(r.status_code, 400)
        r = self._upload(GOOD, csrf="forged")
        self.assertEqual(r.status_code, 400)

    def test_valid_upload_gets_prediction_and_defense_table(self):
        trace = (("1 -1 -1 -1 " * 300).encode())
        r = self._upload(trace)
        html = r.get_data(as_text=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Predicted site:", html)
        self.assertRegex(html, r"(HIGH|MEDIUM|LOW) risk")
        for strength in ("Light", "Medium", "Heavy"):
            self.assertIn(f"{strength} padding", html)
        entries = action_log.read_recent()
        self.assertEqual(entries[0]["action"], "predict")
        self.assertEqual(entries[1]["outcome"], "accepted")

    def test_bad_upload_is_rejected_and_logged(self):
        r = self._upload(b"\x00\x01binary", name="model.pkl")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Upload rejected", r.get_data(as_text=True))
        self.assertEqual(action_log.read_recent()[0]["outcome"], "rejected")

    def test_oversized_body_is_refused(self):
        r = self._upload(b"1 " * (MAX_UPLOAD_BYTES + 20_000))
        self.assertEqual(r.status_code, 413)

    def test_uploaded_filename_is_escaped(self):
        r = self._upload(b"1 -1 " * 100, name="<img src=x onerror=alert(1)>.txt")
        html = r.get_data(as_text=True)
        self.assertNotIn("<img src=x", html)

    def test_sample_pick(self):
        samples = analysis.load_samples()
        if not samples:
            self.skipTest("no samples exported")
        r = self.client.post("/analyze", data={"csrf": self._csrf(), "sample_id": samples[0]["id"]})
        self.assertEqual(r.status_code, 200)
        self.assertIn(samples[0]["site"], r.get_data(as_text=True))
        r = self.client.post("/analyze", data={"csrf": self._csrf(), "sample_id": "../../etc"})
        self.assertEqual(r.status_code, 400)

    def test_rate_limit(self):
        from webapp.app import RATE_LIMIT
        csrf = self._csrf()
        codes = [self._upload(b"x", name="a.pkl", csrf=csrf).status_code for _ in range(RATE_LIMIT + 1)]
        self.assertEqual(codes[-1], 429)

    def test_log_page(self):
        self._upload(b"x", name="a.pkl")
        r = self.client.get("/log")
        self.assertEqual(r.status_code, 200)
        self.assertIn("rejected", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
