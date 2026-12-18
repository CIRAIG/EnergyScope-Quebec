"""Imported FIRST by every test module. The tests start a real server object and post runs to it: without this, the jobs they create
are written to the user's own history (out/webdemo/jobs). The data folder is redirected to a temporary one before `server` is imported,
whichever test module Python loads first, and importing `server` onto a real folder stops the tests instead of polluting it."""

import os
import tempfile

if "esqc_test_" not in os.environ.get("ESQC_WEBDEMO_DATA", ""):
    os.environ["ESQC_WEBDEMO_DATA"] = tempfile.mkdtemp(prefix="esqc_test_")
TMP = os.environ["ESQC_WEBDEMO_DATA"]


def check(server):
    if "esqc_test_" not in str(server.DATA):
        raise RuntimeError(f"the tests would write to {server.DATA}: import _isolate before server")
