"""Deterministic test defaults; release packages do not include this file."""

import os


os.environ.setdefault("HPNET_TEST_MODE", "1")
