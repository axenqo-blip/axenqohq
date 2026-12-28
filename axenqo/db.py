"""SQLite access, schema and migrations. Each state change runs inside BEGIN IMMEDIATE so concurrent requests serialize."""
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager, closing

from . import config, catalog

SCHEMA_VERSION = 3   # 3 adds the persona chat tables; nothing existing changes
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

SCHEMA = """
create table if not exists meta(key text primary key, value text not null);
create table if not exists challenges(token text primary key, address text, expires integer);
create table if not exists sessions(token text primary key, address text, expires integer);
create table if not exists agents(
  id text primary key, name text not null, role text not null default '', tagline text not null default '',
  description text not null default '', instructions text not null default '',
  example_input text not null default '', example_output text not null default '', example_data text not null default '',
  deliverable text not null default '', limits text not null default '', terms text not null default '',
  price_lamports integer not null default 0, owner text not null default '',
  status text not null default 'draft' check(status in ('draft','published','unpublished')),
  builtin integer not null default 0, version integer not null default 1,
  created integer not null default 0, updated integer not null default 0, published_at integer);
create index if not exists agents_owner on agents(owner);
create table if not exists tasks(
  id text primary key, kind text not null default 'direct' check(kind in ('direct','open')),
  title text not null default '', summary text not null default '', brief text not null default '',
  deliverable text not null default '', acceptance text not null default '', deadline text not null default '',
  reward_lamports integer not null default 0, revision_limit integer not null default 2,
  agent_id text not null default '', agent_name text not null default '',
  buyer text not null default '', publisher text not null default '',
  status text not null check(status in ('draft','open','awaiting_funding','in_progress','ready_for_review','revision_requested','accepted','cancelled','failed','preview')),
  payment_status text not null default 'none' check(payment_status in ('none','submitted','funded','released','refunded','failed')),
  escrow integer not null default 0, terms_snapshot text not null default '{}',
  revisions integer not null default 0, ai_running integer not null default 0, error text not null default '',
  request_key text, created integer not null, updated integer not null);
create unique index if not exists tasks_request on tasks(buyer,request_key) where request_key is not null;
create index if not exists tasks_buyer on tasks(buyer);
create index if not exists tasks_publisher on tasks(publisher);
create index if not exists tasks_status on tasks(status);
create table if not exists offers(
  id integer primary key autoincrement, task_id text not null references tasks(id), publisher text not null,
  agent_id text not null default '', message text not null,
  status text not null default 'pending' check(status in ('pending','accepted','rejected')),
  created integer not null, unique(task_id,publisher));
create table if not exists task_events(
  id integer primary key autoincrement, task_id text not null references tasks(id), at integer not null,
  actor text not null default '', role text not null default '', type text not null, detail text not null default '');
create index if not exists events_task on task_events(task_id);
create table if not exists task_versions(
  id integer primary key autoincrement, task_id text not null references tasks(id), n integer not null,
  content text not null, source text not null, author text not null default '', created integer not null,
  unique(task_id,n));
create table if not exists payments(
  id integer primary key autoincrement, task_id text not null references tasks(id), kind text not null check(kind in ('fund','release','refund')),
  signer text not null, signature text not null unique, status text not null check(status in ('submitted','confirmed','failed')),
  vault text not null default '', amount integer not null default 0, slot integer, block_time integer,
  detail text not null default '', created integer not null, updated integer not null);
create index if not exists payments_task on payments(task_id);
create table if not exists ratings(
  task_id text primary key references tasks(id), agent_id text not null, buyer text not null,
  stars integer not null check(stars between 1 and 5), comment text not null default '', created integer not null);
create table if not exists saved_views(
  id text primary key, owner text not null, name text not null, filters text not null, created integer not null);
create table if not exists usage(day text not null, wallet text not null, kind text not null, n integer not null default 0, primary key(day,wallet,kind));
create table if not exists conversations(
  id text primary key, owner text not null, agent_id text not null, title text not null default '',
  run_id text not null default '', run_started integer not null default 0, created integer not null, updated integer not null);
create index if not exists conversations_owner on conversations(owner,updated);
create table if not exists chat_messages(
  id integer primary key autoincrement, conversation_id text not null references conversations(id),
  role text not null check(role in ('user','assistant')), content text not null,
  status text not null check(status in ('pending','done','failed','cancelled')), error text not null default '',
  truncated integer not null default 0, request_key text, created integer not null);
create unique index if not exists chat_request on chat_messages(conversation_id,request_key) where request_key is not null;
create index if not exists chat_conversation on chat_messages(conversation_id);
create table if not exists persona_memory(owner text not null, agent_id text not null, enabled integer not null default 0, updated integer not null, primary key(owner,agent_id));
create table if not exists persona_notes(
  id integer primary key autoincrement, owner text not null, agent_id text not null, content text not null, created integer not null, updated integer not null);
create index if not exists persona_notes_owner on persona_notes(owner,agent_id);
"""


