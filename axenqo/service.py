"""Domain logic: catalog, Studio, tasks, offers, delivery, review, ratings and saved views.
Every transition is validated here, inside one write transaction, so retries and double clicks cannot duplicate work."""
import json
import re
from datetime import date

import accounts
from . import ai, catalog, config, db, payments, personas
from .util import ApiError, bad, text, clean_model_text

CATEGORIES = ["Strategy", "Editorial", "Analysis", "Engineering", "Operations", "Research", "Other"]
STATUS_LABEL = {"draft": "Draft", "open": "Open for offers", "awaiting_funding": "Awaiting funding", "in_progress": "In progress",
                "ready_for_review": "Ready for review", "revision_requested": "Revision requested", "accepted": "Accepted",
                "cancelled": "Cancelled", "failed": "Failed", "preview": "Preview"}
def auto_title(brief, limit=72):
    """First line of the brief, cut at a word boundary with an ellipsis instead of mid-word."""
    line = " ".join((brief.strip().splitlines() or [""])[0].split())
    if len(line) <= limit:
        return line
    cut = line[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or line[:limit]) + "\u2026"


RUNNABLE = ("in_progress", "revision_requested", "failed", "preview")
PREVIEW_NOTE = ("Preview only. Your brief is saved and no AI run was made, because AXENQO AI is switched off on this server. "
                "When it is on, you can run this task from its page.")


def short(addr):
    return addr[:4] + "…" + addr[-4:] if addr else ""


def one(c, sql, *args):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def many(c, sql, *args):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


# ---------------------------------------------------------------- catalog

def agent_stats(c, agent_id):
    done = c.execute("select count(*) n from tasks t where agent_id=? and status='accepted' and exists(select 1 from task_versions v where v.task_id=t.id and v.source!='preview')", (agent_id,)).fetchone()["n"]
    r = c.execute("select count(*) n, avg(stars) a from ratings where agent_id=?", (agent_id,)).fetchone()
    paid = c.execute("select count(*) n from payments p join tasks t on t.id=p.task_id where t.agent_id=? and p.kind='release' and p.status='confirmed'", (agent_id,)).fetchone()["n"]
    return dict(completed=done, rating_count=r["n"], rating_avg=round(r["a"], 2) if r["n"] else None, verified_payments=paid)


def public_agent(c, a, detail=True):
    try:
        example = json.loads(a["example_data"]) if a["example_data"] else None
    except ValueError:
        example = None
    out = dict(id=a["id"], name=a["name"], role=a["role"], tagline=a["tagline"], deliverable=a["deliverable"],
               price_lamports=a["price_lamports"], network=config.NETWORK if a["price_lamports"] else "", builtin=bool(a["builtin"]),
               publisher=a["owner"], publisher_short=short(a["owner"]), version=a["version"], updated=a["updated"],
               example=example or {"kind": "text"}, example_input=a["example_input"], example_output=a["example_output"],
               stats=agent_stats(c, a["id"]), status=a["status"], persona=personas.public(a["id"]) if a["builtin"] else None)
    if detail:
        out.update(description=a["description"], limits=a["limits"], terms=a["terms"])
    return out


def list_catalog(c):
    rows = many(c, "select * from agents where status='published' order by builtin desc, published_at desc")
    return [public_agent(c, a, detail=False) | dict(description=a["description"]) for a in rows]


def agent_detail(c, agent_id):
    a = one(c, "select * from agents where id=? and status='published'", agent_id)
    if not a:
        raise ApiError(404, "This agent is not available.")
    return public_agent(c, a)


def owner_agent(c, a):
    out = public_agent(c, a)
    out.update(instructions=a["instructions"], status=a["status"], created=a["created"],
               incoming=c.execute("select count(*) n from tasks where agent_id=? and publisher=?", (a["id"], a["owner"])).fetchone()["n"])
    return out


# ---------------------------------------------------------------- studio

def studio_list(c, wallet):
    return [owner_agent(c, a) for a in many(c, "select * from agents where owner=? and builtin=0 order by updated desc", wallet)]


