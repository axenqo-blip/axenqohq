"""Visual-test fixture server on port 8743: isolated database, fake AI and fake devnet chain, three signed-in wallets.
Never touches workspace.sqlite. Usage: python tests/serve_fixture.py  (prints session cookies for buyer/publisher/stranger)."""
import json, os, pathlib, sys, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import helpers  # noqa: E402
from axenqo import config, db, ai  # noqa: E402
import accounts, server  # noqa: E402

PORT = int(os.environ.get("AXENQO_FIXTURE_PORT", "8743"))
config.PORT = PORT
os.environ["AXENQO_PORT"] = str(PORT)
tmp = tempfile.mkdtemp()
config.DATA_DIR = pathlib.Path(tmp)
os.environ["AXENQO_DEVNET_PROGRAM"] = helpers.wallet()
os.environ["DEEPSEEK_API_KEY"] = "fixture-not-real"
os.environ["AXENQO_ORIGIN"] = f"http://127.0.0.1:{PORT}"
TASK = "## Two-week launch plan\n\n**Day 1 · Define the audience**\nActivity: list target teams.\nOutput: audience brief.\n\n| Day | Output |\n|---|---|\n| 5 | Friction log |\n\n```diff\n- old\n+ new\n```\n<script>alert(1)</script>"


def fake_ai(payload):
    """Local stand-in, always labelled as such. In chat, a message containing "slow" waits and one containing "fail" times out."""
    if payload["max_tokens"] != config.CHAT_MAX_TOKENS:
        return {"choices": [{"message": {"content": TASK}}]}
    said = payload["messages"][-1]["content"]
    time.sleep(8 if "slow" in said else 1.2)
    if "fail" in said:
        raise TimeoutError()
    return {"choices": [{"message": {"content": f"**Test reply, no AI model was called.** You wrote {len(said.split())} words.\n\n1. Confirm the goal\n2. List the milestones\n\n```diff\n- old line\n+ new line\n```\n<img src=x onerror=alert(1)>"}}]}


ai.transport = fake_ai
if "--preview" in sys.argv:      # the state of a server without an AI key
    del os.environ["DEEPSEEK_API_KEY"]
server.init()
cookies = {}
with db.tx() as c:
    for who in ("buyer", "publisher", "stranger"):
        addr = helpers.wallet(); token = f"fixture-{who}"
        c.execute("insert into sessions values(?,?,?)", (accounts.digest(token), addr, time.time() + 86400)); cookies[who] = (addr, token)
print(json.dumps(cookies), flush=True)
srv = server.make_server(PORT)
srv.serve_forever()
