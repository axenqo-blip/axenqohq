import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from helpers import Env, wallet  # noqa: E402
from axenqo import config, db, payments  # noqa: E402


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

    def test_rpc_relay_is_read_only_and_allowlisted(self):
        e = self.env
        s, r = e.post("", "/api/rpc", dict(method="getMinimumBalanceForRentExemption", params=[73]))
        self.assertEqual((s, r.get("result")), (200, 1_531_680))
        for method in ("sendTransaction", "getBalance", "requestAirdrop", "getTransaction", 5, None):
            self.assertEqual(e.post("", "/api/rpc", dict(method=method, params=["x"]))[0], 400, method)
        self.assertEqual(e.post("", "/api/rpc", dict(method="getAccountInfo", params=["not an address"]))[0], 400)
        self.assertEqual(e.post("", "/api/rpc", dict(method="getAccountInfo", params="x"))[0], 400)
        self.assertEqual(e.post("", "/api/rpc", dict(method="getAccountInfo", params=[self.env.addr("buyer"), {}, 3]))[0], 400)
        self.assertEqual(e.req("", "POST", "/api/rpc", dict(method="getLatestBlockhash", params=[]), headers={"Origin": "https://evil.example"})[0], 403)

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

    def test_underfunded_vault_is_never_accepted_as_funded(self):
        """A vault that covers the reward but not its own rent can never be settled, so it must not unlock work."""
        e, tid = self.env, self.tid
        sig = e.chain.land(self.row(), "fund", e.addr("buyer"))
        for v in e.chain.vaults.values():
            v["lamports"] = 10_000_000 + 1_531_680 - 1   # one lamport short of reward + rent
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))
        v = e.get("buyer", f"/api/tasks/{tid}")[1]
        self.assertEqual(v["payments"][0]["status"], "failed")
        self.assertNotEqual(v["payment_status"], "funded")

    def test_pause_switch_blocks_new_funding_but_never_settlement(self):
        e, tid = self.env, self.tid
        sig = e.chain.land(self.row(), "fund", e.addr("buyer"))
        os.environ["AXENQO_PAUSE_FUNDING"] = "1"
        try:
            s, body = e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))
            self.assertEqual(s, 409)
            self.assertIn("paused", body["error"])
            self.assertTrue(e.get("buyer", "/api/config")[1]["funding_paused"])
        finally:
            del os.environ["AXENQO_PAUSE_FUNDING"]
        # once resumed the same transaction is accepted, and a pause never blocks an exit from an existing vault
        self.assertEqual(e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=sig))[0], 200)
        os.environ["AXENQO_PAUSE_FUNDING"] = "1"
        try:
            rsig = e.chain.land(self.row(), "refund", e.addr("publisher"))
            self.assertEqual(e.post("publisher", f"/api/tasks/{tid}/payments", dict(kind="refund", signature=rsig))[0], 200)
        finally:
            del os.environ["AXENQO_PAUSE_FUNDING"]

    def test_open_vault_limit_stops_the_next_funding(self):
        e, tid = self.env, self.tid
        e.post("buyer", f"/api/tasks/{tid}/payments", dict(kind="fund", signature=e.chain.land(self.row(), "fund", e.addr("buyer"))))
        s, second = e.post("buyer", "/api/tasks", dict(agent=self.agent, brief="Plan a second launch for next month.", fund=True))
        self.assertEqual(s, 200)
        with db.read() as c:
            row = dict(c.execute("select * from tasks where id=?", (second["id"],)).fetchone())
        sig = e.chain.land(row, "fund", e.addr("buyer"))
        os.environ["AXENQO_MAX_OPEN_VAULTS"] = "1"
        try:
            s, body = e.post("buyer", f"/api/tasks/{second['id']}/payments", dict(kind="fund", signature=sig))
            self.assertEqual(s, 409)
            self.assertIn("limit", body["error"])
            os.environ["AXENQO_MAX_OPEN_VAULTS"] = "2"
            self.assertEqual(e.post("buyer", f"/api/tasks/{second['id']}/payments", dict(kind="fund", signature=sig))[0], 200)
        finally:
            del os.environ["AXENQO_MAX_OPEN_VAULTS"]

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

    def test_network_label_follows_the_server_and_old_snapshots_read_correctly(self):
        e, body = self.env, dict(agent=self.agent, brief="Plan a launch for the spring.", fund=True)
        old = e.post("buyer", "/api/tasks", body)[1]["id"]
        self.assertEqual(e.get("", f"/api/catalog/{self.agent}")[1]["network"], "devnet")
        self.assertEqual(e.get("buyer", f"/api/tasks/{old}")[1]["terms"]["network"], "devnet")
        with mock.patch.object(config, "NETWORK", "mainnet"):
            new = e.post("buyer", "/api/tasks", body)[1]["id"]
            draft = e.post("buyer", "/api/tasks", dict(kind="open", title="Launch plan", summary="A dated plan for our spring launch.",
                                                       brief="Plan a launch for the spring.", deliverable="A dated plan", fund=True))[1]["id"]
            free = e.post("buyer", "/api/tasks", dict(agent="relay", brief="Plan a launch for the spring."))[1]["id"]
            agents = {a["id"]: a["network"] for a in e.get("", "/api/catalog")[1]["agents"]}
            self.assertEqual((agents[self.agent], agents["relay"]), ("mainnet", ""))
            for tid in (old, new, draft):
                self.assertEqual(e.get("buyer", f"/api/tasks/{tid}")[1]["terms"]["network"], "mainnet")
            self.assertEqual(e.get("buyer", f"/api/tasks/{free}")[1]["terms"]["network"], "")
        with db.read() as c:
            stored = {r["id"]: json.loads(r["terms_snapshot"])["network"] for r in c.execute("select id,terms_snapshot from tasks")}
        self.assertEqual((stored[new], stored[draft], stored[free]), ("mainnet", "mainnet", ""))