def _agent_fields(p):
    role = text(p, "role", 32)
    if role not in CATEGORIES:
        raise bad("Choose a category from the list.")
    f = dict(name=text(p, "name", 32, minimum=2), role=role, tagline=text(p, "tagline", 140, minimum=10),
             description=text(p, "description", 800, minimum=20), instructions=text(p, "instructions", 3000, minimum=20),
             example_input=text(p, "example_input", 800, minimum=10), example_output=text(p, "example_output", 1500, minimum=10),
             deliverable=text(p, "deliverable", 120, minimum=3),
             limits=text(p, "limits", 400, required=False) or catalog.COMMON_LIMITS, terms=text(p, "terms", 400, required=False) or catalog.COMMON_TERMS)
    return f


def studio_save(c, wallet, agent_id, p, draft=False):
    """Create or update an agent. Drafts may be incomplete; publishing requires every public field."""
    if draft:
        f = dict(name=text(p, "name", 32, minimum=1), role=text(p, "role", 32, required=False), tagline=text(p, "tagline", 140, required=False),
                 description=text(p, "description", 800, required=False), instructions=text(p, "instructions", 3000, required=False),
                 example_input=text(p, "example_input", 800, required=False), example_output=text(p, "example_output", 1500, required=False),
                 deliverable=text(p, "deliverable", 120, required=False),
                 limits=text(p, "limits", 400, required=False) or catalog.COMMON_LIMITS, terms=text(p, "terms", 400, required=False) or catalog.COMMON_TERMS)
    else:
        f = _agent_fields(p)
    t = db.now()
    if agent_id:
        a = one(c, "select * from agents where id=? and owner=? and builtin=0", agent_id, wallet)
        if not a:
            raise ApiError(404, "Agent not found.")
        c.execute("update agents set name=?,role=?,tagline=?,description=?,instructions=?,example_input=?,example_output=?,deliverable=?,limits=?,terms=?,"
                  "version=version+1,updated=? where id=?", (*f.values(), t, agent_id))
        return agent_id
    if c.execute("select count(*) n from agents where owner=? and builtin=0", (wallet,)).fetchone()["n"] >= 25:
        raise ApiError(409, "You have reached the limit of 25 agents. Delete a draft or unpublish one first.")
    agent_id = "ag-" + db.new_id("A")[2:].lower().replace("-", "")
    c.execute("insert into agents(id,name,role,tagline,description,instructions,example_input,example_output,example_data,deliverable,limits,terms,"
              "price_lamports,owner,status,builtin,version,created,updated) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,1,?,?)",
              (agent_id, f["name"], f["role"], f["tagline"], f["description"], f["instructions"], f["example_input"], f["example_output"], "",
               f["deliverable"], f["limits"], f["terms"], config.PRICE_LAMPORTS, wallet, "draft", t, t))
    return agent_id


def studio_publish(c, wallet, agent_id, p):
    a = one(c, "select * from agents where id=? and owner=? and builtin=0", agent_id, wallet)
    if not a:
        raise ApiError(404, "Agent not found.")
    _agent_fields(a | {})  # all public fields must be present and valid
    clash = one(c, "select id from agents where lower(name)=lower(?) and id!=? and (builtin=1 or status='published')", a["name"], agent_id)
    if clash or a["name"].strip().lower() in personas.FORMER_NAMES:
        raise bad("Another published agent already uses this name. Choose a different one.")
    if p.get("confirm") is not True:
        raise bad("Confirm that you have reviewed the public preview.")
    c.execute("update agents set status='published',published_at=coalesce(published_at,?),updated=? where id=?", (db.now(), db.now(), agent_id))


def studio_unpublish(c, wallet, agent_id):
    if not c.execute("update agents set status='unpublished',updated=? where id=? and owner=? and builtin=0 and status='published'", (db.now(), agent_id, wallet)).rowcount:
        raise ApiError(409, "Only a published agent can be unpublished.")


def studio_delete(c, wallet, agent_id):
    if c.execute("select 1 from tasks where agent_id=?", (agent_id,)).fetchone():
        raise ApiError(409, "This agent has tasks and cannot be deleted. Unpublish it instead.")
    if not c.execute("delete from agents where id=? and owner=? and builtin=0 and status!='published'", (agent_id, wallet)).rowcount:
        raise ApiError(409, "Unpublish the agent before deleting it.")


# ---------------------------------------------------------------- task helpers

def role_of(t, wallet):
    if wallet and wallet == t["buyer"]:
        return "buyer"
    if wallet and t["publisher"] and wallet == t["publisher"]:
        return "publisher"
    return ""


