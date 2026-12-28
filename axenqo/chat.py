"""Persona conversations: owner-scoped history, one model call per explicit request, and opt-in notes.
Every query is filtered by owner, so a guessed ID answers 404 exactly like an unknown one. Chat never creates tasks or touches payments."""
import re
import secrets
from datetime import date

from . import ai, config, db
from .personas import PERSONAS, system_prompt
from .service import auto_title, many, one
from .util import LIMITER, ApiError, bad, text

MESSAGE_LIMIT = 4000
MAX_CONVERSATIONS = 100
MAX_MESSAGES = 200
MAX_NOTES = 20
CONTEXT_MESSAGES = 20
CONTEXT_CHARS = 24000
STALE_AFTER = config.AI_TIMEOUT + 60     # a run older than this belongs to a request that can no longer answer
INTERRUPTED = "The reply was interrupted. Try again."

# ---------------------------------------------------------------- secrets never reach the database or the model

_SECRETS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])[1-9A-HJ-NP-Za-km-z]{86,90}(?![1-9A-HJ-NP-Za-km-z])"),   # Solana secret key
    re.compile(r"\[\s*(?:\d{1,3}\s*,\s*){63}\d{1,3}\s*\]"),                                          # key file byte array
    re.compile(r"(?i)\b(?:seed|recovery|secret)\s+phrase\b\W*(?:is\W+)?(?:[a-z]{3,8}[\s,]+){11,}[a-z]{3,8}\b"),
]
_NOT_SEED_WORDS = {"the", "and", "for", "your", "our", "are", "from", "into", "how", "was", "has", "not", "but"}
_CARD = re.compile(r"(?<![\d.])(?:\d[ -]?){13,19}(?![\d.])")
_ADDRESS = re.compile(r"(?<![1-9A-HJ-NP-Za-km-z])" + config.BASE58 + r"(?![1-9A-HJ-NP-Za-km-z])")


def _luhn(digits):
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _looks_secret(value):
    if any(p.search(value) for p in _SECRETS):
        return True
    words = value.split()
    if len(words) in (12, 15, 18, 21, 24) and all(re.fullmatch(r"[a-z]{3,8}", w) for w in words) and not _NOT_SEED_WORDS & set(words):
        return True
    for m in _CARD.finditer(value):
        digits = re.sub(r"\D", "", m[0])
        if 13 <= len(digits) <= 19 and digits[0] in "3456" and _luhn(digits):
            return True
    return False


def _safe_text(p, key, limit, minimum=1):
    value = text(p, key, limit, minimum=minimum)
    if _looks_secret(value):
        raise bad("This looks like it contains a private key, seed phrase, API key or card number. Remove it and try again. Nothing was saved or sent.", key)
    return value


# ---------------------------------------------------------------- reads

def _persona(c, agent_id):
    a = one(c, "select id,name from agents where id=? and builtin=1", agent_id) if agent_id in PERSONAS else None
    if not a:
        raise ApiError(404, "Persona not found.")
    return a


def _own(c, wallet, cid):
    r = one(c, "select * from conversations where id=? and owner=?", cid, wallet)
    if not r:
        raise ApiError(404, "Conversation not found.")
    return r


def _busy(conv):
    return bool(conv["run_id"]) and db.now() - conv["run_started"] < STALE_AFTER


def usage(c, wallet):
    r = one(c, "select n from usage where day=? and wallet=? and kind='chat'", date.today().isoformat(), wallet)
    return dict(used=r["n"] if r else 0, limit=config.CHAT_DAILY_LIMIT)


def overview(c, wallet):
    rows = many(c, "select * from conversations v where owner=? and exists(select 1 from chat_messages m where m.conversation_id=v.id) order by updated desc,rowid desc", wallet)
    return dict(live=ai.available(), usage=usage(c, wallet), message_limit=MESSAGE_LIMIT,
                conversations=[dict(id=r["id"], agent=r["agent_id"], title=r["title"], updated=r["updated"], busy=_busy(r)) for r in rows])


def view(c, wallet, cid):
    r = _own(c, wallet, cid)
    busy = _busy(r)
    rows = many(c, "select id,role,content,status,error,truncated,created from chat_messages where conversation_id=? order by id", cid)
    for m in rows:
        m["truncated"] = bool(m["truncated"])
        if m["status"] == "pending" and not busy:
            m.update(status="failed", error=INTERRUPTED)
    return dict(id=r["id"], agent=r["agent_id"], title=r["title"], created=r["created"], updated=r["updated"], busy=busy, messages=rows, usage=usage(c, wallet))


# ---------------------------------------------------------------- conversations

