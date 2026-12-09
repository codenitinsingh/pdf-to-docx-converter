"""Uvicorn entrypoint compatible with both start.bat and start-tunnel.ps1."""

import uvicorn

from src.app import SETTINGS, app

if __name__ == "__main__":
    uvicorn.run(
        app,
        host=SETTINGS["host"],
        port=SETTINGS["port"],
        log_level="info",
    )