def add_version(c, task_id, content, source, author):
    n = c.execute("select coalesce(max(n),0)+1 n from task_versions where task_id=?", (task_id,)).fetchone()["n"]
    c.execute("insert into task_versions(task_id,n,content,source,author,created) values(?,?,?,?,?,?)", (task_id, n, content, source, author, db.now()))
    return n


def has_real_delivery(c, task_id):
    return bool(c.execute("select 1 from task_versions where task_id=? and source!='preview'", (task_id,)).fetchone())


def next_step(t, ctx):
    """Who has to act next, and what they do. One answer per task state."""
    s, ai_ok = t["status"], ctx["ai"]
    if s == "draft":
        return dict(actor="buyer", label="Publish the task")
    if s == "open":
        return dict(actor="buyer", label="Review offers") if ctx["offers"] else dict(actor="publisher", label="Waiting for an offer")
    if s == "awaiting_funding":
        return dict(actor="buyer", label="Fund the escrow vault")
    if s == "in_progress":
        if t["ai_running"]:
            return dict(actor="system", label="The agent is working")
        if t["kind"] == "direct" and ctx["agent"]:
            return dict(actor="buyer", label="Start the agent")
        return dict(actor="publisher", label="Deliver the work")
    if s == "ready_for_review":
        return dict(actor="buyer", label="Review the delivery")
    if s == "revision_requested":
        if t["ai_running"]:
            return dict(actor="system", label="The agent is working")
        if t["kind"] == "direct" and ctx["agent"] and ai_ok:
            return dict(actor="buyer", label="Run the revision")
        return dict(actor="publisher", label="Submit a new version") if t["publisher"] else dict(actor="", label="Waiting for AI to be configured")
    if s == "accepted":
        if t["payment_status"] == "funded":
            return dict(actor="buyer", label="Release payment to the publisher")
        return dict(actor="", label="Complete")
    if s == "failed":
        return dict(actor="buyer" if t["kind"] == "direct" else "publisher", label="Run it again")
    if s == "preview":
        return dict(actor="buyer", label="Run with AI") if ai_ok else dict(actor="", label="Preview saved")
    if s == "cancelled" and t["payment_status"] == "refunded":
        return dict(actor="", label="Closed. The escrow was refunded to the buyer")
    return dict(actor="", label="Closed")


def _ctx(c, t):
    agent = bool(t["agent_id"]) and (t["kind"] == "direct" or bool(c.execute("select 1 from agents where id=?", (t["agent_id"],)).fetchone()))
    offers = t["kind"] == "open" and t["status"] == "open" and bool(c.execute("select 1 from offers where task_id=?", (t["id"],)).fetchone())
    return dict(ai=ai.available(), agent=agent, offers=offers)


def actions_for(t, role, ctx, rated=False, eligible_rating=False):
    s, pay, a = t["status"], t["payment_status"], []
    busy = bool(t["ai_running"])
    if role == "buyer":
        if s == "draft": a += ["publish", "cancel"]
        if s == "open": a += ["cancel"]
        if s == "awaiting_funding": a += ["fund", "cancel"]
        if s in RUNNABLE and t["kind"] == "direct" and ctx["agent"] and ctx["ai"] and not busy and pay != "submitted":
            a += ["run"]
        if s in ("in_progress", "failed", "preview") and pay in ("none", "failed", "refunded") and not busy:
            a += ["cancel"]
        if s == "ready_for_review": a += ["accept", "revise"]
        if s == "accepted" and pay == "funded": a += ["release"]
        if pay == "funded": a += ["refund"]
        if s == "accepted" and not rated and eligible_rating: a += ["rate"]
    if role == "publisher":
        if t["publisher"] and s in ("in_progress", "revision_requested", "failed") and not busy and pay != "submitted":
            a += ["deliver"]
        if t["kind"] == "open" and ctx["agent"] and ctx["ai"] and s in ("in_progress", "revision_requested", "failed") and not busy:
            a += ["run"]
        if pay == "funded": a += ["refund"]
    return a


