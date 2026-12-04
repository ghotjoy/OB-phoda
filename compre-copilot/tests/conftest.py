"""The test suite is offline, even when a developer has configured credentials."""
import socket

import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError('Network access during offline tests')
    monkeypatch.setattr(socket.socket, 'connect', reject)
    monkeypatch.setattr(socket, 'getaddrinfo', reject)
    for name in ('GEMINI_API_KEY','OPENAI_API_KEY'):
        monkeypatch.delenv(name, raising=False)
