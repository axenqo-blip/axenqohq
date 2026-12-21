"""Escrow records for the configured network. The chain is the source of truth: a payment row is only marked confirmed after the
server has read the transaction and the vault account over RPC and checked program, parties, signer and state."""
import base64
import hashlib
import os
import json
import time
from urllib.request import Request, urlopen

import accounts
from . import config, db
from .util import ApiError

VAULT_STATE = {"fund": 1, "release": 2, "refund": 3}
PENDING_EXPIRY = 240  # seconds. A legacy transaction cannot land after its blockhash expires (~90s).


class RpcError(Exception):
    pass


def _rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    try:
        with urlopen(Request(config.RPC_URL, body, {"Content-Type": "application/json"}), timeout=8) as r:
            data = json.load(r)
    except Exception:
        raise RpcError(f"The Solana {config.NETWORK} RPC is unavailable right now.")
    if "error" in data:
        raise RpcError(data["error"].get("message", "RPC error"))
    return data["result"]


transport = _rpc  # tests replace this with a fake chain


def task_seed(task_id):
    # The deployed sBPF ABI requires exactly 32 seed bytes, not the 12-byte AXQ task ID.
    return hashlib.sha256(task_id.encode('utf-8')).hexdigest()[:32].encode('ascii')


def vault_address(buyer, task_id, program):
    raw = hashlib.sha256(accounts.decode_address(buyer) + task_seed(task_id) + accounts.decode_address(program)).digest()
    return accounts.address(raw)


def explorer(signature):
    return f"https://explorer.solana.com/tx/{signature}" + ("" if config.MAINNET else "?cluster=devnet")


def verify_cluster():
    """Startup check. The RPC endpoint must be the configured network (genesis hash) and, when a program is set, the deployed
    program must be what the owner approved. Returns a list of problems; empty means everything matches."""
    problems = []
    try:
        genesis = transport("getGenesisHash", [])
    except Exception as e:
        return [f"The RPC endpoint could not be reached ({type(e).__name__}). Nothing was verified."]
    if genesis != config.GENESIS_HASH[config.NETWORK]:
        return [f"The RPC endpoint is not Solana {config.NETWORK} (genesis hash {str(genesis)[:12]}…). Refusing to use it."]
    program = config.program()
    if not program:
        return problems
    try:
        info = transport("getAccountInfo", [program, {"encoding": "base64"}])["value"]
        if not info or not info.get("executable") or info.get("owner") != "BPFLoaderUpgradeab1e11111111111111111111111":
            return problems + ["The configured program is missing, not executable, or not an upgradeable program."]
        data_address = accounts.address(base64.b64decode(info["data"][0])[4:36])
        pdata = base64.b64decode(transport("getAccountInfo", [data_address, {"encoding": "base64"}])["value"]["data"][0])
        has_authority, authority, code = pdata[12] == 1, accounts.address(pdata[13:45]), pdata[45:]
        digest = hashlib.sha256(code).hexdigest()
        want = os.getenv("AXENQO_MAINNET_PROGRAM_SHA256", "").strip().lower()
        if config.MAINNET and digest != want:
            problems.append(f"The deployed program bytes (sha256 {digest[:16]}…) are not the approved build.")
        declared = os.getenv("AXENQO_MAINNET_UPGRADE_AUTHORITY", "").strip()
        if config.MAINNET and (authority if has_authority else "none") != declared:
            problems.append("The program's upgrade authority is not the declared one. Someone may be able to replace the program.")
    except Exception as e:
        problems.append(f"The program could not be verified on-chain ({type(e).__name__}).")
    return problems


def valid_signature(sig):
    try:
        if not isinstance(sig, str) or not 80 <= len(sig) <= 90:
            return False
        num = 0
        for ch in sig:
            i = accounts.ALPHABET.find(ch)
            if i < 0:
                return False
            num = num * 58 + i
        return num.bit_length() <= 512 and (num.bit_length() + 7) // 8 + (len(sig) - len(sig.lstrip("1"))) == 64
    except Exception:
        return False


def quote(buyer=""):
    """Numbers shown before the wallet opens. Rent comes from RPC when reachable; otherwise the stored fallback is marked as an estimate."""
    rent, estimated = 517_575, True  # measured on devnet for a 73-byte account; refreshed from RPC below
    try:
        rent = int(transport("getMinimumBalanceForRentExemption", [config.RECEIPT_SIZE]))
        estimated = False
    except Exception:
        pass
    fee = 5000
    return dict(network=config.NETWORK, real_funds=config.MAINNET, funding_paused=config.funding_paused(), program=config.program(), escrow_lamports=config.PRICE_LAMPORTS, rent_lamports=rent,
                fee_lamports=fee, total_lamports=config.PRICE_LAMPORTS + rent + fee, rent_estimated=estimated,
                refund_slots=config.REFUND_SLOTS,
                refund_policy="The publisher can refund at any time. You can reclaim the funds yourself after 1,512,000 slots (about 7 days). "
                              "Rent stays in the receipt account after settlement.")


