"""Test setup for the server: the data dir and app mode must be set before any server module is imported
(bundle.py reads SE_DATA_DIR / SE_APP_MODE at import time) and bundled data is read from the current dir."""

import os
import sys
import shutil
import tempfile

SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DATA_DIR = tempfile.mkdtemp(prefix="se-cheats-test-")

os.environ["SE_DATA_DIR"] = _DATA_DIR
os.environ["SE_APP_MODE"] = "1"
os.environ.pop("SE_PORT", None)
os.chdir(SRC_DIR)
if SRC_DIR not in sys.path:
	sys.path.insert(0, SRC_DIR)


def pytest_unconfigure(config):
	shutil.rmtree(_DATA_DIR, ignore_errors=True)
