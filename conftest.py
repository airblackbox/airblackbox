"""Shared pytest setup.

The SDK reads and writes under ``~/.air-blackbox``. Every test gets its own
home directory, so results do not depend on what the developer has recorded
there, or on which tests ran before.
"""

import pytest


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path_factory, monkeypatch):
    home = str(tmp_path_factory.mktemp("home"))
    monkeypatch.setenv("HOME", home)
    monkeypatch.setenv("USERPROFILE", home)
    monkeypatch.setenv("AIR_BLACKBOX_TELEMETRY", "off")