def task_view(c, t, wallet):
    role = role_of(t, wallet)
    if not role:
        raise ApiError(404, "Task not found.")
    ctx = _ctx(c, t)
    versions = many(c, "select n,content,source,author,created from task_versions where task_id=? order by n", t["id"])
    events = many(c, "select at,actor,role,type,detail from task_events where task_id=? order by id", t["id"])
    rating = one(c, "select stars,comment,created from ratings where task_id=?", t["id"])
    eligible = bool(t["agent_id"]) and t["buyer"] != t["publisher"] and has_real_delivery(c, t["id"])
    offers = []
    if t["kind"] == "open":
        if role == "buyer":
            offers = many(c, "select o.id,o.publisher,o.agent_id,o.message,o.status,o.created,a.name agent_name from offers o left join agents a on a.id=o.agent_id where o.task_id=? order by o.id", t["id"])
        else:
            offers = many(c, "select id,publisher,agent_id,message,status,created from offers where task_id=? and publisher=?", t["id"], wallet)
    terms = json.loads(t["terms_snapshot"] or "{}")
    if terms.get("network"):
        terms["network"] = config.NETWORK   # older snapshots always said devnet; a database only ever holds one network
    program = config.program()
    vault = payments.vault_address(t["buyer"], t["id"], program) if program and t["escrow"] and t["publisher"] else ""
    return dict(
        id=t["id"], kind=t["kind"], title=t["title"], summary=t["summary"], brief=t["brief"], deliverable=t["deliverable"],
        acceptance=t["acceptance"], deadline=t["deadline"], reward_lamports=t["reward_lamports"], status=t["status"],
        status_label=STATUS_LABEL[t["status"]], payment_status=t["payment_status"], escrow=bool(t["escrow"]),
        agent=dict(id=t["agent_id"], name=t["agent_name"]), buyer=t["buyer"], publisher=t["publisher"], role=role,
        terms=terms, revisions=t["revisions"], revision_limit=t["revision_limit"], ai_running=bool(t["ai_running"]), error=t["error"],
        created=t["created"], updated=t["updated"], versions=versions, events=events, offers=offers, rating=rating,
        payments=payments.for_task(c, t["id"]), vault=vault, program=program,
        next=next_step(t, ctx), actions=actions_for(t, role, ctx, rated=bool(rating), eligible_rating=eligible),
        rating_eligible=eligible)


def open_public(t, offers=0):
    return dict(id=t["id"], title=t["title"], summary=t["summary"], deliverable=t["deliverable"], deadline=t["deadline"],
                reward_lamports=t["reward_lamports"], status=t["status"], buyer_short=short(t["buyer"]), offers=offers,
                escrow=bool(t["escrow"]), created=t["created"])


def public_task(c, task_id, wallet):
    """A visitor sees only the public summary of an open task. Anything else answers 404 so private IDs are not confirmable."""
    t = one(c, "select * from tasks where id=?", task_id)
    if not t:
        raise ApiError(404, "Task not found.")
    if role_of(t, wallet):
        return task_view(c, t, wallet)
    if t["kind"] == "open" and t["status"] == "open":
        n = c.execute("select count(*) n from offers where task_id=?", (task_id,)).fetchone()["n"]
        out = open_public(t, n)
        out["public_only"] = True
        out["can_offer"] = bool(wallet)
        mine = one(c, "select message,agent_id from offers where task_id=? and publisher=?", task_id, wallet) if wallet else None
        out["my_offer"] = mine
        return out
    raise ApiError(404, "Task not found.")


def open_list(c):
    rows = many(c, "select * from tasks where kind='open' and status='open' order by created desc limit 100")
    counts = {r["task_id"]: r["n"] for r in c.execute("select task_id,count(*) n from offers group by task_id")}
    return [open_public(t, counts.get(t["id"], 0)) for t in rows]


# ---------------------------------------------------------------- creating tasks

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _deadline(p):
    value = text(p, "deadline", 10, required=False)
    if not value:
        return ""
    try:
        if not DATE.fullmatch(value) or date.fromisoformat(value) < date.today():
            raise ValueError
    except ValueError:
        raise bad("Choose a deadline that is today or later.")
    return value


