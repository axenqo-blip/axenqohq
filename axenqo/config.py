"""Runtime configuration. Secrets are read from the environment only and never exposed to the browser."""
import os
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE lines from a local .env. Real environment variables win; nothing is logged."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", key) and value and key not in os.environ:
            os.environ[key] = value


load_env_file(ROOT / ".env")
PORT = int(os.getenv("AXENQO_PORT") or os.getenv("PORT") or "8741")   # hosting platforms hand the port over as PORT
# Listen address. Loopback by default: a machine on the internet must opt in (the container image sets 0.0.0.0).
HOST = os.getenv("AXENQO_HOST", "127.0.0.1").strip() or "127.0.0.1"
# Behind a hosting proxy the peer address is the proxy. With this flag the real client address comes from X-Real-IP and the
# original host from X-Forwarded-Host. Only enable it where every request really passes through a trusted proxy.
TRUST_PROXY = os.getenv("AXENQO_TRUST_PROXY", "").strip() == "1"

# Mutable so tests can redirect the data directory to an isolated location.
DATA_DIR = Path(os.getenv("AXENQO_DATA_DIR", str(ROOT)))

# Network. Everything that touches money is bound to exactly one network: its own database file, program, RPC and
# genesis hash. devnet is the default and stays free of real funds; mainnet only starts when every gate below is met.
NETWORK = os.getenv("AXENQO_NETWORK", "devnet").strip().lower()
if NETWORK not in ("devnet", "mainnet"):
    raise RuntimeError("AXENQO_NETWORK must be devnet or mainnet.")
MAINNET = NETWORK == "mainnet"
GENESIS_HASH = {"devnet": "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG", "mainnet": "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d"}
BASE58 = r"[1-9A-HJ-NP-Za-km-z]{32,44}"

PRICE_LAMPORTS = 10_000_000          # fixed reward per vault, fixed by the deployed program (0.01 SOL)
REFUND_SLOTS = 1_512_000             # buyer reclaim window enforced by the program
# No default RPC for mainnet: a production endpoint is a deliberate choice (the public one is rate limited and unauthenticated).
RPC_URL = os.getenv("AXENQO_MAINNET_RPC", "").strip() if MAINNET else os.getenv("AXENQO_DEVNET_RPC", "https://api.devnet.solana.com")
RECEIPT_SIZE = 73
SYSTEM_PROGRAM = "11111111111111111111111111111111"

AI_DAILY_LIMIT = int(os.getenv("AXENQO_AI_DAILY_LIMIT", "20"))        # model calls per wallet per day
AI_GLOBAL_DAILY_LIMIT = int(os.getenv("AXENQO_AI_GLOBAL_DAILY_LIMIT", "300"))
CHAT_DAILY_LIMIT = int(os.getenv("AXENQO_CHAT_DAILY_LIMIT", "30"))    # persona replies per wallet per day, separate from task runs
CHAT_GLOBAL_DAILY_LIMIT = int(os.getenv("AXENQO_CHAT_GLOBAL_DAILY_LIMIT", "300"))
CHAT_MAX_TOKENS = 1200
AI_TIMEOUT = 90
AI_MAX_TOKENS = 3000


def origin() -> str:
    local = f"http://127.0.0.1:{PORT}"
    base = os.getenv("AXENQO_ORIGIN", local).rstrip("/")
    if base != local and urlparse(base).scheme != "https":
        raise RuntimeError("Shared deployments require an HTTPS origin.")
    return base


def db_path() -> Path:
    # A separate file per network: a task can never be read, funded or settled across networks.
    return DATA_DIR / ("workspace-mainnet.sqlite" if MAINNET else "workspace.sqlite")


def deepseek_key() -> str:
    return os.getenv("DEEPSEEK_API_KEY", "")


def deepseek_model() -> str:
    return os.getenv("DEEPSEEK_MODEL", "deepseek-flash")


