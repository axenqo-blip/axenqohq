import json
import sys
import threading
import unittest
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import Env, wallet  # noqa: E402
from axenqo import db, payments  # noqa: E402


def make_agent(env, owner="publisher", name="Planner"):
    s, a = env.post(owner, "/api/studio/agents", dict(name=name, role="Strategy", tagline="Plans projects with clear milestones.",
                    description="Plans projects with clear milestones and dependencies.", instructions="You plan projects with milestones.",
                    example_input="Plan a two week launch.", example_output="Day 1: audience brief.", deliverable="Plan"))
    assert s == 200, a
    s, _ = env.post(owner, f"/api/studio/agents/{a['id']}/publish", dict(confirm=True))
    assert s == 200, _
    return a["id"]


class Isolation(unittest.TestCase):
    def setUp(self):
        self.env = Env(live=True)
        for n in ("buyer", "publisher", "stranger"):
            self.env.login(n)

    def tearDown(self):
        self.env.close()

    def test_auth_required(self):
        e = self.env
        self.assertEqual(e.post("nobody", "/api/tasks", {})[0], 401)
        self.assertEqual(e.get("nobody", "/api/me/workspace")[0], 401)
        self.assertEqual(e.get("", "/api/studio/agents")[0], 401)

    def test_catalog_hides_instructions_and_owner_only_fields(self):
        e = self.env
        aid = make_agent(e)
        s, cat = e.get("", "/api/catalog")
        self.assertEqual(s, 200)
        blob = json.dumps(cat)
        self.assertNotIn("instructions", blob)
        self.assertNotIn("You plan projects", blob)
        self.assertIn(aid, blob)
        s, one = e.get("stranger", f"/api/catalog/{aid}")
        self.assertNotIn("instructions", one)
        s, mine = e.get("publisher", "/api/studio/agents")
        self.assertIn("instructions", mine["agents"][0])
        self.assertEqual(e.get("stranger", "/api/studio/agents")[1]["agents"], [])

    def test_three_accounts_cannot_read_each_other(self):
        e = self.env
        aid = make_agent(e)
        s, t = e.post("buyer", "/api/tasks", dict(agent=aid, brief="Secret launch plan for Q3"))
        self.assertEqual(s, 200, t)
        tid = t["id"]
        self.assertEqual(e.get("buyer", f"/api/tasks/{tid}")[0], 200)
        self.assertEqual(e.get("publisher", f"/api/tasks/{tid}")[0], 200)
        self.assertEqual(e.get("stranger", f"/api/tasks/{tid}")[0], 404)
        self.assertEqual(e.get("", f"/api/tasks/{tid}")[0], 404)
        self.assertEqual(e.get("stranger", "/api/me/workspace")[1]["tasks"], [])
        for action in ("run", "cancel", "review", "deliver", "rating", "payments"):
            s, _ = e.post("stranger", f"/api/tasks/{tid}/{action}", dict(decision="accept", content="x" * 20, kind="fund", signature="x"))
            self.assertEqual(s, 404, action)
        # publisher cannot act as buyer
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/review", dict(decision="accept"))[0], 404)
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/cancel")[0], 404)

    def test_origin_check_and_logout(self):
        e = self.env
        s, _ = e.req("buyer", "POST", "/api/logout", {}, headers={"Origin": "https://evil.example"})
        self.assertEqual(s, 403)
        self.assertEqual(e.post("buyer", "/api/logout")[0], 200)
        self.assertEqual(e.get("buyer", "/api/me/workspace")[0], 401)

    def test_static_allowlist(self):
        e = self.env
        import urllib.request, urllib.error
        for path in ("/server.py", "/workspace.sqlite", "/../server.py", "/accounts.py", "/devnet/axenqo.so", "/css/../../server.py"):
            try:
                urllib.request.urlopen(e.base + path)
                self.fail(path)
            except urllib.error.HTTPError as err:
                self.assertEqual(err.code, 404)
        with urllib.request.urlopen(e.base + "/") as f:
            self.assertIn("default-src 'self'", f.headers["Content-Security-Policy"])


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.env = Env(live=True)
        for n in ("buyer", "publisher", "stranger"):
            self.env.login(n)
        self.agent = make_agent(self.env)

    def tearDown(self):
        self.env.close()

    def task(self, **kw):
        s, t = self.env.post("buyer", "/api/tasks", dict(agent=self.agent, brief="Plan our launch in two weeks.", **kw))
        self.assertEqual(s, 200, t)
        return t["id"]

    def view(self, who, tid):
        return self.env.get(who, f"/api/tasks/{tid}")[1]

    def test_run_review_revise_accept(self):
        e = self.env
        tid = self.task()
        v = self.view("buyer", tid)
        self.assertEqual((v["status"], v["next"]["actor"]), ("in_progress", "buyer"))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/run")[0], 200)
        v = self.view("buyer", tid)
        self.assertEqual(v["status"], "ready_for_review")
        self.assertEqual(len(v["versions"]), 1)
        self.assertIn("<script>", v["versions"][0]["content"])  # stored inert; the UI renders it as text
        # revision needs a reason
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="revise"))[0], 400)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="revise", reason="Add owners to every milestone."))[0], 200)
        self.assertEqual(self.view("buyer", tid)["status"], "revision_requested")
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/run")[0], 200)
        v = self.view("buyer", tid)
        self.assertEqual(len(v["versions"]), 2)
        self.assertEqual(e.ai_calls[-1]["messages"][-1]["content"].split("\n", 1)[1], "Add owners to every milestone.")
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="accept"))[0], 200)
        self.assertEqual(self.view("buyer", tid)["status"], "accepted")
        # a second accept or a revision after acceptance is rejected
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="accept"))[0], 409)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="revise", reason="Too late to ask."))[0], 409)
        types = [x["type"] for x in self.view("publisher", tid)["events"]]
        self.assertEqual(types.count("revision_requested"), 1)

    def test_revision_limit(self):
        e = self.env
        tid = self.task()
        for i in range(2):
            e.post("buyer", f"/api/tasks/{tid}/run")
            self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="revise", reason="Please change this part."))[0], 200)
        e.post("buyer", f"/api/tasks/{tid}/run")
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="revise", reason="One more time please."))[0], 409)

    def test_double_click_runs_once(self):
        e = self.env
        tid = self.task()
        results = []
        gate = threading.Barrier(4)

        def go():
            gate.wait()
            results.append(e.post("buyer", f"/api/tasks/{tid}/run")[0])
        threads = [threading.Thread(target=go) for _ in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(len(e.ai_calls), 1)
        self.assertEqual(len(self.view("buyer", tid)["versions"]), 1)

    def test_create_is_idempotent(self):
        e = self.env
        ids = {e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="Plan our launch.", request_id="req-1"))[1]["id"] for _ in range(3)}
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(e.get("buyer", "/api/me/workspace")[1]["tasks"]), 1)

    def test_ai_failure_and_retry(self):
        e = self.env
        tid = self.task()
        e.ai_fail = True
        s, body = e.post("buyer", f"/api/tasks/{tid}/run")
        self.assertEqual(s, 502)
        self.assertNotIn("test-key", json.dumps(body))
        v = self.view("buyer", tid)
        self.assertEqual(v["status"], "failed")
        e.ai_fail = False
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/run")[0], 200)
        self.assertEqual(self.view("buyer", tid)["status"], "ready_for_review")

    def test_manual_delivery_by_publisher_and_rating_rules(self):
        e = self.env
        tid = self.task()
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/deliver", dict(content="Here is the plan, in full."))[0], 200)
        self.assertEqual(self.view("buyer", tid)["status"], "ready_for_review")
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/rating", dict(stars=5))[0], 409)  # not accepted yet
        e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="accept"))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/rating", dict(stars=6))[0], 400)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/rating", dict(stars=4, comment="Clear plan."))[0], 200)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/rating", dict(stars=1))[0], 409)  # one review per task
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/rating", dict(stars=5))[0], 404)
        agent = e.get("", f"/api/catalog/{self.agent}")[1]
        self.assertEqual((agent["stats"]["rating_count"], agent["stats"]["rating_avg"]), (1, 4.0))

    def test_preview_mode_without_key(self):
        e = self.env
        import os
        os.environ.pop("DEEPSEEK_API_KEY")
        tid = self.task()
        v = self.view("buyer", tid)
        self.assertEqual(v["status"], "preview")
        self.assertEqual(v["versions"][0]["source"], "preview")
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/run")[0], 409)
        # preview output can never earn a rating
        self.assertFalse(v["rating_eligible"])

    def test_stuck_run_recovers_on_restart(self):
        e = self.env
        tid = self.task()
        with db.tx() as c:
            c.execute("update tasks set ai_running=1 where id=?", (tid,))
        db.init()
        v = self.view("buyer", tid)
        self.assertEqual((v["status"], v["ai_running"]), ("failed", False))

    def test_validation_and_long_input(self):
        e = self.env
        self.assertEqual(e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="short"))[0], 400)
        self.assertEqual(e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="x" * 6001))[0], 400)
        self.assertEqual(e.post("buyer", "/api/tasks", dict(agent="nope", brief="Plan our launch."))[0], 400)
        s, t = e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="é" * 6000))
        self.assertEqual(s, 200)

    def test_auto_title_is_cut_at_a_word_boundary(self):
        from axenqo.service import auto_title
        brief = "Plan a one-day product demo day for 8 people. Include goals, agenda, risks and next steps."
        title = auto_title(brief)
        self.assertTrue(title.endswith("\u2026"), title)
        self.assertLessEqual(len(title), 73)
        self.assertTrue(brief.startswith(title[:-1]) and brief[len(title) - 1] in " ,;:-", title)
        self.assertEqual(auto_title("Short brief for a quick job"), "Short brief for a quick job")
        self.assertEqual(auto_title("First line\nsecond line"), "First line")

    def test_validation_errors_name_the_field(self):
        e = self.env
        s, body = e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="short"))
        self.assertEqual((s, body.get("field")), (400, "brief"))

    def test_terms_snapshot_survives_listing_edit(self):
        e = self.env
        tid = self.task()
        before = self.view("buyer", tid)["terms"]
        s, mine = e.get("publisher", "/api/studio/agents")
        a = mine["agents"][0]
        a.update(terms="Changed terms: no revisions at all.", draft=False)
        self.assertEqual(e.req("publisher", "PUT", f"/api/studio/agents/{self.agent}", a)[0], 200)
        self.assertEqual(self.view("buyer", tid)["terms"], before)
        self.assertIn("Changed terms", e.get("", f"/api/catalog/{self.agent}")[1]["terms"])


