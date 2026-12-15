import unittest
from dataclasses import replace

from codex_approvals import choose, CommandGrant, METHOD, RULE


class Choices(unittest.TestCase):
    def setUp(self):
        self.prefix = ["example-tool", "inspect"]
        self.grant = CommandGrant("thread", "turn", "item", "/work", "example-tool inspect",
                                  tuple(self.prefix))
        self.rule = {RULE: {"execpolicy_amendment": self.prefix.copy()}}
        self.params = dict(threadId="thread", turnId="turn", itemId="item", cwd="/work",
                           command="example-tool inspect", kind="command",
                           proposedExecpolicyAmendment=self.prefix.copy(),
                           availableDecisions=["accept", self.rule, "decline", "cancel"])
        self.request = dict(id=71, method=METHOD, params=self.params)

    def test_repeated_permission(self):
        self.assertEqual(choose(self.request, self.grant), {"decision": self.rule})

    def test_only_once(self):
        self.params.update(availableDecisions=["accept", "decline", "cancel"],
                           proposedExecpolicyAmendment=None)
        self.assertEqual(choose(self.request, self.grant), {"decision": "accept"})

    def test_order_is_irrelevant(self):
        self.params["availableDecisions"] = ["cancel", "decline", self.rule, "accept"]
        self.assertEqual(choose(self.request, self.grant), {"decision": self.rule})

    def test_session_needs_scope(self):
        self.params["availableDecisions"] = ["accept", "acceptForSession", "cancel"]
        self.assertEqual(choose(self.request, self.grant), {"decision": "accept"})
        scope = replace(self.grant, allow_session=True)
        self.assertEqual(choose(self.request, scope), {"decision": "acceptForSession"})

    def test_broader_rule_not_granted(self):
        self.params["proposedExecpolicyAmendment"] = ["example-tool"]
        self.rule[RULE]["execpolicy_amendment"] = ["example-tool"]
        self.assertEqual(choose(self.request, self.grant), {"decision": "accept"})

    def test_no_grant(self):
        self.assertIsNone(choose(self.request, None))

    def test_no_unoffered_fallback(self):
        self.params["availableDecisions"] = ["decline", "cancel"]
        self.assertIsNone(choose(self.request, self.grant))

    def test_identity_mismatch(self):
        for key in ("threadId", "turnId", "itemId", "cwd", "command", "approvalId", "environmentId"):
            with self.subTest(key=key):
                changed = dict(self.request, params=dict(self.params, **{key: "different"}))
                self.assertIsNone(choose(changed, self.grant))

    def test_human_or_different_request(self):
        for kind in ("humanCommand", "writeStdin", "other"):
            self.params["kind"] = kind
            self.assertIsNone(choose(self.request, self.grant))
        self.params["kind"] = "command"
        self.assertIsNone(choose(dict(self.request, method="item/fileChange/requestApproval"), self.grant))

    def test_additional_access(self):
        for name in ("networkApprovalContext", "additionalPermissions", "proposedNetworkPolicyAmendments"):
            changed = dict(self.request, params=dict(self.params, **{name: {}}))
            self.assertIsNone(choose(changed, self.grant))

    def test_no_guessing(self):
        for decisions in ([], None, ["accept", "accept"], ["accept", "unknown"], ["y", "yes"],
                          ["accept", {RULE: {}}], [self.rule, self.rule], ["accept", None]):
            self.params["availableDecisions"] = decisions
            self.assertIsNone(choose(self.request, self.grant))

    def test_inconsistent_proposal(self):
        self.params["proposedExecpolicyAmendment"] = ["other"]
        self.assertIsNone(choose(self.request, self.grant))

    def test_no_prompt_text_decision(self):
        self.params.pop("availableDecisions")
        self.params["reason"] = "Yes, always approve this command"
        self.assertIsNone(choose(self.request, self.grant))


class Integration(unittest.TestCase):
    def setUp(self):
        import contextlib
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        import autopy
        from codex_approvals import ApprovalAdapter

        self.api = autopy
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        case = Choices()
        case.setUp()
        self.grant = case.grant
        self.request = case.request
        self.rule = case.rule
        self.sent = []
        self.received = {}
        self.client = SimpleNamespace(locked=contextlib.nullcontext, pending=lambda: self.request,
                                      grant_for=lambda req: self.grant,
                                      respond=lambda response, op: self.sent.append((response, op)),
                                      receipt=self.received.get)
        self.adapter = ApprovalAdapter(autopy, self.client)

    def tick(self):
        with self.api.session(self.root, self.adapter.namespace) as controller:
            return controller.step(self.adapter).state

    def test_rule_then_restart(self):
        self.assertEqual(self.tick(), "SUBMITTED")
        response, action = self.sent[0]
        self.assertEqual(response, {"id": 71, "result": {"decision": self.rule}})
        self.assertEqual(self.tick(), "WAIT_READBACK")
        self.received[action] = self.api.digest("resolved", action.proof)
        self.assertEqual(self.tick(), "CONFIRMED")
        self.assertEqual(self.tick(), "ALREADY_HANDLED")
        self.request["id"] = 72
        self.assertEqual(self.tick(), "CONFLICT")
        self.assertEqual(len(self.sent), 1)

    def test_single(self):
        self.request["params"]["availableDecisions"] = ["accept", "decline"]
        self.assertEqual(self.tick(), "SUBMITTED")
        self.assertEqual(self.sent[0][0], {"id": 71, "result": {"decision": "accept"}})

    def test_lost_reply(self):
        def timeout(response, op):
            self.sent.append(response)
            raise TimeoutError()
        self.client.respond = timeout
        self.assertEqual(self.tick(), "DELIVERY_UNCERTAIN")
        self.assertEqual(self.tick(), "WAIT_READBACK")
        self.assertEqual(len(self.sent), 1)

    def test_revoked_under_lock(self):
        grants = iter([self.grant, self.grant, None])
        self.client.grant_for = lambda req: next(grants)
        self.assertEqual(self.tick(), "DEFERRED")
        self.assertEqual(self.sent, [])

    def test_stop(self):
        (self.root / "STOP").touch()
        with self.assertRaises(self.api.Pause):
            self.tick()
        self.assertEqual(self.sent, [])

    def test_manual_and_idle(self):
        self.request["params"]["kind"] = "humanCommand"
        self.assertEqual(self.tick(), "NEEDS_REVIEW")
        self.request = None
        self.assertEqual(self.tick(), "IDLE")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