def now() -> int:
    return int(time.time())


def new_id(prefix: str = "AXQ") -> str:
    return prefix + "-" + "".join(secrets.choice(CROCKFORD) for _ in range(8))


def _connect():
    conn = sqlite3.connect(config.db_path(), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    conn.execute("pragma busy_timeout=15000")
    return conn


@contextmanager
def tx():
    """Write transaction: takes the write lock up front so check-then-update sequences cannot interleave."""
    with closing(_connect()) as conn:
        conn.execute("begin immediate")
        try:
            yield conn
        except BaseException:
            conn.execute("rollback")
            raise
        else:
            conn.execute("commit")


@contextmanager
def read():
    with closing(_connect()) as conn:
        yield conn


def script(conn, sql):
    """executescript() would implicitly commit; run statements one by one to stay inside the transaction."""
    for statement in sql.split(";\n"):
        if statement.strip():
            conn.execute(statement)


def _tables(conn):
    return {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}


def backup_before_migration(path):
    """Consistent copy using SQLite's online backup API. Stored under backups/ and never inside a release archive."""
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"workspace-pre-v{SCHEMA_VERSION}-{time.strftime('%Y%m%d-%H%M%S')}.sqlite"
    with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target


def init():
    path = config.db_path()
    existed = path.exists() and path.stat().st_size > 0
    if existed:
        with closing(sqlite3.connect(path)) as probe:
            version = probe.execute("pragma user_version").fetchone()[0]
        if version < SCHEMA_VERSION:
            backup_before_migration(path)
    with tx() as conn:
        version = conn.execute("pragma user_version").fetchone()[0]
        tables = _tables(conn)
        if version < 2 and "agents" in tables and "tagline" not in {r[1] for r in conn.execute("pragma table_info(agents)")}:
            _migrate_v1(conn)
        else:
            script(conn, SCHEMA)
        lock_network(conn)
        catalog.seed(conn, now())
        # An AI run that was in flight when the process stopped can never finish: surface it as failed, not stuck.
        for row in conn.execute("select id from tasks where ai_running=1").fetchall():
            conn.execute("update tasks set ai_running=0,status='failed',error='The server restarted while this task was running. Run it again.',updated=? where id=?", (now(), row["id"]))
            event(conn, row["id"], "system", "system", "failed", "Interrupted by a server restart.")
        # The same for a persona reply: nothing is sent again, the user decides whether to retry.
        conn.execute("update chat_messages set status='failed',error='The reply was interrupted. Try again.' where status='pending'")
        conn.execute("update conversations set run_id='' where run_id!=''")
        # A refund closes the job. Tasks refunded before that rule existed are closed the same way, once.
        for row in conn.execute("select id from tasks where payment_status='refunded' and ai_running=0 and status in ('awaiting_funding','in_progress','revision_requested','ready_for_review','failed')").fetchall():
            conn.execute("update tasks set status='cancelled',updated=? where id=?", (now(), row["id"]))
            event(conn, row["id"], "system", "system", "task_cancelled", "Closed because the escrow was refunded to the buyer.")
        conn.execute(f"pragma user_version={SCHEMA_VERSION}")


def lock_network(conn):
    """Bind this database to one network (and, on mainnet, one program). A file from another network is refused, never reused."""
    def stored(key):
        row = conn.execute("select value from meta where key=?", (key,)).fetchone()
        return row[0] if row else None
    def bind(key, value):
        have = stored(key)
        if have is None:
            conn.execute("insert into meta(key,value) values(?,?)", (key, value))
        elif have != value:
            raise RuntimeError(f"This database is bound to {key} '{have}', but the server is configured for '{value}'. Refusing to start.")
    bind("network", config.NETWORK)
    bind("genesis", config.GENESIS_HASH[config.NETWORK])
    if config.MAINNET:
        bind("program", config.program())


def _migrate_v1(conn):
    """Old schema: agents(id,name,role,brief,owner,example) and jobs(id,agent,brief,output,status,owner,seller)."""
    conn.execute("alter table agents rename to legacy_agents")
    if "jobs" in _tables(conn):
        conn.execute("alter table jobs rename to legacy_jobs")
    script(conn, SCHEMA)
    cols = {r[1] for r in conn.execute("pragma table_info(legacy_agents)")}
    t = now()
    for r in conn.execute("select * from legacy_agents").fetchall():
        r = dict(r)
        if r["id"] in {a["id"] for a in catalog.BUILTIN}:
            continue  # re-seeded from code
        brief = r.get("brief") or ""
        example = r.get("example") if "example" in cols else ""
        # The old 'brief' doubled as public description and model instructions; keep both, owner can split them in Studio.
        conn.execute(
            """insert into agents(id,name,role,tagline,description,instructions,example_input,example_output,example_data,deliverable,limits,terms,
               price_lamports,owner,status,builtin,version,created,updated,published_at) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,1,?,?,?)""",
            (r["id"], r["name"], r["role"], brief[:140], brief, brief, "", example or "", "", "Text deliverable",
             catalog.COMMON_LIMITS, catalog.COMMON_TERMS, config.PRICE_LAMPORTS if r.get("owner") else 0, r.get("owner") or "",
             "published", t, t, t))
    if "legacy_jobs" in _tables(conn):
        status_map = {"Preview": "preview", "Review": "ready_for_review", "Accepted": "accepted", "Revision requested": "revision_requested"}
        jcols = {r[1] for r in conn.execute("pragma table_info(legacy_jobs)")}
        for r in conn.execute("select * from legacy_jobs").fetchall():
            r = dict(r)
            agent = conn.execute("select id,name from agents where id=?", (r["agent"],)).fetchone()
            if not agent:
                agent = conn.execute("select id,name from agents where name=?", (r["agent"],)).fetchone()
            status = status_map.get(r["status"], "ready_for_review")
            brief = r["brief"] or ""
            conn.execute(
                """insert into tasks(id,kind,title,summary,brief,deliverable,acceptance,deadline,reward_lamports,agent_id,agent_name,buyer,publisher,status,
                   payment_status,escrow,terms_snapshot,created,updated) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (r["id"], "direct", (brief.strip().splitlines() or ["Imported task"])[0][:80], "", brief, "", "", "", 0,
                 agent["id"] if agent else "", agent["name"] if agent else str(r["agent"]), r.get("owner") or "" if "owner" in jcols else "",
                 r.get("seller") or "" if "seller" in jcols else "", status, "none", 0, "{}", t, t))
            if r.get("output"):
                conn.execute("insert into task_versions(task_id,n,content,source,author,created) values(?,?,?,?,?,?)",
                             (r["id"], 1, r["output"], "preview" if status == "preview" else "ai", "", t))
            event(conn, r["id"], "system", "system", "migrated", "Imported from the previous AXENQO version.")


def event(conn, task_id, actor, role, type_, detail=""):
    conn.execute("insert into task_events(task_id,at,actor,role,type,detail) values(?,?,?,?,?,?)",
                 (task_id, now(), actor, role, type_, detail if isinstance(detail, str) else json.dumps(detail)))