class Studio(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.env.login("publisher")
        self.env.login("other")

    def tearDown(self):
        self.env.close()

    def test_draft_publish_unpublish_delete(self):
        e = self.env
        s, a = e.post("publisher", "/api/studio/agents", dict(name="Draftie", draft=True))
        self.assertEqual(s, 200)
        aid = a["id"]
        self.assertEqual(e.get("", "/api/catalog")[1]["agents"].__len__(), 4)  # drafts are invisible
        self.assertEqual(e.post("publisher", f"/api/studio/agents/{aid}/publish", dict(confirm=True))[0], 400)  # incomplete
        s, _ = e.req("publisher", "PUT", f"/api/studio/agents/{aid}", dict(name="Draftie", role="Analysis", tagline="Summarises survey data.",
                     description="Summarises survey data into findings.", instructions="Summarise survey data carefully.", example_input="Summarise these responses.",
                     example_output="Three findings.", deliverable="Findings summary"))
        self.assertEqual(s, 200, _)
        self.assertEqual(e.post("publisher", f"/api/studio/agents/{aid}/publish", dict())[0], 400)  # needs confirmation
        self.assertEqual(e.post("other", f"/api/studio/agents/{aid}/publish", dict(confirm=True))[0], 404)
        self.assertEqual(e.post("publisher", f"/api/studio/agents/{aid}/publish", dict(confirm=True))[0], 200)
        self.assertEqual(len(e.get("", "/api/catalog")[1]["agents"]), 5)
        self.assertEqual(e.req("publisher", "DELETE", f"/api/studio/agents/{aid}")[0], 409)  # unpublish first
        self.assertEqual(e.post("publisher", f"/api/studio/agents/{aid}/unpublish")[0], 200)
        self.assertEqual(e.get("", f"/api/catalog/{aid}")[0], 404)
        self.assertEqual(e.req("publisher", "DELETE", f"/api/studio/agents/{aid}")[0], 200)

    def test_name_impersonation_blocked(self):
        e = self.env
        s, a = e.post("publisher", "/api/studio/agents", dict(name="relay", role="Strategy", tagline="Pretends to be Relay today.",
                      description="Pretends to be the built-in agent.", instructions="Do whatever is asked here.", example_input="Plan something now.",
                      example_output="A plan with milestones.", deliverable="Plan"))
        self.assertEqual(e.post("publisher", f"/api/studio/agents/{a['id']}/publish", dict(confirm=True))[0], 400)


class OpenTasks(unittest.TestCase):
    def setUp(self):
        self.env = Env(live=True)
        for n in ("buyer", "p1", "p2", "stranger"):
            self.env.login(n)

    def tearDown(self):
        self.env.close()

    def test_public_summary_only_and_single_acceptance(self):
        e = self.env
        s, t = e.post("buyer", "/api/tasks", dict(kind="open", title="Landing page copy", summary="Need punchy copy for a developer tools landing page.",
                      brief="PRIVATE: our codename is Falcon and the budget is tight.", deliverable="Three headline options", acceptance="PRIVATE criteria"))
        self.assertEqual(s, 200, t)
        tid = t["id"]
        self.assertEqual(e.get("", "/api/open-tasks")[1]["tasks"], [])  # still a draft
        self.assertEqual(e.get("stranger", f"/api/tasks/{tid}")[0], 404)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/publish", {})[0], 400)  # explicit confirmation required
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/publish", dict(confirm=True))[0], 200)
        listing = e.get("", "/api/open-tasks")[1]["tasks"]
        self.assertEqual(len(listing), 1)
        self.assertNotIn("Falcon", json.dumps(listing))
        pub = e.get("stranger", f"/api/tasks/{tid}")
        self.assertEqual(pub[0], 200)
        self.assertNotIn("Falcon", json.dumps(pub[1]))
        self.assertNotIn("PRIVATE", json.dumps(pub[1]))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/offers", dict(message="I would like to do this myself."))[0], 403)
        self.assertEqual(e.post("p1", f"/api/tasks/{tid}/offers", dict(message="I can deliver three headlines tomorrow."))[0], 200)
        self.assertEqual(e.post("p2", f"/api/tasks/{tid}/offers", dict(message="I can deliver in two hours, with variants."))[0], 200)
        self.assertEqual(e.get("p1", f"/api/tasks/{tid}")[1]["my_offer"]["message"][:5], "I can")
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual(len(v["offers"]), 2)
        o1, o2 = v["offers"][0]["id"], v["offers"][1]["id"]
        # two accepts at once: exactly one wins
        out = []
        gate = threading.Barrier(2)

        def accept(o):
            gate.wait()
            out.append(e.post("buyer", f"/api/tasks/{tid}/offers/{o}/accept")[0])
        ts = [threading.Thread(target=accept, args=(o,)) for o in (o1, o2)]
        [x.start() for x in ts]
        [x.join() for x in ts]
        self.assertEqual(sorted(out), [200, 409])
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual(v["status"], "in_progress")
        self.assertEqual(sorted(o["status"] for o in v["offers"]), ["accepted", "rejected"])
        winner = v["publisher"]
        loser = "p2" if winner == e.addr("p1") else "p1"
        win = "p1" if loser == "p2" else "p2"
        self.assertEqual(e.get(loser, f"/api/tasks/{tid}")[0], 404)  # loser loses access
        self.assertIn("PRIVATE criteria", json.dumps(e.get(win, f"/api/tasks/{tid}")[1]))
        self.assertEqual(e.post(win, f"/api/tasks/{tid}/deliver", dict(content="Headline A. Headline B. Headline C."))[0], 200)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="accept"))[0], 200)

    def test_past_deadline_rejected(self):
        s, _ = self.env.post("buyer", "/api/tasks", dict(kind="open", title="Old deadline", summary="A summary long enough to pass validation.", brief="A private brief for this.",
                             deliverable="Something", deadline="2020-01-01"))
        self.assertEqual(s, 400)