def create(c, wallet, p):
    agent = _persona(c, text(p, "agent", 60))
    empty = one(c, "select id from conversations v where owner=? and agent_id=? and not exists(select 1 from chat_messages m where m.conversation_id=v.id)", wallet, agent["id"])
    if empty:
        return empty["id"]
    if one(c, "select count(*) n from conversations where owner=?", wallet)["n"] >= MAX_CONVERSATIONS:
        raise ApiError(409, f"You have {MAX_CONVERSATIONS} saved conversations. Delete one to start another.")
    cid = "c-" + "".join(secrets.choice(db.CROCKFORD) for _ in range(20)).lower()
    c.execute("insert into conversations(id,owner,agent_id,title,created,updated) values(?,?,?,'',?,?)", (cid, wallet, agent["id"], db.now(), db.now()))
    return cid


def delete(c, wallet, cid):
    _own(c, wallet, cid)
    c.execute("delete from chat_messages where conversation_id=?", (cid,))
    c.execute("delete from conversations where id=? and owner=?", (cid, wallet))


# ---------------------------------------------------------------- one request, one model call

def _spend(c, wallet):
    day = date.today().isoformat()
    if usage(c, wallet)["used"] >= config.CHAT_DAILY_LIMIT:
        raise ApiError(429, f"Daily chat limit reached ({config.CHAT_DAILY_LIMIT} replies per wallet). It resets tomorrow.", "quota")
    if one(c, "select coalesce(sum(n),0) n from usage where day=? and kind='chat'", day)["n"] >= config.CHAT_GLOBAL_DAILY_LIMIT:
        raise ApiError(429, "Chat has reached its daily limit for everyone. Try again tomorrow.", "quota")
    c.execute("insert into usage(day,wallet,kind,n) values(?,?,'chat',1) on conflict(day,wallet,kind) do update set n=n+1", (day, wallet))


def _context(c, conv, message_id):
    """Newest messages first until a limit is reached. Failed and stopped messages never got an answer, so they are left out."""
    rows = many(c, "select id,role,content from chat_messages where conversation_id=? and (status='done' or id=?) order by id desc limit ?", conv["id"], message_id, CONTEXT_MESSAGES)
    out, size = [], 0
    for m in rows:
        size += len(m["content"])
        if out and size > CONTEXT_CHARS:
            break
        out.append(dict(role=m["role"], content=m["content"]))
    while out[-1]["role"] != "user":
        out.pop()
    return out[::-1]


def _start(c, wallet, conv, message_id):
    agent = _persona(c, conv["agent_id"])
    _spend(c, wallet)
    run = secrets.token_hex(8)
    c.execute("update conversations set run_id=?,run_started=?,updated=? where id=?", (run, db.now(), db.now(), conv["id"]))
    c.execute("update chat_messages set status='pending',error='' where id=?", (message_id,))
    notes = [n["content"] for n in many(c, "select n.content from persona_notes n join persona_memory m on m.owner=n.owner and m.agent_id=n.agent_id "
                                           "where n.owner=? and n.agent_id=? and m.enabled=1 order by n.id", wallet, agent["id"])]
    return run, system_prompt(agent, notes), _context(c, conv, message_id)


def _finish(cid, message_id, run, reply=None, error=""):
    """Store the outcome only when this run is still the current one: a stopped or deleted conversation discards it."""
    with db.tx() as c:
        if not c.execute("update conversations set run_id='',updated=? where id=? and run_id=?", (db.now(), cid, run)).rowcount:
            return
        c.execute("update chat_messages set status=?,error=? where id=?", ("failed" if error else "done", error, message_id))
        if reply:
            c.execute("insert into chat_messages(conversation_id,role,content,status,truncated,created) values(?,'assistant',?,'done',?,?)",
                      (cid, reply[0], int(reply[1]), db.now()))


def _check_ready(wallet):
    if not ai.available():
        raise ApiError(409, "Chat is not switched on for this server.", "no_key")
    if not LIMITER.allow(("chat", wallet), 12, 60):
        raise ApiError(429, "Too many messages. Wait a minute and try again.")


def _run(wallet, cid, message_id, run, system, messages):
    try:
        reply = ai.chat(system, messages)
    except ai.AIError as e:
        _finish(cid, message_id, run, error=str(e))
        raise ApiError(502, str(e), "ai")
    except BaseException:
        _finish(cid, message_id, run, error=INTERRUPTED)
        raise
    _finish(cid, message_id, run, reply=reply)
    with db.read() as c:
        return view(c, wallet, cid)


