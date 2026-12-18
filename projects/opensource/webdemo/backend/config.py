"""Where the web demo keeps its data, and the list of jobs shared by the server and the modules that read it."""

from pathlib import Path
import os
import queue
import re


HERE = Path(__file__).resolve().parents[1]  # the webdemo folder
# Everything a user produces (history, dashboards, cached reference runs, logs) lives outside the versioned code, in projects/opensource/out/webdemo (git-ignored)
DATA = Path(os.environ.get("ESQC_WEBDEMO_DATA") or HERE.parent / "out" / "webdemo")
DATA.mkdir(parents=True, exist_ok=True)
RUNS_DIR, CACHE_DIR = DATA / "runs", DATA / "cache"
RUNS_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)
JOBS_DIR = DATA / "jobs"
JOBS_DIR.mkdir(exist_ok=True)  # one JSON per finished job: the history survives a restart
JOBS, Q = {}, queue.Queue()
ID = re.compile(r"^[0-9a-f]{8}$")