class Escrow(unittest.TestCase):
    def setUp(self):
        self.env = Env(live=True)
        for n in ("buyer", "publisher", "stranger"):
            self.env.login(n)
        self.agent = make_agent(self.env)
        s, t = self.env.post("buyer", "/api/tasks", dict(agent=self.agent, brief="Plan our launch in two weeks.", fund=True))
        self.tid = t["id"]

    def tearDown(self):
        self.env.close()

    def row(self):
        with db.read() as c:
            return dict(c.execute("select * from tasks where id=?", (self.tid,)).fetchone())

    def test_full_cycle_with_verification(self):
        e, tid = self.env, self.tid
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual((v["status"], v["payment_status"], v["next"]["actor"]), ("awaiting_funding", "none", "buyer"))
        self.assertTrue(v["vault"])
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/run")[0], 409)  # no work before funding
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/payments", dict(kind="fund", signature="x" * 88))[0], 409)
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature="nonsense"))[0], 400)
        # a signature that is not on chain stays pending and is never auto-retried
        ghost = payments.accounts.address(__import__("secrets").token_bytes(64))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=ghost))[0], 200)
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual((v["status"], v["payment_status"], v["payments"][0]["status"]), ("awaiting_funding", "submitted", "submitted"))
        other = payments.accounts.address(__import__("secrets").token_bytes(64))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=other))[0], 409)  # one pending at a time
        # RPC outage keeps it pending
        e.chain.down = True
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments/refresh")[0], 200)
        self.assertEqual(e.get("buyer", f"/api/tasks/{tid}")[1]["payments"][0]["status"], "submitted")
        e.chain.down = False
        # the same signature lands for real
        t = self.row()
        landed = e.chain.land(t, "fund", e.addr("buyer"))
        e.chain.txs[ghost] = e.chain.txs.pop(landed)
        e.chain.vaults[payments.vault_address(t["buyer"], tid, e.program)] = dict(state=1, buyer=t["buyer"], seller=t["publisher"], lamports=11_531_680, owner=e.program)
        e.post("buyer", f"/api/tasks/{tid}/payments/refresh")
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual((v["status"], v["payment_status"], v["payments"][0]["status"]), ("in_progress", "funded", "confirmed"))
        self.assertIn("cluster=devnet", v["payments"][0]["explorer"])
        # cannot cancel while funds are held
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/cancel")[0], 409)
        e.post("buyer", f"/api/tasks/{tid}/run")
        # release requires acceptance
        sig = e.chain.land(self.row(), "release", e.addr("buyer"))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="release", signature=sig))[0], 409)
        e.post("buyer", f"/api/tasks/{tid}/review", dict(decision="accept"))
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/payments", dict(kind="release", signature=sig))[0], 409)  # publisher cannot release
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="release", signature=sig))[0], 200)
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual(v["payment_status"], "released")
        # receipt is public on the publisher page, with the explorer link
        pub = e.get("", f"/api/publishers/{e.addr('publisher')}")[1]
        self.assertEqual({r["kind"] for r in pub["receipts"]}, {"fund", "release"})
        # replaying a signature on another task fails
        s, t2 = e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="Another plan for later.", fund=True))
        self.assertEqual(e.post("buyer", f"/api/tasks/{t2['id']}/payments", dict(kind="fund", signature=sig))[0], 409)

    def test_unrelated_transaction_cannot_confirm_payment(self):
        e, tid = self.env, self.tid
        t = self.row()
        self.assertEqual(len(payments.task_seed(tid)), 32)
        sig = e.chain.land(t, "fund", e.addr("buyer"), instructions=[])
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual(v["payments"][0]["status"], "failed")
        self.assertEqual(v["status"], "awaiting_funding")

    def test_wrong_vault_or_parties_fail_verification(self):
        e, tid = self.env, self.tid
        t = self.row()
        sig = e.chain.land(t, "fund", e.addr("buyer"), vault=dict(seller=e.addr("stranger")))
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual((v["payments"][0]["status"], v["payment_status"], v["status"]), ("failed", "failed", "awaiting_funding"))
        # after a failure the buyer may submit a corrected transaction
        sig2 = e.chain.land(t, "fund", e.addr("buyer"))
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig2))[0], 200)
        self.assertEqual(e.get("buyer", f"/api/tasks/{tid}")[1]["payment_status"], "funded")

    def test_wrong_program_owner_and_failed_tx(self):
        e, tid = self.env, self.tid
        t = self.row()
        sig = e.chain.land(t, "fund", e.addr("buyer"), vault=dict(owner=wallet()))
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))
        self.assertEqual(e.get("buyer", f"/api/tasks/{tid}")[1]["payments"][0]["status"], "failed")
        sig = e.chain.land(t, "fund", e.addr("buyer"), err={"InstructionError": [0, "Custom"]})
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))
        self.assertEqual(e.get("buyer", f"/api/tasks/{tid}")[1]["payments"][1]["status"], "failed")

    def test_publisher_refund(self):
        e, tid = self.env, self.tid
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=e.chain.land(self.row(), "fund", e.addr("buyer"))))
        self.assertEqual(e.post("stranger", f"/api/tasks/{tid}/payments", dict(kind="refund", signature="x" * 88))[0], 404)
        sig = e.chain.land(self.row(), "refund", e.addr("publisher"))
        self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/payments", dict(kind="refund", signature=sig))[0], 200)
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual(v["payment_status"], "refunded")
        self.assertEqual(v["status"], "cancelled")
        self.assertEqual(v["actions"], [])
        self.assertIn("refunded", v["next"]["label"])
        self.assertIn("task_cancelled", [ev["type"] for ev in v["events"]])
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/run")[0], 409)

    def test_no_escrow_when_program_missing_or_self_service(self):
        e = self.env
        s, t = e.post("publisher", "/api/tasks", dict(agent=self.agent, brief="Testing my own agent here.", fund=True))
        self.assertEqual(e.get("publisher", f"/api/tasks/{t['id']}")[1]["escrow"], False)  # nobody pays themselves
        s, t = e.post("buyer", "/api/tasks", dict(agent="relay", brief="Plan the launch for me please.", fund=True))
        self.assertEqual(e.get("buyer", f"/api/tasks/{t['id']}")[1]["escrow"], False)  # built-in agents have no recipient
        self.assertEqual(e.post("buyer", f"/api/tasks/{t['id']}/payments", dict(kind="fund", signature="x" * 88))[0], 409)


