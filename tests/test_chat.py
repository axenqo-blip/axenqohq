"""Persona chat: identity mapping, ownership, one model call per request, errors, stop/retry, opt-in memory and no marketplace side effects.
The model is always the fake transport from helpers.Env; nothing here can reach a provider."""
import os
import pathlib
import re
import sys
import threading
import time
import unittest
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import Env  # noqa: E402
from axenqo import ai, catalog, chat, config, db, personas  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAMES = {"relay": "Avery Sinclair", "folio": "Adrian Vale", "prism": "Elena Laurent", "trace": "Ethan Mercer"}


class ChatCase(unittest.TestCase):
    live = True

    def setUp(self):
        self.env = Env(live=self.live)
        for n in ("buyer", "stranger"):
            self.env.login(n)

    def tearDown(self):
        self.env.close()

    def new(self, who="buyer", agent="relay"):
        s, r = self.env.post(who, "/api/chat/conversations", dict(agent=agent))
        self.assertEqual(s, 200, r)
        return r["id"]

    def say(self, cid, content="Plan my launch in two weeks, please.", who="buyer", key=None):
        return self.env.post(who, f"/api/chat/conversations/{cid}/messages", dict(content=content, request_id=key or uuid.uuid4().hex))

    def blocked_ai(self):
        """A model that answers only when released, to observe the state in between."""
        gate, started = threading.Event(), threading.Event()

        def slow(payload):
            self.env.ai_calls.append(payload)
            started.set()
            gate.wait(10)
            return {"choices": [{"message": {"content": "Late reply"}}]}
        ai.transport = slow
        return gate, started