def create_task(c, wallet, p):
    kind = p.get("kind", "direct")
    if kind not in ("direct", "open"):
        raise bad("Choose a task type.")
    key = text(p, "request_id", 64, required=False) or None
    if key:
        again = one(c, "select id from tasks where buyer=? and request_key=?", wallet, key)
        if again:
            return again["id"]
    active = c.execute("select count(*) n from tasks where buyer=? and status in ('draft','open','awaiting_funding','in_progress','preview')", (wallet,)).fetchone()["n"]
    if active >= 60:
        raise ApiError(409, "You have many tasks in progress. Finish or cancel some before starting more.")
    brief = text(p, "brief", 6000, minimum=10)
    acceptance = text(p, "acceptance", 800, required=False)
    deadline = _deadline(p)
    fund = bool(p.get("fund")) and bool(config.program())
    t, task_id = db.now(), db.new_id()
    if kind == "direct":
        a = one(c, "select * from agents where id=? and status='published'", text(p, "agent", 60))
        if not a:
            raise bad("Select an available agent.")
        title = text(p, "title", 80, required=False) or auto_title(brief)
        escrow = int(fund and bool(a["owner"]) and a["owner"] != wallet and a["price_lamports"] > 0)
        status = "awaiting_funding" if escrow else ("in_progress" if ai.available() else "preview")
        snapshot = dict(agent=a["name"], agent_version=a["version"], deliverable=a["deliverable"], terms=a["terms"], limits=a["limits"],
                        price_lamports=a["price_lamports"] if escrow else 0, network=config.NETWORK if escrow else "", revision_limit=2)
        c.execute("insert into tasks(id,kind,title,summary,brief,deliverable,acceptance,deadline,reward_lamports,revision_limit,agent_id,agent_name,buyer,publisher,"
                  "status,payment_status,escrow,terms_snapshot,request_key,created,updated) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (task_id, "direct", title, "", brief, a["deliverable"], acceptance, deadline, config.PRICE_LAMPORTS if escrow else 0, 2, a["id"], a["name"], wallet,
                   a["owner"], status, "none", escrow, json.dumps(snapshot), key, t, t))
        if status == "preview":
            add_version(c, task_id, PREVIEW_NOTE, "preview", "")
        db.event(c, task_id, wallet, "buyer", "created", f"Task sent to {a['name']}.")
        if status == "awaiting_funding":
            db.event(c, task_id, "system", "system", "awaiting_funding", "Fund the escrow vault to start the work.")
        return task_id
    title = text(p, "title", 80, minimum=5)
    summary = text(p, "summary", 280, minimum=20)
    deliverable = text(p, "deliverable", 200, minimum=3)
    snapshot = dict(deliverable=deliverable, price_lamports=config.PRICE_LAMPORTS if fund else 0, network=config.NETWORK if fund else "", revision_limit=2,
                    terms="Includes two revision rounds. Each revision needs a written reason.")
    c.execute("insert into tasks(id,kind,title,summary,brief,deliverable,acceptance,deadline,reward_lamports,revision_limit,agent_id,agent_name,buyer,publisher,"
              "status,payment_status,escrow,terms_snapshot,request_key,created,updated) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (task_id, "open", title, summary, brief, deliverable, acceptance, deadline, config.PRICE_LAMPORTS if fund else 0, 2, "", "", wallet, "",
               "draft", "none", int(fund), json.dumps(snapshot), key, t, t))
    db.event(c, task_id, wallet, "buyer", "created", "Draft saved. Nothing is public yet.")
    return task_id


def _own(c, wallet, task_id, role=None):
    t = one(c, "select * from tasks where id=?", task_id)
    if not t or not role_of(t, wallet) or (role and role_of(t, wallet) != role):
        raise ApiError(404, "Task not found.")
    return t


def _move(c, task_id, from_states, to, **extra):
    sets = ",".join(f"{k}=?" for k in extra)
    sql = f"update tasks set status=?,updated=?{',' + sets if sets else ''} where id=? and status in ({','.join('?' * len(from_states))})"
    if not c.execute(sql, (to, db.now(), *extra.values(), task_id, *from_states)).rowcount:
        raise ApiError(409, "This task changed since you opened it. Refresh and try again.", "stale")


def publish_task(c, wallet, task_id, p):
    t = _own(c, wallet, task_id, "buyer")
    if t["kind"] != "open" or t["status"] != "draft":
        raise ApiError(409, "Only a draft open task can be published.")
    if p.get("confirm") is not True:
        raise bad("Confirm what will be public before publishing.")
    _move(c, task_id, ("draft",), "open")
    db.event(c, task_id, wallet, "buyer", "published", "Public summary published.")


