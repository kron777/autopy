"""Exercise real local Codex approval layouts in temporary accounts.

Only a fixture provider on loopback supplies model responses. The app server
is private to a temporary directory. Never attach to a personal thread.
"""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import shlex
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

import autopy
from codex_live import Hold, Live, Wire, require


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != self.server.route + "/responses":
            return self.send_error(404)
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size < 8000000:
            return self.send_error(400)
        data = json.loads(self.rfile.read(size))
        outputs = [i for i in data["input"] if i.get("type") == "function_call_output"
                   and i.get("call_id") == "fixture-print"]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(name, **params):
            raw = json.dumps(dict(type=name, **params))
            self.wfile.write(f"event: {name}\ndata: {raw}\n\n".encode())

        event("response.created", response={"id": "fixture"})
        if outputs:
            self.server.result = outputs[-1]["output"]
            item = dict(type="message", role="assistant", id="end",
                        content=[dict(type="output_text", text="End of fixture")])
        else:
            argv = ["/usr/bin/printf", "AUTOPY_OK\n" if self.server.multiline else "AUTOPY_OK"]
            args = dict(cmd=shlex.join(argv))
            if self.server.rule:
                args.update(sandbox_permissions="require_escalated",
                            justification="Print the local test marker",
                            prefix_rule=argv)
            item = dict(type="function_call", call_id="fixture-print", name="exec_command",
                        arguments=json.dumps(args))
        event("response.output_item.done", item=item)
        event("response.completed", response=dict(id="fixture", output=[], status="completed"))


@contextlib.contextmanager
def isolated(exe, temp, env):
    sock = temp/"codex.sock"
    with subprocess.Popen([exe, "app-server", "--listen", "unix://"+str(sock)],
                          cwd=temp, env=env, stdin=-3, stdout=-3, stderr=-3) as child:
        try:
            for _ in range(100):
                require(child.poll() is None, "CHECK_ISOLATED_SERVER")
                if sock.exists():
                    break
                time.sleep(.05)
            require(sock.exists(), "SERVER_START_TIMEOUT")

            @contextlib.contextmanager
            def connect():
                with subprocess.Popen([exe, "app-server", "proxy", "--sock", str(sock)],
                                      cwd=temp, env=env, stdin=-1, stdout=-1,
                                      stderr=-3, bufsize=0) as proxy:
                    try:
                        yield Wire(proxy.stdout.fileno(), proxy.stdin.fileno())
                    finally:
                        proxy.kill()
            yield connect
        finally:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()


def trial(rule, launch=isolated, *, multiline=False):
    save = rule and not multiline
    label = "YES_RULE" if save else "YES_ONCE"
    exe = shutil.which("codex")
    require(exe and Path(exe).is_absolute(), "CODEX_UNAVAILABLE")
    with tempfile.TemporaryDirectory(prefix="ap-", dir=Path.home()) as base, \
            ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as http:
        temp = Path(base)
        work, home = temp/"work", temp/"home"
        work.mkdir()
        home.mkdir()
        http.route, http.rule, http.result = "/"+os.urandom(16).hex(), rule, ""
        http.multiline = multiline
        config = f'''
project_doc_max_bytes = 0
model = "gpt-5.2"
model_provider = "fixture"
[model_providers.fixture]
name = "fixture"
base_url = "http://127.0.0.1:{http.server_port}{http.route}"
wire_api = "responses"
requires_openai_auth = false
[projects.{json.dumps(str(work))}]
trust_level = "trusted"
'''
        (home/"config.toml").write_text(config)
        rules = home/"rules/default.rules"
        if not rule:
            rules.parent.mkdir()
            rules.write_text('prefix_rule(pattern=["/usr/bin/printf"], decision="prompt")\n')
        env = dict(HOME=str(home), CODEX_HOME=str(home), PATH=os.environ["PATH"], LANG="C.UTF-8")
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with launch(exe, temp, env) as connect, connect() as first:
                owner = Live(first, "", work, lambda: None, {})
                tid = owner.rpc("thread/start", cwd=str(work), approvalPolicy="on-request",
                                sandbox="read-only", approvalsReviewer="user")["thread"]["id"]
                owner.thread = tid
                owner.rpc("turn/start", threadId=tid, input=[dict(type="text", text="Fixture")])
                end = time.monotonic()+20
                while not owner.requests and time.monotonic() < end:
                    owner.pump(.2)
                require(len(owner.requests) == 1, "NO_FIXTURE_REQUEST")
                params = owner.pending()["params"]
                choices = params["availableDecisions"]
                require("accept" in choices and any(isinstance(c, dict) and
                        "acceptWithExecpolicyAmendment" in c for c in choices) == rule, "CHOICES")
                if multiline:
                    require(params.get("proposedExecpolicyAmendment") ==
                            ["/usr/bin/printf", "AUTOPY_OK\n"], "MULTILINE_OFFER")
                events = []
                with connect() as second, autopy.session(temp/"state", owner.adapter.namespace) as ctrl:
                    client = Live(second, tid, work, lambda: None, {},
                                  lambda event, key: events.append(event), answer_mode="yes-all")
                    end = time.monotonic()+20
                    while time.monotonic() < end:
                        state = client.poll(ctrl)
                        if state == "CONFIRMED":
                            break
                        client.pump(.1)
                    require(state == "CONFIRMED", "NO_RESOLUTION")
                    while not http.result and time.monotonic() < end:
                        client.pump(.1)
                    owner.pump(.5)
                    require(not owner.requests and http.result, "OWNER_DID_NOT_RESUME")
                    require([v for v in events if v.startswith("YES_")] == [label], "REPLY_COUNT")
                    if multiline:
                        require(events.count("MULTILINE_RULE_NOT_SAVED") == 1 and
                                not rules.exists(), "MULTILINE_RULE_READBACK")
                    else:
                        require(('decision="allow"' in rules.read_text()) == save, "RULE_READBACK")
                    ok = "Process exited with code 0" in http.result and "AUTOPY_OK" in http.result
                    print("PASS" if ok else "INCOMPLETE", label + (" MULTILINE" if multiline else ""),
                          "| resolved once | owner resumed | rules checked |",
                          "COMMAND_OK" if ok else "COMMAND_NOT_VERIFIED", flush=True)
                    return ok
        finally:
            http.shutdown()


def prove():
    os.umask(0o077)
    try:
        return 0 if all([trial(True), trial(False), trial(True, multiline=True)]) else 1
    except Hold as exc:
        print("PROOF HELD", str(exc))
    except Exception as exc:
        print("PROOF INCOMPLETE", type(exc).__name__)
    return 2


if __name__ == "__main__":
    raise SystemExit(prove())