def send(wallet, cid, p):
    content = _safe_text(p, "content", MESSAGE_LIMIT)
    key = text(p, "request_id", 64, minimum=8)
    with db.read() as c:
        _own(c, wallet, cid)
        if one(c, "select 1 x from chat_messages where conversation_id=? and request_key=?", cid, key):
            return view(c, wallet, cid)     # the same request again: report its state, never call the model twice
    _check_ready(wallet)
    with db.tx() as c:
        conv = _own(c, wallet, cid)
        if one(c, "select 1 x from chat_messages where conversation_id=? and request_key=?", cid, key):
            return view(c, wallet, cid)
        if _busy(conv):
            raise ApiError(409, "A reply is still on its way. Wait for it or stop it first.", "busy")
        if one(c, "select count(*) n from chat_messages where conversation_id=?", cid)["n"] >= MAX_MESSAGES:
            raise ApiError(409, "This conversation is full. Start a new one to continue.", "full")
        c.execute("update chat_messages set status='failed',error=? where conversation_id=? and status='pending'", (INTERRUPTED, cid))
        mid = c.execute("insert into chat_messages(conversation_id,role,content,status,request_key,created) values(?,'user',?,'pending',?,?)", (cid, content, key, db.now())).lastrowid
        if not conv["title"]:
            c.execute("update conversations set title=? where id=?", (auto_title(content, 60), cid))
        run = _start(c, wallet, conv, mid)
    return _run(wallet, cid, mid, *run)


def retry(wallet, cid):
    """Only the last message, only when it has no answer, only when the user asks."""
    with db.read() as c:
        _own(c, wallet, cid)
    _check_ready(wallet)
    with db.tx() as c:
        conv = _own(c, wallet, cid)
        last = one(c, "select id,role,status from chat_messages where conversation_id=? order by id desc limit 1", cid)
        if _busy(conv) or not last or last["role"] != "user" or last["status"] == "done":
            raise ApiError(409, "There is nothing to retry in this conversation.", "stale")
        run = _start(c, wallet, conv, last["id"])
    return _run(wallet, cid, last["id"], *run)


def cancel(c, wallet, cid, p):
    conv = _own(c, wallet, cid)
    # Stop can overtake the message it stops. Recording the message as stopped makes the late request find its own key and end there.
    key = text(p, "request_id", 64, required=False)
    if key and not one(c, "select 1 x from chat_messages where conversation_id=? and request_key=?", cid, key):
        content = _safe_text(p, "content", MESSAGE_LIMIT)
        if one(c, "select count(*) n from chat_messages where conversation_id=?", cid)["n"] >= MAX_MESSAGES:
            raise ApiError(409, "This conversation is full. Start a new one to continue.", "full")
        c.execute("insert into chat_messages(conversation_id,role,content,status,request_key,created) values(?,'user',?,'cancelled',?,?)", (cid, content, key, db.now()))
        if not conv["title"]:
            c.execute("update conversations set title=? where id=?", (auto_title(content, 60), cid))
    if c.execute("update conversations set run_id='' where id=? and run_id!=''", (cid,)).rowcount:
        c.execute("update chat_messages set status='cancelled',error='' where conversation_id=? and status='pending'", (cid,))
    return view(c, wallet, cid)


# ---------------------------------------------------------------- memory: off by default, written only by the user

def memory(c, wallet, agent_id):
    _persona(c, agent_id)
    on = one(c, "select enabled from persona_memory where owner=? and agent_id=?", wallet, agent_id)
    return dict(agent=agent_id, enabled=bool(on and on["enabled"]), max_notes=MAX_NOTES,
                notes=many(c, "select id,content,updated from persona_notes where owner=? and agent_id=? order by id", wallet, agent_id))


def set_memory(c, wallet, agent_id, p):
    _persona(c, agent_id)
    if not isinstance(p.get("enabled"), bool):
        raise bad("Choose on or off.")
    c.execute("insert into persona_memory(owner,agent_id,enabled,updated) values(?,?,?,?) on conflict(owner,agent_id) do update set enabled=excluded.enabled,updated=excluded.updated",
              (wallet, agent_id, int(p["enabled"]), db.now()))
    return memory(c, wallet, agent_id)


def _note(p):
    value = _safe_text(p, "content", 300, minimum=3)
    if _ADDRESS.search(value):
        raise bad("Notes cannot hold wallet addresses. Remove it and try again.", "content")
    return " ".join(value.split())


def save_note(c, wallet, agent_id, p, note_id=None):
    state = memory(c, wallet, agent_id)
    content = _note(p)
    if note_id is not None:
        if not c.execute("update persona_notes set content=?,updated=? where id=? and owner=? and agent_id=?", (content, db.now(), note_id, wallet, agent_id)).rowcount:
            raise ApiError(404, "Note not found.")
    else:
        if not state["enabled"]:
            raise ApiError(409, "Turn on memory for this persona first.")
        if len(state["notes"]) >= MAX_NOTES:
            raise ApiError(409, f"You can save up to {MAX_NOTES} notes per persona. Delete one first.")
        c.execute("insert into persona_notes(owner,agent_id,content,created,updated) values(?,?,?,?,?)", (wallet, agent_id, content, db.now(), db.now()))
    return memory(c, wallet, agent_id)


def delete_note(c, wallet, agent_id, note_id):
    _persona(c, agent_id)
    if not c.execute("delete from persona_notes where id=? and owner=? and agent_id=?", (note_id, wallet, agent_id)).rowcount:
        raise ApiError(404, "Note not found.")
    return memory(c, wallet, agent_id)
