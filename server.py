"""AXENQO entry point. Run with `python server.py` or the Windows launcher (Start AXENQO.cmd)."""
import os
import sys
import webbrowser
from http.server import ThreadingHTTPServer
from threading import Timer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from axenqo import config, db  # noqa: E402
from axenqo.api import Handler  # noqa: E402,F401


def init():
    db.init()


def make_server(port=None):
    return ThreadingHTTPServer(("127.0.0.1", config.PORT if port is None else port), Handler)


if __name__ == "__main__":
    init()
    base = config.origin()
    print(base, flush=True)
    if base.startswith("http:") and not os.getenv("AXENQO_NO_BROWSER"):
        Timer(.5, lambda: webbrowser.open(base)).start()
    make_server().serve_forever()
