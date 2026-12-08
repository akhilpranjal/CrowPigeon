"""Launcher for the ASGI app.

    python run.py                 # http://127.0.0.1:8000
    python run.py --reload        # auto-reload while developing
    python run.py --host 0.0.0.0 --port 8000

Why not just `uvicorn app.main:app`? On Windows, uvicorn selects a
ProactorEventLoop, which psycopg's async driver cannot use. Launching through
this file pins a selector loop on Windows so the database works. On Linux the
default loop is used and `uvicorn app.main:app` is equally fine.
"""

import argparse
import asyncio
import os
import sys

import uvicorn
from uvicorn.config import Config
from uvicorn.server import Server


def parse_args():
    parser = argparse.ArgumentParser(description='Run the CrowPigeon ASGI app.')
    parser.add_argument('--host', default=os.getenv('HOST', '0.0.0.0' if os.getenv('PORT') else '127.0.0.1'))
    parser.add_argument('--port', type=int, default=int(os.getenv('PORT', '8000')))
    parser.add_argument('--reload', action='store_true', help='Reload on code changes.')
    return parser.parse_args()


def main():
    args = parse_args()
    config = Config(
        'app.main:app',
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level='debug' if os.getenv('DEBUG', '').lower() in {'1', 'true', 'yes', 'on'} else 'info',
    )

    loop_factory = asyncio.SelectorEventLoop if sys.platform == 'win32' else None
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(Server(config).serve())


if __name__ == '__main__':
    main()
