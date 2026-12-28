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


def startup_checks():
    """Refuse to start when the network configuration does not hold. Returns a list of problems."""
    from axenqo import payments
    problems = config.mainnet_problems()
    if problems:
        return problems
    found = payments.verify_cluster()
    # devnet may run offline (RPC unreachable is only a warning), but a wrong network or wrong program is always fatal.
    return [p for p in found if config.MAINNET or "could not be reached" not in p]


class Server(ThreadingHTTPServer):
    request_queue_size = 128     # the default of 5 refuses connections when a few browsers load a page at once


def make_server(port=None):
    return Server((config.HOST, config.PORT if port is None else port), Handler)


if __name__ == "__main__":
    problems = startup_checks()
    if problems:
        print(f"AXENQO will not start on {config.NETWORK}:", *[f"  - {p}" for p in problems], sep="\n", file=sys.stderr)
        sys.exit(2)
    init()
    if config.local_test():
        print("MAINNET LOCAL TEST: real SOL, this machine only (http://127.0.0.1). Not for public use.", file=sys.stderr, flush=True)
    base = config.origin()
    print(base, flush=True)
    if base.startswith("http:") and not os.getenv("AXENQO_NO_BROWSER"):
        Timer(.5, lambda: webbrowser.open(base)).start()
    make_server().serve_forever()
