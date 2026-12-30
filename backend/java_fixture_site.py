"""Disposable site for the organizer's local Java browser test."""
import os
import socket
import sys

import uvicorn
from fastapi.staticfiles import StaticFiles

from app.db import local
from demo import initialize
from main import app


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as listener:
        if not local() or listener.getsockname()[0] != "127.0.0.1":
            raise SystemExit("The Java fixture requires a local demo and loopback socket.")
        initialize(os.environ["DEMO_DB"])
        app.mount("/", StaticFiles(directory=os.environ["AYPC_FIXTURE_DIR"], html=True))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        server.run(sockets=[listener])