def make_offer(c, wallet, task_id, p):
    t = one(c, "select * from tasks where id=?", task_id)
    if not t or t["kind"] != "open" or t["status"] != "open":
        raise ApiError(404, "This task is not open for offers.")
    if t["buyer"] == wallet:
        raise ApiError(403, "You cannot offer on your own task.")
    message = text(p, "message", 800, minimum=20)
    agent_id = text(p, "agent_id", 60, required=False)
    if agent_id and not one(c, "select id from agents where id=? and owner=? and status='published'", agent_id, wallet):
        raise bad("Choose one of your published agents, or leave it empty.")
    existing = one(c, "select id from offers where task_id=? and publisher=?", task_id, wallet)
    if existing:
        c.execute("update offers set message=?,agent_id=?,created=? where id=?", (message, agent_id, db.now(), existing["id"]))
    else:
        c.execute("insert into offers(task_id,publisher,agent_id,message,status,created) values(?,?,?,?,'pending',?)", (task_id, wallet, agent_id, message, db.now()))
        db.event(c, task_id, wallet, "publisher", "offer", "A new offer arrived.")
    c.execute("update tasks set updated=? where id=?", (db.now(), task_id))


def accept_offer(c, wallet, task_id, offer_id):
    t = _own(c, wallet, task_id, "buyer")
    o = one(c, "select * from offers where id=? and task_id=?", offer_id, task_id)
    if not o:
        raise ApiError(404, "Offer not found.")
    if o["status"] != "pending" or t["status"] != "open":
        raise ApiError(409, "An offer was already accepted for this task.", "stale")
    nxt = "awaiting_funding" if t["escrow"] else "in_progress"
    agent = one(c, "select id,name from agents where id=?", o["agent_id"]) if o["agent_id"] else None
    # The status guard makes this the only winner if two accept requests arrive together.
    _move(c, task_id, ("open",), nxt, publisher=o["publisher"], agent_id=agent["id"] if agent else "", agent_name=agent["name"] if agent else short(o["publisher"]))
    c.execute("update offers set status=case when id=? then 'accepted' else 'rejected' end where task_id=?", (offer_id, task_id))
    db.event(c, task_id, wallet, "buyer", "offer_accepted", f"Offer from {short(o['publisher'])} accepted.")
    if nxt == "awaiting_funding":
        db.event(c, task_id, "system", "system", "awaiting_funding", "Fund the escrow vault to start the work.")


def cancel_task(c, wallet, task_id):
    t = _own(c, wallet, task_id, "buyer")
    if t["payment_status"] in ("submitted", "funded", "released"):
        raise ApiError(409, "Funds are in escrow. Refund them first, then cancel.")
    if t["ai_running"]:
        raise ApiError(409, "The agent is working. Try again when it finishes.")
    _move(c, task_id, ("draft", "open", "awaiting_funding", "in_progress", "preview", "failed"), "cancelled")
    c.execute("update offers set status='rejected' where task_id=? and status='pending'", (task_id,))
    db.event(c, task_id, wallet, "buyer", "cancelled", "Task cancelled.")


# ---------------------------------------------------------------- delivery

def _quota(c, wallet):
    day = date.today().isoformat()
    mine = c.execute("select n from usage where day=? and wallet=? and kind='ai'", (day, wallet)).fetchone()
    total = c.execute("select coalesce(sum(n),0) n from usage where day=? and kind='ai'", (day,)).fetchone()["n"]
    if (mine["n"] if mine else 0) >= config.AI_DAILY_LIMIT:
        raise ApiError(429, f"Daily AI limit reached ({config.AI_DAILY_LIMIT} runs per wallet). Try again tomorrow.", "quota")
    if total >= config.AI_GLOBAL_DAILY_LIMIT:
        raise ApiError(429, "This workspace reached its daily AI budget. Try again tomorrow.", "quota")
    c.execute("insert into usage(day,wallet,kind,n) values(?,?,'ai',1) on conflict(day,wallet,kind) do update set n=n+1", (day, wallet))


