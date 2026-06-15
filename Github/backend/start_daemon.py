#!/usr/bin/env python3
"""Start RAG Agent Studios server as a daemon."""
import os
import sys

def daemonize():
    if os.fork() > 0:
        sys.exit(0)
    os.setsid()
    if os.fork() > 0:
        sys.exit(0)
    sys.stdout.flush()
    sys.stderr.flush()
    devnull = open(os.devnull, 'r')
    os.dup2(devnull.fileno(), sys.stdin.fileno())

if __name__ == '__main__':
    os.chdir('/Users/edmartinsleal/Desktop/Projetos/IDEs/Opencode/Piloto2/backend')
    sys.path.insert(0, '.')
    daemonize()
    from uvicorn import run
    from main import app
    run(app, host='0.0.0.0', port=8000, timeout_keep_alive=1800)