def check_chain(task, payment):
    """Returns (status, detail, slot, block_time) for one payment. status is 'submitted', 'confirmed' or 'failed'."""
    program = config.program()
    if not program:
        return "submitted", f"No {config.NETWORK} program is configured.", None, None
    sig = payment["signature"]
    try:
        statuses = transport("getSignatureStatuses", [[sig], {"searchTransactionHistory": True}])["value"]
        st = statuses[0]
        if st is None:
            if time.time() - payment["created"] > PENDING_EXPIRY:
                return "failed", f"The transaction was never confirmed on {config.NETWORK} and its blockhash has expired. You can submit a new one.", None, None
            return "submitted", f"Waiting for {config.NETWORK} confirmation.", None, None
        if st.get("err"):
            return "failed", f"The transaction failed on {config.NETWORK}.", st.get("slot"), None
        if st.get("confirmationStatus") not in ("confirmed", "finalized"):
            return "submitted", f"Waiting for {config.NETWORK} confirmation.", None, None
        tx = transport("getTransaction", [sig, {"encoding": "json", "commitment": "confirmed", "maxSupportedTransactionVersion": 0}])
        if not tx or (tx.get("meta") or {}).get("err"):
            return "failed", "The transaction did not succeed.", None, None
        keys = tx["transaction"]["message"]["accountKeys"]
        vault = vault_address(task["buyer"], task["id"], program)
        if keys[0] != payment["signer"] or program not in keys or vault not in keys:
            return "failed", "The transaction does not involve this task's vault, program and wallet.", None, None
        # A transaction mentioning a vault is not proof that it performed this action.
        msg = tx["transaction"]["message"]
        kind = payment["kind"]
        target = task["publisher"] if kind in ("fund", "release") else task["buyer"]
        expected_data = accounts.address(bytes([{"fund": 0, "release": 1, "refund": 2}[kind]]) + (task_seed(task["id"]) if kind == "fund" else b""))
        expected_accounts = [vault, payment["signer"], target, "SysvarC1ock11111111111111111111111111111111"]
        matching = [ix for ix in msg.get("instructions", []) if keys[ix["programIdIndex"]] == program and ix.get("data") == expected_data and [keys[i] for i in ix.get("accounts", [])] == expected_accounts]
        if len(matching) != 1:
            return "failed", "The transaction does not contain the expected AXENQO escrow instruction.", None, None
        info = transport("getAccountInfo", [vault, {"encoding": "base64", "commitment": "confirmed"}])["value"]
        if not info or info.get("owner") != program:
            return "failed", "The vault account is missing or not owned by the AXENQO program.", None, None
        import base64
        data = base64.b64decode(info["data"][0])
        if len(data) != config.RECEIPT_SIZE or accounts.address(data[1:33]) != task["buyer"] or accounts.address(data[33:65]) != task["publisher"]:
            return "failed", "The vault parties do not match this task.", None, None
        state = data[0]
        want = VAULT_STATE[payment["kind"]]
        if payment["kind"] == "fund" and state not in (1, 2, 3):
            return "failed", "The vault is not funded.", None, None
        if payment["kind"] != "fund" and state != want:
            return "failed", "The vault is not in the expected state for this action.", None, None
        if payment["kind"] == "fund" and state == 1:
            # The vault must keep its rent after the reward leaves, or every exit (release, refund, reclaim) fails and the funds are locked.
            need = config.PRICE_LAMPORTS + int(transport("getMinimumBalanceForRentExemption", [config.RECEIPT_SIZE]))
            if info.get("lamports", 0) < need:
                return "failed", "The vault holds less than the agreed amount plus its rent deposit, so it could never be settled.", None, None
        return "confirmed", f"Verified on {config.NETWORK}.", tx.get("slot"), tx.get("blockTime")
    except RpcError as e:
        return "submitted", str(e), None, None
    except (KeyError, IndexError, TypeError, ValueError):
        return "failed", f"The {config.NETWORK} response could not be verified.", None, None


def sync(payment_id):
    """Re-read the chain for a payment and apply the outcome. Safe to call repeatedly; it never creates a transaction."""
    with db.read() as c:
        p = c.execute("select * from payments where id=?", (payment_id,)).fetchone()
        t = c.execute("select * from tasks where id=?", (p["task_id"],)).fetchone() if p else None
    if not p or not t or p["status"] != "submitted":
        return
    status, detail, slot, block_time = check_chain(dict(t), dict(p))
    with db.tx() as c:
        cur = c.execute("select status from payments where id=?", (payment_id,)).fetchone()
        if cur["status"] != "submitted":
            return
        c.execute("update payments set status=?,detail=?,slot=?,block_time=?,updated=? where id=?",
                  (status, detail, slot, block_time, db.now(), payment_id))
        if status == "confirmed":
            apply_confirmed(c, t["id"], p["kind"], p["signer"])
        elif status == "failed":
            if p["kind"] == "fund":
                c.execute("update tasks set payment_status='failed',updated=? where id=? and payment_status in ('none','submitted','failed')", (db.now(), t["id"]))
            db.event(c, t["id"], p["signer"], "system", "payment_failed", f"{p['kind']}: {detail}")