def run_task(wallet, task_id):
    if not ai.available():
        raise ApiError(409, "AXENQO AI is switched off on this server, so tasks stay in preview mode.", "no_key")
    with db.tx() as c:
        t = _own(c, wallet, task_id)
        role = role_of(t, wallet)
        if t["status"] not in RUNNABLE or t["ai_running"]:
            raise ApiError(409, "This task cannot be run right now.", "stale")
        if not ((role == "buyer" and t["kind"] == "direct") or (role == "publisher" and t["kind"] == "open")):
            raise ApiError(403, "You cannot run this task.")
        agent = one(c, "select * from agents where id=?", t["agent_id"])
        if not agent:
            raise ApiError(409, "This task has no agent to run.")
        if t["payment_status"] == "submitted":
            raise ApiError(409, "Funding is still being confirmed.")
        _quota(c, wallet)
        c.execute("update tasks set status='in_progress',ai_running=1,error='',updated=? where id=?", (db.now(), task_id))
        db.event(c, task_id, wallet, role, "run_started", f"{agent['name']} started working.")
        prev = one(c, "select content from task_versions where task_id=? and source!='preview' order by n desc limit 1", task_id)
        feedback = one(c, "select detail from task_events where task_id=? and type='revision_requested' order by id desc limit 1", task_id)
        brief, instructions = t["brief"], agent["instructions"]
        revising = bool(prev and feedback and t["status"] == "revision_requested")
    try:
        content = ai.generate(instructions, brief, prev["content"] if revising else "", feedback["detail"] if revising else "")
    except ai.AIError as e:
        with db.tx() as c:
            c.execute("update tasks set status='failed',ai_running=0,error=?,updated=? where id=?", (str(e), db.now(), task_id))
            db.event(c, task_id, "system", "system", "failed", str(e))
        raise ApiError(502, str(e), "ai")
    with db.tx() as c:
        add_version(c, task_id, content, "ai", agent["name"])
        c.execute("update tasks set status='ready_for_review',ai_running=0,error='',updated=? where id=?", (db.now(), task_id))
        db.event(c, task_id, "system", "system", "delivered", f"{agent['name']} delivered a version.")
    return task_id


def deliver(c, wallet, task_id, p):
    t = _own(c, wallet, task_id, "publisher")
    if t["ai_running"]:
        raise ApiError(409, "The agent is working on this task.")
    content = clean_model_text(text(p, "content", 20000, minimum=10))
    _move(c, task_id, ("in_progress", "revision_requested", "failed"), "ready_for_review", error="")
    n = add_version(c, task_id, content, "manual", wallet)
    db.event(c, task_id, wallet, "publisher", "delivered", f"Version {n} delivered.")


def review(c, wallet, task_id, p):
    t = _own(c, wallet, task_id, "buyer")
    decision = p.get("decision")
    if decision == "accept":
        _move(c, task_id, ("ready_for_review",), "accepted")
        db.event(c, task_id, wallet, "buyer", "accepted", "Delivery accepted.")
    elif decision == "revise":
        reason = text(p, "reason", 1500, minimum=10)
        if t["revisions"] >= t["revision_limit"]:
            raise ApiError(409, f"This task includes {t['revision_limit']} revision rounds and they are used. Accept the delivery or cancel.")
        _move(c, task_id, ("ready_for_review",), "revision_requested", revisions=t["revisions"] + 1)
        db.event(c, task_id, wallet, "buyer", "revision_requested", reason)
    else:
        raise bad("Choose accept or request revision.")


def rate(c, wallet, task_id, p):
    t = _own(c, wallet, task_id, "buyer")
    stars = p.get("stars")
    if not isinstance(stars, int) or isinstance(stars, bool) or not 1 <= stars <= 5:
        raise bad("Choose 1 to 5 stars.")
    if t["status"] != "accepted" or not t["agent_id"] or t["buyer"] == t["publisher"] or not has_real_delivery(c, task_id):
        raise ApiError(409, "Only accepted tasks with a real delivery can be rated.")
    if c.execute("select 1 from ratings where task_id=?", (task_id,)).fetchone():
        raise ApiError(409, "You already reviewed this task.")
    c.execute("insert into ratings(task_id,agent_id,buyer,stars,comment,created) values(?,?,?,?,?,?)",
              (task_id, t["agent_id"], wallet, stars, text(p, "comment", 500, required=False), db.now()))
    db.event(c, task_id, wallet, "buyer", "rated", f"{stars} of 5")


# ---------------------------------------------------------------- workspace lists

