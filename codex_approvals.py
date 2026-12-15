"""Opt-in command decision helper for trusted AutoPy adapters.

The client that owns the pending request is responsible for authorisation,
exclusive delivery and readback. This module has no transport or UI access.
"""
from dataclasses import dataclass

METHOD = "item/commandExecution/requestApproval"
RULE = "acceptWithExecpolicyAmendment"


@dataclass(frozen=True)
class CommandGrant:
    """Trusted scope supplied independently of a pending request.

    Allow one invocation. A rule prefix also authorises future matching
    commands, including commands with extra trailing arguments.
    """
    thread_id: str
    turn_id: str
    item_id: str
    cwd: str
    command: str
    rule_prefix: tuple[str, ...] = ()
    allow_session: bool = False
    approval_id: str | None = None
    environment_id: str | None = None
    multiline_once: bool = False


def valid_prefix(tokens):
    """Allow script whitespace for comparison, never for a saved rule."""
    return (type(tokens) is list and bool(tokens)
            and all(type(t) is str and t.strip()
                    and t.translate({9: None, 10: None, 13: None}).isprintable()
                    for t in tokens))


def choose(request, grant):
    """Return an offered approval result or None for manual handling.

    Prefer the explicitly granted matching rule, then an authorised session
    decision, then one-time acceptance. Never interpret prompt text or keys.
    """
    if type(grant) is not CommandGrant or type(request) is not dict:
        return None
    if request.get("method") != METHOD or type(request.get("id")) not in (str, int):
        return None
    if request["id"] == "" or "result" in request or "error" in request:
        return None
    p = request.get("params")
    if type(p) is not dict or p.get("kind", "command") != "command":
        return None
    fields = {"threadId": grant.thread_id, "turnId": grant.turn_id,
              "itemId": grant.item_id, "cwd": grant.cwd, "command": grant.command}
    if any(type(v) is not str or not v.strip() or p.get(k) != v for k, v in fields.items()):
        return None
    for k, value in (("approvalId", grant.approval_id), ("environmentId", grant.environment_id)):
        if value is not None and (type(value) is not str or not value):
            return None
        if p.get(k) != value:
            return None
    if any(p.get(k) is not None for k in ("additionalPermissions", "networkApprovalContext",
                                          "proposedNetworkPolicyAmendments")):
        return None
    options = p.get("availableDecisions")
    if type(options) is not list or not options:
        return None

    seen = set()
    prefix = None
    for choice in options:
        if type(choice) is str and choice in ("accept", "acceptForSession", "decline", "cancel"):
            name = choice
        elif type(choice) is dict and set(choice) == {RULE}:
            name = RULE
            rule = choice[RULE]
            if type(rule) is not dict or set(rule) != {"execpolicy_amendment"}:
                return None
            tokens = rule["execpolicy_amendment"]
            if not valid_prefix(tokens):
                return None
            if p.get("proposedExecpolicyAmendment") != tokens:
                return None
            prefix = tuple(tokens)
        else:
            return None
        if name in seen:
            return None
        seen.add(name)

    if prefix and not all(t.isprintable() for t in prefix):
        if grant.multiline_once is True and "accept" in seen:
            return {"decision": "accept"}
        return None
    if prefix and prefix == grant.rule_prefix:
        return {"decision": {RULE: {"execpolicy_amendment": list(prefix)}}}
    if grant.allow_session is True and "acceptForSession" in seen:
        return {"decision": "acceptForSession"}
    if "accept" in seen:
        return {"decision": "accept"}
    return None


class ApprovalAdapter:
    """Drive one trusted app-server client's approval queue through AutoPy.

    The client provides locked(), pending(), grant_for(request), respond()
    and receipt(). Its authorisation checks must also enforce local holds.
    """

    namespace = "codex-command-decisions"

    def __init__(self, api, client):
        self.api = api
        self.client = client

    def _read(self):
        request = self.client.pending()
        if request is None:
            return self.api.Frame("IDLE"), None
        if type(request) is not dict or request.get("method") != METHOD:
            return self.api.Frame("NEEDS_REVIEW"), None
        result = choose(request, self.client.grant_for(request))
        if result is None:
            return self.api.Frame("NEEDS_REVIEW"), None
        p = request["params"]
        # A reconnect may give the same callback a different RPC identifier.
        job = self.api.digest(p["threadId"], p["turnId"], p["itemId"], p.get("approvalId"))
        action = self.api.Action(job, "RESPOND", self.api.digest(request, result))
        response = {"id": request["id"], "result": result}
        return self.api.Frame("READY", job, action), response

    def observe(self):
        with self.client.locked():
            return self._read()[0]

    def perform(self, action):
        with self.client.locked():
            frame, response = self._read()
            if frame.action != action or response is None:
                raise self.api.NotStarted()
            self.client.respond(response, action)

    def reconcile(self, action):
        with self.client.locked():
            return self.client.receipt(action)
