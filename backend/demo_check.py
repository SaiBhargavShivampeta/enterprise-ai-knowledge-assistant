"""Verify the built UI over loopback using only temporary synthetic data."""

import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

from app.main import create_app
from app.store import Database, provision
from test_platform import pdf

with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp) / "demo.db"
    password = secrets.token_urlsafe()
    provision(Database(target), "Research", "Avery", "steward", password)
    fixture = Path(tmp) / "Helios.pdf"
    fixture.write_bytes(pdf())
    (Path(tmp) / "Assignment 3.pdf").write_bytes(
        pdf("NetApp provides cloud storage. NetApp supports data protection.")
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(create_app(target), access_log=False, log_level="warning")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(120):
                if server.started:
                    break
                time.sleep(0.1)
            subprocess.run(
                ["node", "../frontend/demo.mjs", str(port), str(fixture)],
                input=password,
                text=True,
                check=True,
                env={**os.environ, "NO_PROXY": "127.0.0.1"},
            )
        finally:
            server.should_exit = True
            thread.join(timeout=5)