def program() -> str:
    """The escrow program for the active network. Mainnet never falls back to the devnet receipt file."""
    if MAINNET:
        value = os.getenv("AXENQO_MAINNET_PROGRAM", "").strip()
        return value if re.fullmatch(BASE58, value) else ""
    configured = os.getenv("AXENQO_DEVNET_PROGRAM", "").strip()
    if configured:
        return configured if re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", configured) else ""
    receipt = ROOT / "devnet" / "program-id.txt"
    if receipt.is_file():
        value = receipt.read_text(encoding="ascii").strip()
        if re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", value):
            return value
    return ""


def _int_env(name: str) -> int:
    try:
        return max(0, int(os.getenv(name, "0").strip() or 0))
    except ValueError:
        return 0


def max_open_vaults() -> int:
    """Most vaults that may be funded and unsettled at once. 0 means no limit (devnet only)."""
    return _int_env("AXENQO_MAX_OPEN_VAULTS")


def funding_paused() -> bool:
    """Emergency stop for new funding. Settlement (release, refund, reclaim) is never blocked.
    Set AXENQO_PAUSE_FUNDING=1, or create a file named PAUSE_FUNDING in the data folder; no restart needed."""
    return os.getenv("AXENQO_PAUSE_FUNDING", "").strip().lower() in ("1", "true", "yes") or (DATA_DIR / "PAUSE_FUNDING").exists()


def local_test() -> bool:
    """Owner-only mainnet rehearsal on this machine (loopback origin, no public https needed). Never for a shared deployment."""
    return MAINNET and os.getenv("AXENQO_MAINNET_LOCAL_TEST", "").strip() == "1"


def mainnet_problems() -> list:
    """Every gate that must hold before the server may start on mainnet. Empty list means the configuration is complete."""
    if not MAINNET:
        return []
    out = []
    if not program():
        out.append("AXENQO_MAINNET_PROGRAM must be the deployed program id.")
    if not re.fullmatch(r"[0-9a-f]{64}", os.getenv("AXENQO_MAINNET_PROGRAM_SHA256", "").strip().lower()):
        out.append("AXENQO_MAINNET_PROGRAM_SHA256 must be the sha256 of the audited program bytes.")
    authority = os.getenv("AXENQO_MAINNET_UPGRADE_AUTHORITY", "").strip()
    if authority != "none" and not re.fullmatch(BASE58, authority):
        out.append("AXENQO_MAINNET_UPGRADE_AUTHORITY must be the expected upgrade authority address, or 'none' for an immutable program.")
    if not os.getenv("AXENQO_MAINNET_AUDIT_REF", "").strip():
        out.append("AXENQO_MAINNET_AUDIT_REF must record the independent audit report (title, date or link).")
    if not RPC_URL.startswith("https://") or "devnet" in RPC_URL or "testnet" in RPC_URL:
        out.append("AXENQO_MAINNET_RPC must be an https mainnet endpoint.")
    if local_test():
        # Owner-only rehearsal on this machine: the server listens on 127.0.0.1 only, so the one allowed origin is the loopback
        # address itself. A public or shared origin still has to be https.
        if HOST not in ("127.0.0.1", "localhost", "::1"):
            out.append("AXENQO_MAINNET_LOCAL_TEST requires the loopback listen address; a server open to the network must use its https origin.")
        if os.getenv("AXENQO_ORIGIN", "").strip():
            out.append("AXENQO_MAINNET_LOCAL_TEST runs on http://127.0.0.1 only; unset AXENQO_ORIGIN (a public origin must be https and must not use local test mode).")
    elif not os.getenv("AXENQO_ORIGIN", "").startswith("https://"):
        out.append("AXENQO_ORIGIN must be the public https origin.")
    if max_open_vaults() < 1:
        out.append("AXENQO_MAX_OPEN_VAULTS must be set (an initial limit on funded, unsettled vaults).")
    return out
