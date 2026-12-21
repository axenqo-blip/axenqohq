"""Test harness: isolated database, in-thread server, three wallets, fake DeepSeek and a fake devnet chain."""
import base64
import json
import os
import pathlib
import secrets
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import accounts  # noqa: E402
from axenqo import ai, config, db, payments  # noqa: E402
import server  # noqa: E402


def wallet():
    return accounts.address(secrets.token_bytes(32))


class Env:
    def __init__(self, live=False, program=True):
        self.tmp = tempfile.TemporaryDirectory()
        config.DATA_DIR = pathlib.Path(self.tmp.name)
        os.environ.pop("DEEPSEEK_API_KEY", None)
        os.environ.pop("AXENQO_ORIGIN", None)
        self.program = accounts.address(secrets.token_bytes(32))
        if program:
            os.environ["AXENQO_DEVNET_PROGRAM"] = self.program
        else:
            os.environ.pop("AXENQO_DEVNET_PROGRAM", None)
        if live:
            os.environ["DEEPSEEK_API_KEY"] = "test-key-not-real"
        self.ai_calls = []
        ai.transport = self._fake_ai
        from axenqo.util import LIMITER
        LIMITER.hits.clear()   # every test starts with a fresh rate-limit budget, like a fresh server
        server.init()
        self.httpd = server.make_server(0)
        port = self.httpd.server_port
        os.environ["AXENQO_ORIGIN"] = "http://127.0.0.1:%d" % port
        config.PORT = port
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % port
        self.who = {}
        self.chain = FakeChain(self)
        payments.transport = self.chain.rpc

    def _fake_ai(self, payload):
        self.ai_calls.append(payload)
        if getattr(self, "ai_fail", False):
            raise TimeoutError()
        n = len(self.ai_calls)
        return {"choices": [{"message": {"content": "## Delivery %d\n<script>alert(1)</script>\nDone." % n}}]}

    def login(self, name):
        addr = wallet()
        token = secrets.token_urlsafe(16)
        with db.tx() as c:
            c.execute("insert into sessions values(?,?,?)", (accounts.digest(token), addr, time.time() + 600))
        self.who[name] = (addr, token)
        return addr

    def addr(self, name):
        return self.who[name][0]

    def req(self, who, method, path, payload=None, headers=None):
        data = None if payload is None else json.dumps(payload).encode()
        h = {"Origin": self.base}
        if who in self.who:
            h["Cookie"] = "session=" + self.who[who][1]
        elif who:
            h["Cookie"] = "session=" + who
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data, h, method=method)
        try:
            with urllib.request.urlopen(r) as f:
                return f.status, json.load(f)
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def get(self, who, path): return self.req(who, "GET", path)
    def post(self, who, path, payload=None): return self.req(who, "POST", path, payload if payload is not None else {})

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        os.environ.pop("AXENQO_ORIGIN", None)
        os.environ.pop("AXENQO_DEVNET_PROGRAM", None)
        os.environ.pop("DEEPSEEK_API_KEY", None)
        self.tmp.cleanup()


class FakeChain:
    """Minimal devnet stand-in. Tests describe what is on chain; the server must verify it."""

    def __init__(self, env):
        self.env = env
        self.txs = {}      # signature -> dict(err, signer, keys, slot)
        self.vaults = {}   # vault -> dict(state, buyer, seller, lamports, owner)
        self.down = False

    def rpc(self, method, params):
        if self.down:
            raise payments.RpcError("Devnet RPC is unavailable right now.")
        if method == "getMinimumBalanceForRentExemption":
            return 1_531_680
        if method == "getSignatureStatuses":
            tx = self.txs.get(params[0][0])
            if not tx:
                return {"value": [None]}
            return {"value": [{"err": tx["err"], "confirmationStatus": tx.get("confirmation", "confirmed"), "slot": tx["slot"]}]}
        if method == "getTransaction":
            tx = self.txs[params[0]]
            return {"slot": tx["slot"], "blockTime": 1_790_000_000, "meta": {"err": tx["err"]}, "transaction": {"message": {"accountKeys": tx["keys"], "instructions": tx.get("instructions", [])}}}
        if method == "getAccountInfo":
            v = self.vaults.get(params[0])
            if not v:
                return {"value": None}
            raw = bytes([v["state"]]) + accounts.decode_address(v["buyer"]) + accounts.decode_address(v["seller"]) + bytes(8)
            return {"value": {"owner": v["owner"], "lamports": v["lamports"], "data": [base64.b64encode(raw).decode(), "base64"]}}
        raise AssertionError(method)

    def land(self, task, kind, signer, state=None, err=None, **over):
        """Pretend a wallet-signed transaction was confirmed. Returns its signature."""
        sig = accounts.address(secrets.token_bytes(64))
        vault = payments.vault_address(task["buyer"], task["id"], self.env.program)
        want = state or {"fund": 1, "release": 2, "refund": 3}[kind]
        self.vaults[vault] = dict(state=want, buyer=task["buyer"], seller=task["publisher"], lamports=11_531_680 if want == 1 else 1_531_680, owner=self.env.program)
        self.vaults[vault].update(over.pop("vault", {}))
        target = task["buyer"] if kind == "refund" else task["publisher"]
        clock = "SysvarC1ock11111111111111111111111111111111"
        keys = over.pop("keys", list(dict.fromkeys([signer, vault, target, self.env.program, clock])))
        raw = bytes([{"fund": 0, "release": 1, "refund": 2}[kind]])
        if kind == "fund":
            import hashlib
            raw += hashlib.sha256(task["id"].encode()).hexdigest()[:32].encode()
        instructions = over.pop("instructions", [dict(programIdIndex=keys.index(self.env.program), accounts=[keys.index(a) for a in [vault, signer, target, clock]], data=accounts.address(raw))] if all(a in keys for a in [vault, signer, target, clock, self.env.program]) else [])
        self.txs[sig] = dict(err=err, slot=100, keys=keys, instructions=instructions)
        return sig