class NetworkSafety(unittest.TestCase):
    """Mainnet is opt-in, isolated and refuses to start unless every gate holds. These run in a clean subprocess because the network is read at import time."""

    def probe(self, env, code="from axenqo import config; import json; print(json.dumps(dict(net=config.NETWORK, db=config.db_path().name, program=config.program(), problems=config.mainnet_problems())))"):
        import subprocess
        base = {k: v for k, v in os.environ.items() if not k.startswith("AXENQO_")}
        base.update(env, AXENQO_DATA_DIR=tempfile.mkdtemp())
        out = subprocess.run([sys.executable, "-I", "-B", "-c", "import sys; sys.path.insert(0, %r); %s" % (str(ROOT), code)], env=base, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr[-400:])
        return json.loads(out.stdout.strip().splitlines()[-1])

    FULL = dict(AXENQO_NETWORK="mainnet", AXENQO_MAINNET_PROGRAM="3tVoNXvx59T3ozkZYQTXvMeur6tQYAmYqtfs1FgzVgDs", AXENQO_MAINNET_PROGRAM_SHA256="a" * 64,
                AXENQO_MAINNET_UPGRADE_AUTHORITY="none", AXENQO_MAINNET_AUDIT_REF="Audit 2027-01 (example)", AXENQO_MAINNET_RPC="https://rpc.example.org",
                AXENQO_ORIGIN="https://axenqo.example", AXENQO_MAX_OPEN_VAULTS="5")

    def test_devnet_is_the_default_and_unchanged(self):
        r = self.probe({})
        self.assertEqual((r["net"], r["db"], r["problems"]), ("devnet", "workspace.sqlite", []))

    def test_mainnet_with_no_configuration_lists_every_gate(self):
        r = self.probe({"AXENQO_NETWORK": "mainnet"})
        self.assertEqual((r["net"], r["db"]), ("mainnet", "workspace-mainnet.sqlite"))
        self.assertEqual(r["program"], "")
        self.assertGreaterEqual(len(r["problems"]), 7)

    def test_mainnet_complete_configuration_passes_and_ignores_devnet_settings(self):
        r = self.probe(dict(self.FULL, AXENQO_DEVNET_PROGRAM="11111111111111111111111111111112"))
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["program"], self.FULL["AXENQO_MAINNET_PROGRAM"])  # never the devnet program or receipt file

    def test_each_mainnet_gate_is_individually_enforced(self):
        for key, bad in [("AXENQO_MAINNET_PROGRAM", ""), ("AXENQO_MAINNET_PROGRAM_SHA256", "zz"), ("AXENQO_MAINNET_UPGRADE_AUTHORITY", ""),
                         ("AXENQO_MAINNET_AUDIT_REF", ""), ("AXENQO_MAINNET_RPC", "http://rpc.example.org"), ("AXENQO_MAINNET_RPC", "https://api.devnet.solana.com"),
                         ("AXENQO_ORIGIN", "http://axenqo.example"), ("AXENQO_MAX_OPEN_VAULTS", "0")]:
            cfg = dict(self.FULL); cfg[key] = bad
            if not bad:
                cfg.pop(key)
            self.assertTrue(self.probe(cfg)["problems"], f"{key}={bad!r} must block startup")

    def test_local_test_mode_allows_only_the_loopback_origin(self):
        local = {k: v for k, v in self.FULL.items() if k != "AXENQO_ORIGIN"}
        self.assertEqual(self.probe(dict(local, AXENQO_MAINNET_LOCAL_TEST="1"))["problems"], [])
        self.assertTrue(self.probe(local)["problems"], "without the flag a missing https origin must block")
        self.assertTrue(self.probe(dict(local, AXENQO_MAINNET_LOCAL_TEST="yes"))["problems"], "only the exact value 1 enables it")
        self.assertTrue(self.probe(dict(self.FULL, AXENQO_MAINNET_LOCAL_TEST="1"))["problems"], "a public origin must not be combined with local test")
        for gate in ("AXENQO_MAINNET_AUDIT_REF", "AXENQO_MAINNET_RPC", "AXENQO_MAINNET_PROGRAM_SHA256"):
            cfg = dict(local, AXENQO_MAINNET_LOCAL_TEST="1"); cfg.pop(gate)
            self.assertTrue(self.probe(cfg)["problems"], f"local test must keep the {gate} gate")
        self.assertEqual(self.probe(dict(AXENQO_NETWORK="devnet", AXENQO_MAINNET_LOCAL_TEST="1"))["problems"], [])

    def test_hosting_settings_default_to_loopback_and_never_combine_with_local_test(self):
        r = self.probe({}, "from axenqo import config; import json; print(json.dumps(dict(host=config.HOST, port=config.PORT, proxy=config.TRUST_PROXY)))")
        self.assertEqual((r["host"], r["port"], r["proxy"]), ("127.0.0.1", 8741, False))
        r = self.probe(dict(PORT="9123", AXENQO_HOST="0.0.0.0", AXENQO_TRUST_PROXY="1"), "from axenqo import config; import json; print(json.dumps(dict(host=config.HOST, port=config.PORT, proxy=config.TRUST_PROXY)))")
        self.assertEqual((r["host"], r["port"], r["proxy"]), ("0.0.0.0", 9123, True))
        local = {k: v for k, v in self.FULL.items() if k != "AXENQO_ORIGIN"}
        self.assertTrue(self.probe(dict(local, AXENQO_MAINNET_LOCAL_TEST="1", AXENQO_HOST="0.0.0.0"))["problems"], "local test must stay on loopback")
        self.assertEqual(self.probe(dict(self.FULL, AXENQO_HOST="0.0.0.0"))["problems"], [], "a hosted server with an https origin is allowed")

    def test_proxy_headers_are_believed_only_when_enabled(self):
        from axenqo import api
        h = {"X-Real-IP": "203.0.113.9", "X-Forwarded-Host": "axenqo.example", "Host": "internal:8080"}
        get = type("H", (), {"get": staticmethod(lambda k, d=None: h.get(k, d))})
        old = config.TRUST_PROXY
        try:
            config.TRUST_PROXY = False
            self.assertEqual((api.client_ip(get, "10.0.0.1"), api.request_host(get)), ("10.0.0.1", "internal:8080"))
            config.TRUST_PROXY = True
            self.assertEqual((api.client_ip(get, "10.0.0.1"), api.request_host(get)), ("203.0.113.9", "axenqo.example"))
            h["X-Real-IP"] = "not an ip; drop table"
            self.assertEqual(api.client_ip(get, "10.0.0.1"), "10.0.0.1")
            h["X-Forwarded-Host"] = "a.example, b.example"
            self.assertEqual(api.request_host(get), "internal:8080")
        finally:
            config.TRUST_PROXY = old

    def test_health_probe_is_open_and_touches_nothing(self):
        e = Env()
        try:
            self.assertEqual(e.get("", "/health"), (200, {"ok": True}))
        finally:
            e.close()

    def test_www_redirects_to_the_configured_origin(self):
        import http.client
        e = Env()
        try:
            port = e.httpd.server_port
            def get(host, path):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                c.request("GET", path, headers={"Host": host})
                r = c.getresponse()
                out = (r.status, r.getheader("Location"))
                c.close()
                return out
            self.assertEqual(get(f"www.127.0.0.1:{port}", "/index.html?a=1"), (301, e.base + "/index.html?a=1"))
            self.assertEqual(get(f"127.0.0.1:{port}", "/"), (200, None))
            self.assertEqual(get("www.other.example", "/"), (200, None))
        finally:
            e.close()

    def test_unknown_network_name_is_refused(self):
        import subprocess
        base = {k: v for k, v in os.environ.items() if not k.startswith("AXENQO_")}
        base["AXENQO_NETWORK"] = "mainnet-beta"
        out = subprocess.run([sys.executable, "-I", "-B", "-c", "import sys; sys.path.insert(0, %r); import axenqo.config" % str(ROOT)], env=base, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(out.returncode, 0)

    def test_database_bound_to_one_network_is_refused_by_the_other(self):
        d = pathlib.Path(tempfile.mkdtemp())
        old = config.DATA_DIR
        config.DATA_DIR = d
        try:
            db.init()
            with db.tx() as c:
                c.execute("update meta set value='mainnet' where key='network'")
            with self.assertRaises(RuntimeError):
                db.init()
        finally:
            config.DATA_DIR = old

    def test_wrong_cluster_is_refused_before_anything_is_used(self):
        real, real_program = payments.transport, config.program
        try:
            config.program = lambda: ""   # this check is about the cluster only
            payments.transport = lambda method, params=None: "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d" if method == "getGenesisHash" else None
            problems = payments.verify_cluster()   # this process runs on devnet, the endpoint says mainnet
            self.assertTrue(problems and "not Solana devnet" in problems[0], problems)
            payments.transport = lambda method, params=None: config.GENESIS_HASH["devnet"] if method == "getGenesisHash" else None
            self.assertEqual(payments.verify_cluster(), [])  # no program configured here, so only the cluster is checked
        finally:
            payments.transport, config.program = real, real_program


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
