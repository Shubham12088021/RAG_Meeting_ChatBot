import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

# The suite must never touch a developer's local meetings or vector store.
sandbox = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["STORAGE_DIR"] = sandbox.name
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(sandbox.name) / "test.db").as_posix()

import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def local_app():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