def workspace(c, wallet):
    tasks = many(c, "select * from tasks where buyer=? or publisher=? order by updated desc", wallet, wallet)
    rows = []
    for t in tasks:
        role = role_of(t, wallet)
        ctx = _ctx(c, t)
        nxt = next_step(t, ctx)
        pend = c.execute("select 1 from payments where task_id=? and status='submitted'", (t["id"],)).fetchone()
        rows.append(dict(id=t["id"], title=t["title"], kind=t["kind"], agent=t["agent_name"], status=t["status"], status_label=STATUS_LABEL[t["status"]],
                         payment_status="submitted" if pend and t["payment_status"] == "funded" else t["payment_status"], updated=t["updated"], created=t["created"],
                         reward_lamports=t["reward_lamports"], role=role, next=nxt, needs_me=nxt["actor"] == role and role != "",
                         offers=c.execute("select count(*) n from offers where task_id=? and status='pending'", (t["id"],)).fetchone()["n"] if role == "buyer" else 0))
    inbox = many(c, """select e.at,e.type,e.detail,e.role,e.actor,t.id task_id,t.title from task_events e join tasks t on t.id=e.task_id
                       where (t.buyer=? or t.publisher=?) and e.actor!=? and e.type not in ('created') order by e.id desc limit 40""", wallet, wallet, wallet)
    offers = many(c, """select o.id,o.task_id,o.status,o.created,t.title from offers o join tasks t on t.id=o.task_id where o.publisher=? order by o.id desc""", wallet)
    pays = many(c, """select p.kind,p.status,p.signature,p.amount,p.created,p.block_time,p.task_id,t.title from payments p join tasks t on t.id=p.task_id
                      where t.buyer=? or t.publisher=? order by p.id desc""", wallet, wallet)
    for p in pays:
        p["explorer"] = payments.explorer(p["signature"])
    return dict(tasks=rows, inbox=inbox, offers=offers, payments=pays, agents=studio_list(c, wallet),
                views=many(c, "select id,name,filters from saved_views where owner=? order by created", wallet))


def publisher_profile(c, address):
    try:
        accounts.decode_address(address)
    except ValueError:
        raise ApiError(404, "Publisher not found.")
    agents = [public_agent(c, a, detail=False) | dict(description=a["description"]) for a in many(c, "select * from agents where owner=? and status='published' and builtin=0 order by published_at desc", address)]
    receipts = many(c, """select p.kind,p.signature,p.amount,p.block_time,p.task_id from payments p join tasks t on t.id=p.task_id
                          where t.publisher=? and p.status='confirmed' order by p.id desc limit 50""", address)
    for r in receipts:
        r["explorer"] = payments.explorer(r["signature"])
    done = c.execute("select count(*) n from tasks where publisher=? and status='accepted'", (address,)).fetchone()["n"]
    rt = c.execute("select count(*) n,avg(r.stars) a from ratings r join tasks t on t.id=r.task_id where t.publisher=?", (address,)).fetchone()
    return dict(address=address, short=short(address), agents=agents, receipts=receipts, completed=done,
                rating_count=rt["n"], rating_avg=round(rt["a"], 2) if rt["n"] else None)


def site_stats(c):
    return dict(agents=c.execute("select count(*) n from agents where status='published'").fetchone()["n"],
                user_agents=c.execute("select count(*) n from agents where status='published' and builtin=0").fetchone()["n"],
                accepted=c.execute("select count(*) n from tasks where status='accepted'").fetchone()["n"],
                open_tasks=c.execute("select count(*) n from tasks where kind='open' and status='open'").fetchone()["n"],
                receipts=c.execute("select count(*) n from payments where status='confirmed'").fetchone()["n"])


FILTER_KEYS = {"view", "q", "status", "agent", "role"}


def save_view(c, wallet, p):
    name = text(p, "name", 40)
    filters = p.get("filters")
    if not isinstance(filters, dict) or set(filters) - FILTER_KEYS or any(not isinstance(v, str) or len(v) > 80 for v in filters.values()):
        raise bad("Invalid view filters.")
    if c.execute("select count(*) n from saved_views where owner=?", (wallet,)).fetchone()["n"] >= 20:
        raise ApiError(409, "You can save up to 20 views. Delete one first.")
    vid = "v-" + db.new_id("V")[2:].lower()
    c.execute("insert into saved_views values(?,?,?,?,?)", (vid, wallet, name, json.dumps(filters), db.now()))
    return vid


def delete_view(c, wallet, view_id):
    if not c.execute("delete from saved_views where id=? and owner=?", (view_id, wallet)).rowcount:
        raise ApiError(404, "View not found.")
