"""Gunicorn warns at startup when it is told to run more than one worker."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

CONFIG_FILE = Path(__file__).resolve().parents[2] / "gunicorn.conf.py"


@pytest.fixture
def config():
    spec = importlib.util.spec_from_file_location("gunicorn_conf", CONFIG_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _server(workers):
    return SimpleNamespace(
        cfg=SimpleNamespace(workers=workers), log=logging.getLogger("gunicorn.error")
    )


def test_one_worker_starts_without_a_warning(config, caplog):
    with caplog.at_level(logging.WARNING, logger="gunicorn.error"):
        config.when_ready(_server(1))

    assert caplog.records == []


@pytest.mark.parametrize("workers", [2, 4])
def test_more_than_one_worker_is_warned_about(config, caplog, workers):
    with caplog.at_level(logging.WARNING, logger="gunicorn.error"):
        config.when_ready(_server(workers))

    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert f"{workers} gunicorn workers" in message
    assert "--workers 1" in message


def test_gunicorn_finds_the_file_by_itself(monkeypatch):
    """Gunicorn reads `gunicorn.conf.py` from the directory it is started in."""
    from gunicorn.config import get_default_config_file

    monkeypatch.chdir(CONFIG_FILE.parent)

    assert Path(get_default_config_file()) == CONFIG_FILE
