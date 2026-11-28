"""
dashboard.py - one-command entry point for the AgriAgent dashboard.

    python dashboard.py                 # http://localhost:8000
    python dashboard.py --port 9000 --reload

Serves the API (server/app.py) and, once built, the web app in web/dist.
"""

import argparse

import uvicorn

from agents.settings import load_env

load_env()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AgriAgent Punjab dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="Restart on code changes (development)")
    args = parser.parse_args()
    uvicorn.run("server.app:app", host=args.host, port=args.port, reload=args.reload)
