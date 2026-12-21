"""Synthetic files and mock HTTPS only. Run from a writable source directory."""
import contextlib
import http.client
import io
import json
import os
import runpy
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
HOOK = HERE / "wxpusher_spt"
SCRIPT = runpy.run_path(str(HOOK))
TOKEN = "SPT_" + "example" * 3
CANARY = "private-fixture"


class TestHook(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.token = self.root / ".wxpusher-spt"
        self.token.write_text(TOKEN + "\n", encoding="ascii")
        self.token.chmod(0o600)
        self.env = dict(OMD_ROOT=str(self.root), NOTIFY_WHAT="SERVICE",
                        NOTIFY_NOTIFICATIONTYPE="PROBLEM", NOTIFY_HOSTNAME=CANARY,
                        NOTIFY_CONTACTEMAIL=CANARY, NOTIFY_SERVICEOUTPUT=CANARY,
                        NOTIFY_SERVICEDESC=CANARY, NOTIFY_HOSTSTATE=CANARY,
                        NOTIFY_SERVICESTATE=CANARY, NOTIFY_HOSTOUTPUT=CANARY)
        for obj, attr in ((socket, "create_connection"), (http.client, "HTTPSConnection")):
            target = patch.object(obj, attr)
            self.addCleanup(target.stop)
            mock = target.start()
            if obj is socket:
                self.network = mock
                self.network.side_effect = AssertionError("Network disabled")
            else:
                self.https = mock
        self.conn = self.https.return_value
        self.res = self.conn.getresponse.return_value
        self.res.status = 200
        self.res.read.return_value = b'{"code":1000,"data":[{"code":1000}]}'

    def run_hook(self, expected):
        self.https.reset_mock()
        output = io.StringIO()
        with patch.dict(os.environ, self.env, clear=True), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = SCRIPT["main"]()
        self.assertEqual((code, output.getvalue()), (expected[0], expected[1] + "\n"))
        self.assertNotIn(TOKEN, output.getvalue())
        self.assertNotIn(CANARY, output.getvalue())
        self.network.assert_not_called()
        if expected in (SCRIPT["CONFIG"], SCRIPT["SKIPPED"]):
            self.https.assert_not_called()
        else:
            self.https.assert_called_once_with("wxpusher.zjiecode.com", timeout=8)
            self.conn.close.assert_called_once_with()
            self.conn.request.assert_called_once()
            method, path, body, headers = self.conn.request.call_args.args
            self.assertEqual((method, path), ("POST", "/api/send/message/simple-push"))
            self.assertEqual(headers, {"Content-Type": "application/json"})
            self.assertNotIn(CANARY.encode(), body)
            data = json.loads(body)
            self.assertEqual(set(data), {"spt", "content"})
            self.assertEqual(data["spt"], TOKEN)
            return data["content"]

    def test_script_header(self):
        lines = HOOK.read_text().splitlines()
        self.assertEqual(lines[:2], ["#!/usr/bin/python3 -I", "# WxPusher SPT (single recipient)"])
        self.assertNotIn("Bulk: yes", lines[2])
        self.assertTrue(os.access(HOOK, os.X_OK))

    def test_codes(self):
        self.assertEqual([SCRIPT[k][0] for k in
                          ("ACCEPTED", "SKIPPED", "TRANSIENT", "CONFIG", "FINAL")],
                         [0, 0, 1, 2, 2])

    def test_event_mapping(self):
        for kind in ("HOST", "SERVICE"):
            for event, status in (("PROBLEM", "problem"), ("RECOVERY", "recovered")):
                with self.subTest(kind=kind, event=event):
                    self.env.update(NOTIFY_WHAT=kind, NOTIFY_NOTIFICATIONTYPE=event)
                    text = self.run_hook(SCRIPT["ACCEPTED"])
                    self.assertEqual(text, f"Checkmk {kind.lower()} {status}. Check the dashboard.")

    def test_valid_label_and_crlf(self):
        self.token.write_bytes((TOKEN + "\r\n").encode())
        self.token.chmod(0o400)
        self.env.update(NOTIFY_PARAMETER_1="R09")
        self.assertEqual(self.run_hook(SCRIPT["ACCEPTED"]),
                         "Checkmk service problem [R09]. Check the dashboard.")

    def test_irrelevant_events_skip_even_without_token(self):
        self.token.unlink()
        for value in ("ACKNOWLEDGEMENT (note)", "FLAPPINGSTART", "DOWNTIMESTART",
                      "CUSTOM", "DOWNTIMEEND", "ALERTHANDLER (test)", "OTHER"):
            self.env["NOTIFY_NOTIFICATIONTYPE"] = value
            self.run_hook(SCRIPT["SKIPPED"])

    def test_invalid_config(self):
        for key, value in (("NOTIFY_NOTIFICATIONTYPE", ""), ("NOTIFY_WHAT", "OTHER"),
                           ("NOTIFY_PARAMETER_1", CANARY), ("NOTIFY_PARAMETER_1", "R９９"),
                           ("NOTIFY_PARAMETER_1", "R07\n"), ("NOTIFY_PARAMETER_2", "R02"),
                           ("OMD_ROOT", "."), ("OMD_ROOT", "")):
            with self.subTest(key=key), patch.dict(self.env, {key: value}):
                self.run_hook(SCRIPT["CONFIG"])

    def test_token_format(self):
        for value in (b"", b"SPT_xxx", b"SPT_", b"bad", b"SPT_wrong token", b"SPT_abc\nx",
                      b"SPT_abc\r", b"SPT_\xff", b"SPT_" + b"x" * 509):
            self.token.write_bytes(value)
            self.run_hook(SCRIPT["CONFIG"])

    def test_file_modes(self):
        self.token.chmod(0o644)
        self.run_hook(SCRIPT["CONFIG"])
        self.token.chmod(0o600)
        with patch.object(os, "geteuid", return_value=os.geteuid() + 1):
            self.run_hook(SCRIPT["CONFIG"])

    def test_missing_token_and_links(self):
        other = self.root / "source"
        self.token.rename(other)
        self.run_hook(SCRIPT["CONFIG"])
        self.token.symlink_to(other)
        self.run_hook(SCRIPT["CONFIG"])
        self.token.unlink()
        os.link(other, self.token)
        self.run_hook(SCRIPT["CONFIG"])

    def test_wrong_file_types(self):
        self.token.unlink()
        self.token.mkdir()
        self.run_hook(SCRIPT["CONFIG"])
        self.token.rmdir()
        os.mkfifo(self.token, 0o600)
        self.run_hook(SCRIPT["CONFIG"])

    def test_wrong_status_or_redirect(self):
        for status in (201, 204, 301, 302, 307, 308, 400, 403, 404):
            self.res.status = status
            self.run_hook(SCRIPT["FINAL"])

    def test_temporary_http_status(self):
        for status in (408, 429, 500, 502, 503, 504):
            self.res.status = status
            self.run_hook(SCRIPT["TRANSIENT"])

    def test_uncertain_transport(self):
        for error in (TimeoutError(TOKEN), http.client.IncompleteRead(b"short"),
                      ConnectionError(CANARY)):
            self.conn.request.side_effect = error
            self.run_hook(SCRIPT["TRANSIENT"])

    def test_certificate_failure(self):
        self.conn.request.side_effect = ssl.SSLCertVerificationError(CANARY)
        self.run_hook(SCRIPT["FINAL"])

    def test_application_rejections(self):
        ok = {"code": 1000}
        for obj in (None, [], {}, {"code": 1000}, {"code": 1000, "data": []},
                    {"code": 1000, "data": [ok, ok]}, {"code": 1000, "data": ok},
                    {"code": 1000, "data": [None]}, {"code": "1000", "data": [ok]},
                    {"code": 1000, "data": [{"code": 1000, "success": False}]},
                    {"code": 1000, "success": False, "data": [ok]},
                    {"code": 1000, "data": [{"code": 1001, "msg": TOKEN}]},
                    {"code": 1001, "msg": TOKEN, "data": [ok]}):
            self.res.read.return_value = json.dumps(obj).encode()
            self.run_hook(SCRIPT["FINAL"])

    def test_invalid_body(self):
        for data in (b"invalid", b"\xff", self.res.read.return_value + b" " * 16384):
            self.res.read.return_value = data
            self.run_hook(SCRIPT["FINAL"])
            self.res.read.assert_called_once_with(16385)

    def test_unexpected_error_is_redacted(self):
        self.conn.getresponse.side_effect = RuntimeError(TOKEN)
        self.run_hook(SCRIPT["FINAL"])


if __name__ == "__main__":
    unittest.main()