def apply_confirmed(c, task_id, kind, signer):
    t = c.execute("select * from tasks where id=?", (task_id,)).fetchone()
    if kind == "fund":
        c.execute("update tasks set payment_status='funded',status=case when status='awaiting_funding' then 'in_progress' else status end,updated=? where id=?", (db.now(), task_id))
    elif kind == "release":
        c.execute("update tasks set payment_status='released',updated=? where id=?", (db.now(), task_id))
    else:
        c.execute("update tasks set payment_status='refunded',updated=? where id=?", (db.now(), task_id))
    role = "buyer" if signer == t["buyer"] else "publisher"
    db.event(c, task_id, signer, role, f"payment_{kind}_confirmed", f"Verified on {config.NETWORK}.")
    if kind == "refund" and not t["ai_running"] and t["status"] in ("awaiting_funding", "in_progress", "revision_requested", "ready_for_review", "failed"):
        # The money is back with the buyer, so the paid job is over. Close it instead of leaving it half open.
        c.execute("update tasks set status='cancelled',updated=? where id=?", (db.now(), task_id))
        db.event(c, task_id, "system", "system", "task_cancelled", "Closed because the escrow was refunded to the buyer.")


def submit(wallet, task_id, kind, signature):
    """Record a signature the wallet reports. No funds move here; this only registers a transaction to be verified."""
    if kind not in ("fund", "release", "refund"):
        raise ApiError(400, "Unknown payment action.")
    if not config.program():
        raise ApiError(409, f"Escrow is not available: no {config.NETWORK} program is configured.")
    with db.tx() as c:
        t = c.execute("select * from tasks where id=? and (buyer=? or publisher=?)", (task_id, wallet, wallet)).fetchone()
        if not t:
            raise ApiError(404, "Task not found.")
        if not t["escrow"] or not t["publisher"]:
            raise ApiError(409, "This task does not use escrow.")
        pay = t["payment_status"]
        if kind == "fund" and not (wallet == t["buyer"] and t["status"] == "awaiting_funding" and pay in ("none", "failed", "submitted")):
            raise ApiError(409, "Only the buyer can fund, and only while the task is awaiting funding.")
        if kind == "fund" and pay != "submitted":
            # Safety valves. They only stop NEW funding; release, refund and reclaim always stay available.
            if config.funding_paused():
                raise ApiError(409, "New escrow funding is paused right now. Existing escrows can still be released or refunded.")
            limit = config.max_open_vaults()
            if limit and c.execute("select count(*) from tasks where escrow=1 and payment_status in ('submitted','funded')").fetchone()[0] >= limit:
                raise ApiError(409, "Escrow funding is at its temporary limit. Try again later.")
        if kind == "release" and not (wallet == t["buyer"] and t["status"] == "accepted" and pay == "funded"):
            raise ApiError(409, "Payment can be released by the buyer after the delivery is accepted.")
        if kind == "refund" and pay != "funded":
            raise ApiError(409, "There are no funds to refund.")
        if kind == "refund" and wallet not in (t["buyer"], t["publisher"]):
            raise ApiError(403, "Not allowed.")
        if not valid_signature(signature):
            raise ApiError(400, "That does not look like a Solana transaction signature.")
        existing = c.execute("select * from payments where signature=?", (signature,)).fetchone()
        if existing:
            if existing["task_id"] == task_id and existing["kind"] == kind:
                return existing["id"]
            raise ApiError(409, "That signature is already recorded.")
        if c.execute("select 1 from payments where task_id=? and kind=? and status='submitted'", (task_id, kind)).fetchone():
            raise ApiError(409, "A transaction for this action is already pending. Refresh its status instead of sending another.")
        vault = vault_address(t["buyer"], t["id"], config.program())
        cur = c.execute("insert into payments(task_id,kind,signer,signature,status,vault,amount,detail,created,updated) values(?,?,?,?,?,?,?,?,?,?)",
                        (task_id, kind, wallet, signature, "submitted", vault, config.PRICE_LAMPORTS, f"Waiting for {config.NETWORK} confirmation.", db.now(), db.now()))
        if kind == "fund":
            c.execute("update tasks set payment_status='submitted',updated=? where id=?", (db.now(), task_id))
        db.event(c, task_id, wallet, "buyer" if wallet == t["buyer"] else "publisher", f"payment_{kind}_submitted", signature)
        return cur.lastrowid


def refresh_task(task_id):
    with db.read() as c:
        ids = [r["id"] for r in c.execute("select id from payments where task_id=? and status='submitted'", (task_id,))]
    for i in ids:
        sync(i)


def for_task(c, task_id, program=None):
    program = program if program is not None else config.program()
    rows = c.execute("select * from payments where task_id=? order by id", (task_id,)).fetchall()
    return [dict(id=r["id"], kind=r["kind"], status=r["status"], signature=r["signature"], signer=r["signer"], vault=r["vault"],
                 amount_lamports=r["amount"], slot=r["slot"], block_time=r["block_time"], detail=r["detail"],
                 created=r["created"], explorer=explorer(r["signature"])) for r in rows]