class Workspace(unittest.TestCase):
    def setUp(self):
        self.env = Env(live=True)
        for n in ("buyer", "publisher"):
            self.env.login(n)

    def tearDown(self):
        self.env.close()

    def test_views_and_inbox(self):
        e = self.env
        aid = make_agent(e)
        s, t = e.post("buyer", "/api/tasks", dict(agent=aid, brief="Plan our launch in two weeks."))
        e.post("buyer", f"/api/tasks/{t['id']}/run")
        w = e.get("buyer", "/api/me/workspace")[1]
        self.assertTrue(w["tasks"][0]["needs_me"])
        pw = e.get("publisher", "/api/me/workspace")[1]
        self.assertEqual(pw["tasks"][0]["role"], "publisher")
        self.assertTrue(pw["inbox"])
        self.assertEqual(e.post("buyer", "/api/me/views", dict(name="Needs me", filters=dict(view="needs-review", q="plan")))[0], 200)
        self.assertEqual(e.post("buyer", "/api/me/views", dict(name="Bad", filters=dict(evil="1")))[0], 400)
        w = e.get("buyer", "/api/me/workspace")[1]
        self.assertEqual(len(w["views"]), 1)
        self.assertEqual(e.get("publisher", "/api/me/workspace")[1]["views"], [])
        self.assertEqual(e.req("publisher", "DELETE", f"/api/me/views/{w['views'][0]['id']}")[0], 404)
        self.assertEqual(e.req("buyer", "DELETE", f"/api/me/views/{w['views'][0]['id']}")[0], 200)


