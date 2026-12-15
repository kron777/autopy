"""Local approval client for an already running Codex thread. Python 3.10+."""
import argparse
import base64
import contextlib
import hashlib
import json
import os
import re
import select
import shlex
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

import autopy
from codex_approvals import ApprovalAdapter, CommandGrant, METHOD, RULE, choose, valid_prefix


class Hold(Exception):
    """Only fixed diagnostics, never server text or the command."""


def require(condition, reason):
    if not condition:
        raise Hold(reason)


def unique(pairs):
    pairs = list(pairs)
    result = dict(pairs)
    require(len(pairs) == len(result), "DUPLICATE_KEY")
    return result


@contextlib.contextmanager
def proxy(executable, cwd):
    with subprocess.Popen([executable, "app-server", "proxy"], cwd=cwd, bufsize=0,
                          stdin=-1, stdout=-1, stderr=subprocess.DEVNULL) as child:
        try:
            yield Wire(child.stdout.fileno(), child.stdin.fileno())
        finally:
            child.stdin.close()
            try:
                child.wait(.5)
            except subprocess.TimeoutExpired:
                child.terminate()
                try:
                    child.wait(1)
                except subprocess.TimeoutExpired:
                    child.kill()


class Wire:
    """Bounded WebSocket client over local proxy file descriptors."""
    limit = 16 * 1024 * 1024

    def __init__(self, source, sink):
        self.source, self.sink = source, sink
        self.data = bytearray()
        for fd in {source, sink}:
            os.set_blocking(fd, False)
        key = base64.b64encode(os.urandom(16))
        self.send(b"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
                  b"Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                  b"Sec-WebSocket-Key: " + key + b"\r\n\r\n")
        end = time.monotonic() + 6
        while b"\r\n\r\n" not in self.data:
            require(len(self.data) < 16384, "HEADERS")
            self.fill(end)
        n = self.data.index(b"\r\n\r\n")
        require(n < 16384, "HEADERS")
        lines = self.take(n + 4, end)[:-4].split(b"\r\n")
        require(lines[0].split()[:2] == [b"HTTP/1.1", b"101"], "UPGRADE")
        fields = unique((k.strip().lower(), v.strip()) for k, _, v in
                        (line.partition(b":") for line in lines[1:]))
        token = hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()
        require(fields.get(b"sec-websocket-accept") == base64.b64encode(token)
                and fields.get(b"upgrade", b"").lower() == b"websocket"
                and b"upgrade" in [s.strip() for s in fields.get(b"connection", b"").lower().split(b",")]
                and not {b"sec-websocket-extensions", b"sec-websocket-protocol"}.intersection(fields),
                "BAD_UPGRADE")

    def send(self, data):
        end = time.monotonic() + 4
        while data:
            require(select.select([], [self.sink], [], max(0, end-time.monotonic()))[1],
                    "WRITE_TIMEOUT")
            n = os.write(self.sink, data)
            require(n > 0, "PROXY_CLOSED")
            data = data[n:]

    def fill(self, end):
        require(time.monotonic() < end and select.select(
            [self.source], [], [], max(0, end-time.monotonic()))[0], "READ_TIMEOUT")
        part = os.read(self.source, 65536)
        require(part, "PROXY_CLOSED")
        self.data.extend(part)

    def take(self, n, end):
        while len(self.data) < n:
            self.fill(end)
        result = bytes(self.data[:n])
        del self.data[:n]
        return result

    def frame(self, op, raw):
        n = len(raw)
        require(n < 65536, "OVERSIZE_SEND")
        mask = os.urandom(4)
        size = bytes([128+n]) if n < 126 else b"\xfe" + struct.pack("!H", n)
        self.send(bytes([128+op]) + size + mask +
                  bytes(x ^ mask[i % 4] for i, x in enumerate(raw)))

    def write(self, obj):
        self.frame(1, json.dumps(obj, allow_nan=False).encode())

    def ready(self, seconds):
        return bool(self.data or select.select([self.source], [], [], seconds)[0])

    def read(self, end):
        raw = bytearray()
        first = True
        while True:
            a, b = self.take(2, end)
            fin, op = a & 128, a & 15
            require(not (a & 112 or b & 128), "BAD_FRAME")
            if op >= 8:
                require(fin and b <= 125 and op in (9, 10), "CONTROL_OR_CLOSE")
                payload = self.take(b, end)
                if op == 9:
                    self.frame(10, payload)
                continue
            require(op == (1 if first else 0), "NOT_TEXT")
            first = False
            n = b if b < 126 else int.from_bytes(self.take(2 if b == 126 else 8, end), "big")
            require(len(raw)+n <= self.limit, "OVERSIZE_READ")
            raw.extend(self.take(n, end))
            if fin:
                obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
                require(type(obj) is dict, "BAD_MESSAGE")
                return obj


def variants(command):
    # Compare the exact displayed wire string. Never evaluate a shell or drop arguments.
    result = {command}
    if re.fullmatch(r"[a-zA-Z0-9_./:@%=+-]+(?: [a-zA-Z0-9_./:@%=+-]+)*", command):
        for shell in ("/bin/bash", "/usr/bin/bash", "/bin/sh", "/usr/bin/sh"):
            for flag in ("-lc", "-c"):
                arg = command if " " not in command else "'" + command + "'"
                result.add(f"{shell} {flag} {arg}")
    return result


def matches_command(command, tokens):
    """Check a proposed prefix against argv or one common Codex shell wrapper."""
    if not valid_prefix(tokens):
        return False
    try:
        argv = shlex.split(command)
        if argv[:len(tokens)] == tokens:
            return True
        if (len(argv) == 3 and Path(argv[0]).name in {"bash", "sh", "zsh", "dash"}
                and argv[1] in ("-c", "-lc")):
            return shlex.split(argv[2])[:len(tokens)] == tokens
    except ValueError:
        pass
    return False


class Live:
    def __init__(self, wire, thread, cwd, guard, policy, log=print, title=None, *,
                 answer_mode="scoped"):
        require(answer_mode in ("scoped", "yes-all", "yes"), "INVALID_MODE")
        self.answer_mode = answer_mode
        self.review_reason = ""
        self.wire, self.thread, self.cwd = wire, thread, str(cwd)
        self.guard, self.policy, self.log, self.title = guard, policy, log, title
        self.serial = 0
        self.requests = {}
        self.sent = {}
        self.receipts = {}
        self.follow = {}
        self.turn = None
        self.attached = False
        self.adapter = ApprovalAdapter(autopy, self)
        self.rpc("initialize", clientInfo={"name": "autopy_local", "version": "1.0"},
                 capabilities={"experimentalApi": True})
        wire.write({"method": "initialized", "params": {}})

    def event(self, obj):
        method, p = obj.get("method"), obj.get("params")
        if type(p) is not dict or p.get("threadId") != self.thread:
            return
        if "id" in obj:
            key = obj["id"]
            require(type(key) in (str, int) and
                    self.requests.get(key, obj) == obj, "AMBIGUOUS_REQUEST")
            self.requests[key] = obj
        elif method == "serverRequest/resolved":
            key = p.get("requestId")
            require(type(key) in (str, int), "BAD_RESOLUTION")
            self.requests.pop(key, None)
            if key in self.sent:
                action = self.sent.pop(key)
                self.receipts[action] = autopy.digest(action.proof, method, p)
                self.log("REQUEST_CLEARED", action.job[:12])
        elif method == "item/completed":
            item = p.get("item", {})
            pair = p.get("turnId"), item.get("id")
            if item.get("type") == "commandExecution" and pair in self.follow:
                job = self.follow.pop(pair)
                code = item.get("exitCode")
                ok = item.get("status") == "completed" and type(code) is int and code == 0
                self.log("COMMAND_OK" if ok else "COMMAND_NOT_SUCCESSFUL", job)
        elif method == "turn/completed":
            turn = p.get("turn", {}).get("id")
            for pair in list(self.follow):
                if pair[0] == turn:
                    self.log("TURN_ENDED_COMMAND_UNVERIFIED", self.follow.pop(pair))
            for key, req in list(self.requests.items()):
                if req["params"].get("turnId") == turn:
                    del self.requests[key]

    def pump(self, wait=0):
        end = time.monotonic() + wait + 6
        while self.wire.ready(wait):
            require(time.monotonic() < end, "BUSY")
            self.event(self.wire.read(end))
            wait = 0

    def rpc(self, method, **params):
        self.serial += 1
        key = "ap-" + str(self.serial)
        self.wire.write(dict(method=method, id=key, params=params))
        end = time.monotonic()+8
        while time.monotonic() < end:
            msg = self.wire.read(end)
            if "method" in msg:
                self.event(msg)
            elif msg.get("id") == key:
                require("result" in msg and "error" not in msg, "RPC_" + method.upper().replace("/", "_"))
                return msg["result"]
        raise Hold("TIMEOUT")

    def verify(self, thread):
        require(thread.get("id") == self.thread and thread.get("cwd") == self.cwd
                and thread.get("ephemeral") is False
                and (self.title is None or thread.get("name") == self.title), "WRONG_TARGET")
        status = thread["status"]
        return status.get("type") == "active" and status.get("activeFlags") == ["waitingOnApproval"]

    def waiting(self):
        self.guard()
        return self.verify(self.rpc("thread/read", threadId=self.thread, includeTurns=False)["thread"])

    def goal_ok(self):
        goal = self.rpc("thread/goal/get", threadId=self.thread)["goal"]
        return goal is None or goal.get("status") == "complete"

    def check_turn(self):
        turns = self.rpc("thread/turns/list", threadId=self.thread, sortDirection="desc",
                         limit=1, itemsView="notLoaded")["data"]
        if len(turns) != 1 or turns[0]["status"] != "inProgress" or turns[0].get("error"):
            return None
        return turns[0]["id"]

    def poll(self, controller):
        self.guard()
        self.pump()
        if controller.pending():
            result = controller.step(self.adapter)
            if result.state == "CONFIRMED":
                self.receipts.clear()
            return result.state
        if not self.waiting():
            return "WATCHING"
        if not self.goal_ok():
            return "GOAL_HELD"
        if not self.attached:
            self.guard()
            info = self.rpc("thread/resume", threadId=self.thread, excludeTurns=True)
            require(info["approvalsReviewer"] == "user" and info["cwd"] == self.cwd,
                    "REVIEWER_OR_CWD_CHANGED")
            self.attached = True
            if not self.verify(info["thread"]):
                return "WATCHING"
        self.turn = self.check_turn()
        self.pump()
        if not self.requests:
            return "WAIT_REQUEST"
        self.review_reason = ""
        if self.turn is None or len(self.requests) != 1:
            self.review_reason = "NO_CURRENT_TURN" if self.turn is None else "MULTIPLE_REQUESTS"
            return "NEEDS_REVIEW"
        if self.pending().get("method") != METHOD:
            self.review_reason = "NOT_COMMAND_APPROVAL"
        return controller.step(self.adapter).state

    def locked(self):
        # One synchronous consumer, under the engine's process-wide ledger lock.
        return contextlib.nullcontext()

    def pending(self):
        return next(iter(self.requests.values())) if len(self.requests) == 1 else None

    def grant_for(self, request):
        self.guard()
        p = request["params"]
        if (request.get("method") != METHOD or self.turn is None
                or p.get("threadId") != self.thread or p.get("turnId") != self.turn
                or p.get("cwd") != self.cwd or p.get("environmentId") not in (None, "local")
                or p.get("approvalId") is not None or p.get("kind", "command") != "command"
                or not isinstance(p.get("command"), str)
                or type(p.get("startedAtMs")) is not int or p["startedAtMs"] <= 0):
            self.review_reason = "CHECK_TARGET_OR_COMMAND_KIND"
            return None
        if any(p.get(name) is not None for name in (
                "networkApprovalContext", "additionalPermissions", "proposedNetworkPolicyAmendments")):
            self.review_reason = "SEPARATE_PERMISSIONS"
            return None
        self.review_reason = "CHECK_OFFERED_CHOICES"
        multiline = False
        if self.answer_mode == "scoped":
            rule = self.policy.get(p["command"])
            if rule is None:
                self.review_reason = "COMMAND_OUTSIDE_LIST"
                return None
        else:
            rule = ()
            prefix = p.get("proposedExecpolicyAmendment")
            options = p.get("availableDecisions")
            if type(options) is list and any(type(opt) is dict and RULE in opt for opt in options):
                multiline = valid_prefix(prefix) and any(not t.isprintable() for t in prefix)
                if ((self.answer_mode == "yes-all" or multiline)
                        and not matches_command(p["command"], prefix)):
                    self.review_reason = "CHECK_PROPOSED_PREFIX"
                    return None
                if multiline:
                    self.review_reason = "CHECK_ONE_TIME_OFFER"
                elif self.answer_mode == "yes-all":
                    rule = tuple(prefix)
        return CommandGrant(self.thread, self.turn, p.get("itemId"), self.cwd, p["command"],
                            rule, allow_session=self.answer_mode == "yes-all" and not multiline,
                            environment_id=p.get("environmentId"), multiline_once=multiline)

    def respond(self, response, action):
        if not self.waiting() or not self.goal_ok() or self.check_turn() != self.turn:
            raise autopy.NotStarted()
        self.pump()
        req = self.pending()
        if req is None or req["id"] != response["id"] or req.get("method") != METHOD:
            raise autopy.NotStarted()
        grant = self.grant_for(req)
        if (choose(req, grant) != response["result"]
                or autopy.digest(req, response["result"]) != action.proof):
            raise autopy.NotStarted()
        self.guard()
        self.wire.write(response)
        self.sent[req["id"]] = action
        self.follow[(self.turn, req["params"]["itemId"])] = action.job[:12]
        decision = response["result"]["decision"]
        label = ("YES_RULE" if isinstance(decision, dict) else
                 "YES_SESSION" if decision == "acceptForSession" else "YES_ONCE")
        if grant.multiline_once:
            self.log("MULTILINE_RULE_NOT_SAVED", action.job[:12])
        self.log(label, action.job[:12])

    def receipt(self, action):
        return self.receipts.get(action)


def policy_for(once, remember):
    policy = {}
    for command in once:
        require(command and command.isprintable(), "BAD_EXACT_COMMAND")
        policy.update(dict.fromkeys(variants(command), ()))
    for command in remember:
        require(re.fullmatch(r"[a-zA-Z0-9_./:@%=+-]+(?: [a-zA-Z0-9_./:@%=+-]+)*", command),
                "BAD_RULE")
        policy.update(dict.fromkeys(variants(command), tuple(command.split())))
    return policy


def report(*fields):
    print(time.strftime("%H:%M:%S"), "|", *fields, flush=True)


def serve(exe, thread, cwd, root, policy, guard, title=None, check=False, *, answer_mode="scoped"):
    """No submission after a lost response. Never create a new thread or turn."""
    guard()
    if check:
        with proxy(exe, cwd) as channel:
            client = Live(channel, thread, cwd, guard, {}, report, title)
            report("TARGET_VERIFIED", "APPROVAL_WAITING" if client.waiting() else "NO_APPROVAL_FLAG")
        return
    require(policy or answer_mode in ("yes-all", "yes"), "NO_AUTHORISED_COMMANDS")
    with autopy.session(root, ApprovalAdapter.namespace) as ctrl:
        previous, last = None, 0
        while True:
            ctrl.stopped()
            guard()
            if ctrl.pending():
                raise Hold("UNRESOLVED_DELIVERY_NO_RETRY")
            try:
                with proxy(exe, cwd) as channel:
                    live = Live(channel, thread, cwd, guard, policy, report, title,
                                answer_mode=answer_mode)
                    while True:
                        ctrl.stopped()
                        state = live.poll(ctrl)
                        reason = live.review_reason if state == "NEEDS_REVIEW" else ""
                        if (state, reason) != previous or time.monotonic() - last >= 60:
                            hint = ""
                            if reason == "CHECK_PROPOSED_PREFIX":
                                hint = "Cannot match the proposed rule. Review the command in Codex."
                            elif reason == "CHECK_ONE_TIME_OFFER":
                                hint = "No unambiguous one-time choice. Review in Codex."
                            elif state in ("WAIT_REQUEST", "NEEDS_REVIEW", "GOAL_HELD"):
                                hint = "Check original Codex window"
                            report(state if state != "CONFIRMED" else "RESOLUTION_RECORDED",
                                   reason, hint)
                            previous, last = (state, reason), time.monotonic()
                        if state in ("CONFLICT", "DELIVERY_UNCERTAIN"):
                            raise Hold(state)
                        live.pump(0.3 if ctrl.pending() else 2)
            except (OSError, Hold) as exc:
                if ctrl.pending():
                    raise Hold("UNRESOLVED_DELIVERY_NO_RETRY") from exc
                if isinstance(exc, Hold) and str(exc) not in {
                    "CONTROL_OR_CLOSE", "PROXY_CLOSED", "TIMEOUT", "READ_TIMEOUT", "WRITE_TIMEOUT"
                }:
                    raise
                report("RECONNECTING", "No retry of a submitted action")
                time.sleep(5)


def main(target=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="check target only")
    mode.add_argument("--run", action="store_true", help="enable scoped responses")
    answers = parser.add_mutually_exclusive_group()
    answers.add_argument("--yes-all", "-y", dest="answer_mode", action="store_const",
                         const="yes-all", help="all eligible commands: save offered prefix, else session, else once")
    answers.add_argument("--yes", "-yes", dest="answer_mode", action="store_const",
                         const="yes", help="all eligible commands: approve individually without saving rules")
    parser.set_defaults(answer_mode="scoped")
    parser.add_argument("--once-command", action="append", default=[],
                        help="allow this exact command per invocation without saving a Codex rule")
    parser.add_argument("--remember", action="append", default=[],
                        help="also allow a matching persistent prefix including future trailing arguments")
    if target is None:
        parser.add_argument("--thread", required=True)
        parser.add_argument("--cwd", required=True, type=Path)
    args = parser.parse_args()
    if args.answer_mode != "scoped" and (args.check or args.once_command or args.remember):
        parser.error("Use --yes-all or --yes with --run and without command lists")
    os.umask(0o077)
    try:
        if target is None:
            cwd = args.cwd.resolve(strict=True)
            require(cwd.is_dir() and args.thread.strip(), "CHECK_TARGET")
            exe = shutil.which("codex")
            require(exe and Path(exe).is_absolute(), "CODEX_UNAVAILABLE")
            root = Path.home()/".local/state/autopy-approvals"
            def guard():
                if any(os.path.lexists(d/k) for d in (cwd, root)
                       for k in ("STOP", "PAUSE")):
                    raise autopy.Pause()
            profile = exe, args.thread, cwd, root, guard, None
        else:
            profile = target(args)
        exe, thread, cwd, root, guard, title = profile
        if args.run and args.answer_mode == "scoped":
            report("APPROVAL CLIENT", len(args.once_command), "one-time commands,",
                   len(args.remember), "authorised persistent prefixes")
        elif args.run:
            report("APPROVAL CLIENT", args.answer_mode.upper(), "all eligible local commands in this thread")
            if args.answer_mode == "yes-all":
                report("Matching prefixes may affect future commands in other threads.")
        if args.run:
            report("Other prompts stay in Codex. Ctrl+C detaches. Saved rules persist.")
        serve(exe, thread, cwd, root, policy_for(args.once_command, args.remember),
              guard, title, args.check, answer_mode=args.answer_mode)
    except (KeyboardInterrupt, autopy.Pause):
        report("STOPPED")
    except BlockingIOError:
        report("CONTROLLER_BUSY")
        return 2
    except Hold as exc:
        report("HELD", str(exc))
        return 2
    except Exception as exc:
        report("CHECK_FAILED", type(exc).__name__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
