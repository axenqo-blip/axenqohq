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
PORT = int(os.getenv("AXENQO_PORT", "8741"))

# Mutable so tests can redirect the data directory to an isolated location.
DATA_DIR = Path(os.getenv("AXENQO_DATA_DIR", str(ROOT)))

PRICE_LAMPORTS = 10_000_000          # 0.01 devnet SOL per vault, fixed by the deployed program
REFUND_SLOTS = 1_512_000             # buyer reclaim window enforced by the program
RPC_URL = os.getenv("AXENQO_DEVNET_RPC", "https://api.devnet.solana.com")
RECEIPT_SIZE = 73
SYSTEM_PROGRAM = "11111111111111111111111111111111"

AI_DAILY_LIMIT = int(os.getenv("AXENQO_AI_DAILY_LIMIT", "20"))        # model calls per wallet per day
AI_GLOBAL_DAILY_LIMIT = int(os.getenv("AXENQO_AI_GLOBAL_DAILY_LIMIT", "300"))
AI_TIMEOUT = 90
AI_MAX_TOKENS = 3000


def origin() -> str:
    local = f"http://127.0.0.1:{PORT}"
    base = os.getenv("AXENQO_ORIGIN", local).rstrip("/")
    if base != local and urlparse(base).scheme != "https":
        raise RuntimeError("Shared deployments require an HTTPS origin.")
    return base


def db_path() -> Path:
    return DATA_DIR / "workspace.sqlite"


def deepseek_key() -> str:
    return os.getenv("DEEPSEEK_API_KEY", "")


def deepseek_model() -> str:
    return os.getenv("DEEPSEEK_MODEL", "deepseek-flash")


def devnet_program() -> str:
    configured = os.getenv("AXENQO_DEVNET_PROGRAM", "").strip()
    if configured:
        return configured if re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", configured) else ""
    receipt = ROOT / "devnet" / "program-id.txt"
    if receipt.is_file():
        value = receipt.read_text(encoding="ascii").strip()
        if re.fullmatch("[1-9A-HJ-NP-Za-km-z]{32,44}", value):
            return value
    return ""