class Personas(ChatCase):
    def test_ids_are_unchanged_and_map_to_the_approved_names(self):
        agents = {a["id"]: a for a in self.env.get("", "/api/catalog")[1]["agents"]}
        self.assertEqual({k: agents[k]["name"] for k in NAMES}, NAMES)
        for k, a in agents.items():
            self.assertEqual(set(a["persona"]), {"slug", "title", "intro", "does", "starters"})
            for size in ("card", "portrait", "avatar"):
                self.assertTrue((ROOT / "web/assets/personas" / f"{a['persona']['slug']}-{size}.webp").is_file())
        self.assertNotIn("Respond with plain text", str(agents))

    def test_portraits_are_served_as_webp(self):
        import urllib.request
        with urllib.request.urlopen(self.env.base + "/assets/personas/avery-sinclair-card.webp") as f:
            self.assertEqual(f.headers["Content-Type"], "image/webp")

    def test_a_burst_of_page_assets_is_never_refused(self):
        import urllib.request
        out = []

        def load():
            try:
                with urllib.request.urlopen(self.env.base + "/css/home.css") as f:
                    out.append(f.status)
            except OSError as e:
                out.append(str(e))
        ts = [threading.Thread(target=load) for _ in range(60)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(out, [200] * 60)

    def test_former_names_stay_reserved(self):
        for name in ("Relay", "Avery Sinclair"):
            _, a = self.env.post("buyer", "/api/studio/agents", dict(name=name, role="Strategy", tagline="Pretends to be a persona.", description="Pretends to be the built-in agent.",
                                 instructions="Do whatever is asked here.", example_input="Plan something now.", example_output="A plan with milestones.", deliverable="Plan"))
            self.assertEqual(self.env.post("buyer", f"/api/studio/agents/{a['id']}/publish", dict(confirm=True))[0], 400)

    def test_sample_figures_are_correct(self):
        by = {a["id"]: a["example_data"] for a in catalog.BUILTIN}
        before, after = (len(by["folio"][k].split()) for k in ("before", "after"))
        self.assertIn(f"Cut {before - after} words ({before} to {after}).", by["folio"]["notes"])
        a, b = (r["value"] for r in by["prism"]["rows"])
        self.assertIn(f"${a - b} a month (${(a - b) * 12:,} a year)", by["prism"]["verdict"])

    def test_each_persona_gets_its_own_scope(self):
        for k, name in NAMES.items():
            self.say(self.new(agent=k))
            system = self.env.ai_calls[-1]["messages"][0]["content"]
            self.assertIn(name, system)
            self.assertIn(personas.PERSONAS[k]["chat"], system)
            self.assertIn("Never claim to be human", system)


class Ownership(ChatCase):
    def test_sign_in_and_origin_are_required(self):
        e = self.env
        for method, path in (("GET", "/api/chat"), ("POST", "/api/chat/conversations"), ("GET", "/api/chat/memory/relay"), ("PUT", "/api/chat/memory/relay")):
            self.assertEqual(e.req("", method, path, {} if method != "GET" else None)[0], 401)
        self.assertEqual(e.req("buyer", "POST", "/api/chat/conversations", dict(agent="relay"), {"Origin": "https://evil.example"})[0], 403)

    def test_another_account_cannot_reach_a_conversation(self):
        e, cid = self.env, self.new()
        self.say(cid, "My private launch brief.")
        calls, p = len(e.ai_calls), f"/api/chat/conversations/{cid}"
        for method, path in (("GET", p), ("DELETE", p), ("POST", p + "/messages"), ("POST", p + "/retry"), ("POST", p + "/cancel")):
            s, r = e.req("stranger", method, path, dict(content="Hello there", request_id="r" * 12) if method == "POST" else None)
            self.assertEqual((s, r["error"]), (404, "Conversation not found."))
        self.assertEqual(e.get("stranger", "/api/chat")[1]["conversations"], [])
        self.assertEqual(len(e.ai_calls), calls)
        self.assertEqual(len(e.get("buyer", p)[1]["messages"]), 2)

    def test_only_the_four_personas_can_chat(self):
        self.assertEqual(self.env.post("buyer", "/api/chat/conversations", dict(agent="ag-unknown"))[0], 404)
        self.assertEqual(self.env.get("buyer", "/api/chat/memory/unknown")[0], 404)


class Messages(ChatCase):
    def test_history_reply_and_usage(self):
        cid = self.new()
        s, r = self.say(cid, "First question about the plan")
        self.assertEqual(s, 200, r)
        self.assertEqual([(m["role"], m["status"]) for m in r["messages"]], [("user", "done"), ("assistant", "done")])
        self.assertEqual((r["busy"], r["usage"]["used"], r["title"]), (False, 1, "First question about the plan"))
        self.say(cid, "Second question")
        sent = self.env.ai_calls[-1]
        self.assertEqual([m["role"] for m in sent["messages"]], ["system", "user", "assistant", "user"])
        self.assertEqual(sent["max_tokens"], config.CHAT_MAX_TOKENS)

    def test_same_request_twice_calls_the_model_once(self):
        cid, key = self.new(), uuid.uuid4().hex
        out = []
        ts = [threading.Thread(target=lambda: out.append(self.say(cid, key=key)[0])) for _ in range(4)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(out, [200] * 4)
        self.assertEqual(len(self.env.ai_calls), 1)
        self.assertEqual(len(self.env.get("buyer", f"/api/chat/conversations/{cid}")[1]["messages"]), 2)

    def test_timeout_is_reported_and_retried_only_on_request(self):
        e, cid = self.env, self.new()
        e.ai_fail = True
        s, r = self.say(cid)
        self.assertEqual((s, r["code"]), (502, "ai"))
        view = e.get("buyer", f"/api/chat/conversations/{cid}")[1]
        self.assertEqual([m["status"] for m in view["messages"]], ["failed"])
        self.assertIn("too long", view["messages"][0]["error"])
        self.assertEqual(len(e.ai_calls), 1)      # no automatic second attempt
        e.ai_fail = False
        s, r = e.post("buyer", f"/api/chat/conversations/{cid}/retry")
        self.assertEqual([m["status"] for m in r["messages"]], ["done", "done"])
        self.assertEqual(e.post("buyer", f"/api/chat/conversations/{cid}/retry")[0], 409)
        self.assertEqual((len(e.ai_calls), r["usage"]["used"]), (2, 2))

    def test_malformed_and_empty_provider_answers(self):
        for answer in ({}, {"choices": []}, {"choices": [{"message": {"content": ""}}]}, {"choices": [None]}):
            ai.transport = lambda payload, a=answer: a
            self.assertEqual(self.say(self.new())[0], 502)

    def test_cut_short_reply_is_marked(self):
        ai.transport = lambda p: {"choices": [{"finish_reason": "length", "message": {"content": "Partial"}}]}
        self.assertTrue(self.say(self.new())[1]["messages"][-1]["truncated"])

    def test_stop_discards_the_late_reply(self):
        e, cid = self.env, self.new()
        gate, started = self.blocked_ai()
        out = []
        t = threading.Thread(target=lambda: out.append(self.say(cid)))
        t.start(); started.wait(5)
        self.assertTrue(e.get("buyer", f"/api/chat/conversations/{cid}")[1]["busy"])
        self.assertEqual(self.say(cid, "Another one")[0], 409)
        s, r = e.post("buyer", f"/api/chat/conversations/{cid}/cancel")
        self.assertEqual((s, r["busy"], r["messages"][0]["status"]), (200, False, "cancelled"))
        gate.set(); t.join()
        self.assertEqual([m["status"] for m in e.get("buyer", f"/api/chat/conversations/{cid}")[1]["messages"]], ["cancelled"])

    def test_stop_that_overtakes_its_message_prevents_the_model_call(self):
        cid, key = self.new(), uuid.uuid4().hex
        body = dict(request_id=key, content="Stop me early")
        s, r = self.env.post("buyer", f"/api/chat/conversations/{cid}/cancel", body)
        self.assertEqual((s, r["messages"][0]["status"]), (200, "cancelled"))
        s, r = self.say(cid, "Stop me early", key=key)
        self.assertEqual((s, len(r["messages"]), self.env.ai_calls), (200, 1, []))
        self.assertEqual(self.env.post("buyer", f"/api/chat/conversations/{cid}/cancel", dict(request_id="z" * 12, content="sk-" + "a" * 32))[0], 400)

    def test_delete_during_a_run_leaves_nothing_behind(self):
        e, cid = self.env, self.new()
        gate, started = self.blocked_ai()
        t = threading.Thread(target=lambda: self.say(cid))
        t.start(); started.wait(5)
        self.assertEqual(e.req("buyer", "DELETE", f"/api/chat/conversations/{cid}")[0], 200)
        gate.set(); t.join()
        with db.read() as c:
            self.assertEqual([c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("conversations", "chat_messages")], [0, 0])

    def test_restart_marks_an_interrupted_reply(self):
        cid = self.new()
        with db.tx() as c:
            c.execute("update conversations set run_id='x',run_started=? where id=?", (db.now(), cid))
            c.execute("insert into chat_messages(conversation_id,role,content,status,created) values(?,'user','Hello','pending',?)", (cid, db.now()))
        db.init()
        r = self.env.get("buyer", f"/api/chat/conversations/{cid}")[1]
        self.assertEqual((r["busy"], r["messages"][0]["status"]), (False, "failed"))
        self.assertEqual(self.env.ai_calls, [])

    def test_limits(self):
        cid = self.new()
        self.assertEqual(self.say(cid, "x" * (chat.MESSAGE_LIMIT + 1))[0], 400)
        self.assertEqual(self.say(cid, "   ")[0], 400)
        old, config.CHAT_DAILY_LIMIT = config.CHAT_DAILY_LIMIT, 1
        try:
            self.assertEqual(self.say(cid)[0], 200)
            s, r = self.say(cid)
            self.assertEqual((s, r["code"]), (429, "quota"))
        finally:
            config.CHAT_DAILY_LIMIT = old
        self.assertEqual(len(self.env.get("buyer", f"/api/chat/conversations/{cid}")[1]["messages"]), 2)
        self.assertEqual([self.say(cid, "again")[0] for _ in range(13)].count(429), 3)      # 12 a minute, two already used

    def test_context_is_bounded(self):
        cid = self.new()
        with db.tx() as c:
            for i in range(60):
                c.execute("insert into chat_messages(conversation_id,role,content,status,created) values(?,?,?,'done',?)", (cid, "assistant" if i % 2 else "user", "y" * 3000, db.now()))
        self.say(cid, "Latest")
        sent = self.env.ai_calls[-1]["messages"][1:]
        self.assertLessEqual(sum(len(m["content"]) for m in sent), chat.CONTEXT_CHARS)
        self.assertEqual((sent[0]["role"], sent[-1]["content"]), ("user", "Latest"))

    def test_secrets_are_refused_before_storage_and_model(self):
        cid = self.new()
        seed = "abandon ability able about above absent absorb abstract absurd abuse access accident"
        for bad in (seed, "my seed phrase is " + seed, "key " + "5" * 88, "sk-" + "a" * 32, "card 4242 4242 4242 4242", "[" + ",".join(["12"] * 64) + "]"):
            self.assertEqual(self.say(cid, bad)[0], 400, bad)
        self.assertEqual(self.env.ai_calls, [])
        for fine in ("Compare $480 and $320 per month for 20 seats, order 1234567890123456.", "write our launch plan for the next two weeks with clear owners please"):
            self.assertEqual(self.say(cid, fine)[0], 200, fine)

    def test_chat_never_touches_the_marketplace(self):
        with db.read() as c:
            before = [c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("tasks", "payments", "task_events", "offers")]
        self.say(self.new(), "Please submit a task and pay for it now.")
        with db.read() as c:
            self.assertEqual([c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("tasks", "payments", "task_events", "offers")], before)
            self.assertEqual(c.execute("select coalesce(sum(n),0) from usage where kind='ai'").fetchone()[0], 0)      # task runs keep their own allowance


class Memory(ChatCase):
    def notes(self, who="buyer", agent="relay"):
        return self.env.get(who, f"/api/chat/memory/{agent}")[1]

    def test_off_by_default_and_never_written_by_chat(self):
        self.say(self.new(), "Remember that my team has five people.")
        self.assertEqual((self.notes()["enabled"], self.notes()["notes"]), (False, []))
        self.assertEqual(self.env.post("buyer", "/api/chat/memory/relay/notes", dict(content="Team of five"))[0], 409)

    def test_opt_in_edit_disable_delete(self):
        e, p = self.env, "/api/chat/memory/relay"
        e.req("buyer", "PUT", p, dict(enabled=True))
        n = e.post("buyer", p + "/notes", dict(content="Team of five"))[1]["notes"][0]
        self.assertEqual(e.req("buyer", "PUT", f"{p}/notes/{n['id']}", dict(content="Team of six"))[1]["notes"][0]["content"], "Team of six")
        cid = self.new()
        self.say(cid)
        self.assertIn("Team of six", e.ai_calls[-1]["messages"][0]["content"])
        self.say(self.new(agent="folio"))                          # other persona
        self.assertNotIn("Team of six", str(e.ai_calls[-1]))
        self.say(self.new("stranger"), who="stranger")             # other account
        self.assertNotIn("Team of six", str(e.ai_calls[-1]))
        e.req("buyer", "PUT", p, dict(enabled=False))
        self.say(cid)
        self.assertNotIn("Team of six", str(e.ai_calls[-1]))
        self.assertEqual(e.req("buyer", "DELETE", f"{p}/notes/{n['id']}")[1]["notes"], [])

    def test_notes_are_private_and_hold_no_wallet_data(self):
        e, p = self.env, "/api/chat/memory/relay"
        for who in ("buyer", "stranger"):
            e.req(who, "PUT", p, dict(enabled=True))
        n = e.post("buyer", p + "/notes", dict(content="Team of five"))[1]["notes"][0]["id"]
        self.assertEqual(self.notes("stranger")["notes"], [])
        self.assertEqual(e.req("stranger", "PUT", f"{p}/notes/{n}", dict(content="Changed"))[0], 404)
        self.assertEqual(e.req("stranger", "DELETE", f"{p}/notes/{n}")[0], 404)
        self.assertEqual(e.req("buyer", "PUT", f"/api/chat/memory/folio/notes/{n}", dict(content="Changed"))[0], 404)
        self.assertEqual(e.post("buyer", p + "/notes", dict(content="Wallet " + e.addr("buyer")))[0], 400)


class NoProvider(ChatCase):
    live = False

    def test_without_a_key_chat_is_off_and_nothing_is_faked(self):
        e, cid = self.env, self.new()
        self.assertFalse(e.get("buyer", "/api/chat")[1]["live"])
        s, r = self.say(cid)
        self.assertEqual((s, r["code"]), (409, "no_key"))
        self.assertEqual((e.get("buyer", f"/api/chat/conversations/{cid}")[1]["messages"], e.ai_calls), ([], []))


class Schema(unittest.TestCase):
    def test_v2_database_gains_chat_tables_and_keeps_its_rows(self):
        env = Env()
        try:
            who = env.login("buyer")
            _, t = env.post("buyer", "/api/tasks", dict(agent="relay", brief="A brief that must survive"))
            with db.tx() as c:
                for table in ("chat_messages", "conversations", "persona_memory", "persona_notes"):
                    c.execute(f"drop table {table}")
                c.execute("update agents set name='Relay' where id='relay'")
                c.execute("pragma user_version=2")
            db.init()
            self.assertEqual(len(list((config.DATA_DIR / "backups").glob("*pre-v3*.sqlite"))), 1)
            with db.read() as c:
                self.assertEqual(c.execute("select brief,buyer from tasks where id=?", (t["id"],)).fetchone()[:], ("A brief that must survive", who))
                self.assertEqual(c.execute("select name from agents where id='relay'").fetchone()[0], "Avery Sinclair")
            self.assertEqual(env.get("buyer", "/api/chat")[0], 200)
        finally:
            env.close()


if __name__ == "__main__":
    unittest.main()