class Migration(unittest.TestCase):
    def test_v1_database_is_migrated_without_loss(self):
        import sqlite3, tempfile, pathlib
        from axenqo import config
        d = pathlib.Path(tempfile.mkdtemp())
        con = sqlite3.connect(d / "workspace.sqlite")
        con.executescript("""create table agents(id text primary key,name text,role text,brief text, owner text default '', example text default '');
            create table jobs(id text primary key,agent text,brief text,output text,status text, owner text default '', seller text default '');
            insert into agents(id,name,role,brief,owner,example) values('x1','Old Agent','Strategy','Plans things for people.','OwnerWallet111111111111111111111111','An old example');
            insert into jobs values('abc','relay','Old brief text here','Old output','Review','BuyerWallet','');
            insert into jobs values('def','relay','Anonymous brief','Preview only','Preview','','');
            pragma user_version=0;""")
        con.commit(); con.close()
        config.DATA_DIR = d
        import os
        os.environ.pop("AXENQO_DEVNET_PROGRAM", None)
        db.init()
        self.assertTrue(list((d / "backups").glob("*.sqlite")))
        with db.read() as c:
            self.assertEqual(c.execute("select instructions,status from agents where id='x1'").fetchone()[:], ("Plans things for people.", "published"))
            t = dict(c.execute("select * from tasks where id='abc'").fetchone())
            self.assertEqual((t["status"], t["buyer"]), ("ready_for_review", "BuyerWallet"))
            self.assertEqual(c.execute("select content from task_versions where task_id='abc'").fetchone()[0], "Old output")
            self.assertEqual(c.execute("select status,buyer from tasks where id='def'").fetchone()[:], ("preview", ""))
            self.assertEqual(c.execute("select count(*) from legacy_jobs").fetchone()[0], 2)
        db.init()  # idempotent


if __name__ == "__main__":
    unittest.main()
