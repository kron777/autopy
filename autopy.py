#!/usr/bin/env python3
"""AutoPy — one foreground controller for an approved, repeatable workflow.

Use --demo for a self-contained example. For live use, supply a trusted, pinned
Python adapter. Adapters have the same machine permissions as their operator.
"""
import argparse
import contextlib
import dataclasses
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import types

VERSION = "0.4.0"
HEX = re.compile(r"[a-f0-9]{64}")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
STATE = re.compile(r"[A-Z][A-Z0-9_]{0,71}")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(*parts):
    raw = json.dumps(parts, separators=(",", ":"), sort_keys=True, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclasses.dataclass(frozen=True)
class Action:
    """A job and step form a permanent deduplication key. Proof binds the input."""
    job: str
    step: str
    proof: str

    def __post_init__(self):
        check(ID.fullmatch(self.job) and STATE.fullmatch(self.step), "bad action")
        check(HEX.fullmatch(self.proof), "bad proof")


@dataclasses.dataclass(frozen=True)
class Frame:
    """Only fixed-format codes and identifiers enter the terminal and ledger."""
    state: str
    job: str = "-"
    action: Action | None = None

    def __post_init__(self):
        check(STATE.fullmatch(self.state), "bad state")
        check(self.job == "-" or ID.fullmatch(self.job), "bad job")
        check(self.action is None or (type(self.action) is Action and
              self.job == self.action.job), "job mismatch")


class NotStarted(Exception):
    """An adapter may raise this ONLY if it knows it never submitted the operation."""


class Pause(Exception):
    """Preserve all state and terminate the foreground process."""


def directory(path):
    path = Path(path).absolute()
    check(path.resolve() == path, "linked state path")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    s = path.lstat()
    check(stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid()
          and not s.st_mode & 0o077, "private state directory required")
    return path


def private_file(path):
    s = path.lstat()
    check(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
          and s.st_nlink == 1 and not s.st_mode & 0o077, "unsafe control file")


@contextlib.contextmanager
def session(root, namespace):
    """Single consumer. Persist an incomplete intent even across SIGKILL."""
    check(ID.fullmatch(namespace), "bad controller name")
    root = directory(root)
    fd = os.open(root/"controller.lock", os.O_RDWR | os.O_NONBLOCK |
                 os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        private_file(root/"controller.lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = root/"actions.sqlite"
        if os.path.lexists(path):
            private_file(path)
        else:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600))
        with contextlib.closing(sqlite3.connect(path, timeout=3)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            check(db.execute("PRAGMA user_version").fetchone()[0] in (0, 1), "schema changed")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS profile(key INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS actions(
                job TEXT NOT NULL, step TEXT NOT NULL, proof TEXT NOT NULL,
                phase TEXT NOT NULL CHECK(phase IN ('INTENT','SUBMITTED','CONFIRMED')),
                evidence TEXT, created REAL NOT NULL, PRIMARY KEY(job,step));
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON actions((1))
              WHERE phase!='CONFIRMED';
            CREATE TABLE IF NOT EXISTS changes(
                seq INTEGER PRIMARY KEY, at REAL NOT NULL, job TEXT, state TEXT);
            PRAGMA user_version=1;
            """)
            with db:
                db.execute("INSERT OR IGNORE INTO profile VALUES(1,?)", (namespace,))
                check(db.execute("SELECT name FROM profile WHERE key=1").fetchone()[0]
                      == namespace, "different adapter owns this ledger")
            yield Controller(root, db)


class Controller:
    def __init__(self, root, db):
        self.root, self.db = root, db

    def stopped(self):
        if any(os.path.lexists(self.root/name) for name in ("STOP", "PAUSE")):
            raise Pause()

    def _record(self, frame):
        prior = self.db.execute("SELECT job,state FROM changes ORDER BY seq DESC LIMIT 1").fetchone()
        if prior is None or tuple(prior) != (frame.job, frame.state):
            self.db.execute("INSERT INTO changes(at,job,state) VALUES(?,?,?)",
                            (time.time(), frame.job, frame.state))

    def report(self, state, job="-"):
        frame = Frame(state, job)
        with self.db:
            self._record(frame)
        return frame

    def pending(self):
        row = self.db.execute("SELECT * FROM actions WHERE phase!='CONFIRMED'").fetchone()
        if row:
            return Action(row["job"], row["step"], row["proof"])

    def step(self, adapter):
        self.stopped()
        op = self.pending()
        if op:
            # This branch can never submit, even on an empty or late lookup.
            evidence = adapter.reconcile(op)
            self.stopped()
            if evidence is None:
                return self.report("WAIT_READBACK", op.job)
            check(isinstance(evidence, str) and HEX.fullmatch(evidence), "unbound evidence")
            with self.db:
                self.db.execute("UPDATE actions SET phase='CONFIRMED',evidence=? "
                                "WHERE job=? AND step=? AND proof=?",
                                (evidence, op.job, op.step, op.proof))
                frame = Frame("CONFIRMED", op.job)
                self._record(frame)
            return frame

        view = adapter.observe()
        check(type(view) is Frame, "invalid adapter response")
        self.stopped()
        op = view.action
        if op is None:
            return self.report(view.state, view.job)
        old = self.db.execute("SELECT proof FROM actions WHERE job=? AND step=?",
                              (op.job, op.step)).fetchone()
        if old:
            return self.report("ALREADY_HANDLED" if old[0] == op.proof
                               else "CONFLICT", op.job)
        if adapter.observe() != view:
            return self.report("CHANGED_DURING_CHECK", op.job)
        self.stopped()
        with self.db:
            self.db.execute("INSERT INTO actions VALUES(?,?,?,'INTENT',NULL,?)",
                            (op.job, op.step, op.proof, time.time()))
            self._record(Frame("INTENT", op.job))
        try:
            # The adapter must perform a final gated read under its native lock.
            self.stopped()
            adapter.perform(op)
        except NotStarted:
            with self.db:
                self.db.execute("DELETE FROM actions WHERE job=? AND step=? AND phase='INTENT'",
                                (op.job, op.step))
                self._record(Frame("DEFERRED", op.job))
            return Frame("DEFERRED", op.job)
        except Pause:
            raise
        except Exception:
            return self.report("DELIVERY_UNCERTAIN", op.job)
        with self.db:
            self.db.execute("UPDATE actions SET phase='SUBMITTED' WHERE job=? AND step=?",
                            (op.job, op.step))
            frame = Frame("SUBMITTED", op.job)
            self._record(frame)
        return frame

    def recent(self, limit=10):
        return list(reversed(self.db.execute(
            "SELECT at,job,state FROM changes ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()))


def line(frame):
    return f"{time.strftime('%H:%M:%S')}  {frame.job:22}  {frame.state}"


def run(adapter, root, namespace, *, interval=5, render=None, once=False):
    check(isinstance(interval, (int, float)) and math.isfinite(interval)
          and 1 <= interval <= 600, "invalid interval")
    with session(root, namespace) as controller:
        last, errors, last_print = None, 0, 0
        while True:
            try:
                frame = controller.step(adapter)
                errors = 0
            except (Pause, sqlite3.Error):
                raise
            except Exception:
                # Never leak raw provider exceptions, credentials or message text.
                errors = min(6, errors + 1)
                frame = controller.report("ADAPTER_UNAVAILABLE")
            if render:
                render(frame, controller)
            elif frame != last or time.monotonic() - last_print >= 120:
                print(line(frame), flush=True)
                last_print = time.monotonic()
            if once:
                return frame
            time.sleep(min(600, interval * (2 ** errors)))
            last = frame


class Example:
    """Local synthetic jobs with real child processes. No external integrations."""
    phases = ("BUILD", "VERIFY", "PUBLISH", "REVIEW")

    def __init__(self, root, count):
        self.root, self.count = Path(root), count

    def observe(self):
        for i in range(1, self.count + 1):
            job = f"sample-{i:04}"
            proof = digest("sample", i)
            for step in self.phases:
                op = Action(job, step, proof)
                proof = self.reconcile(op)
                if not proof:
                    return Frame("READY", job, op)
        return Frame("DONE")

    def path(self, op):
        return self.root / (op.job + "." + op.step)

    def perform(self, op):
        if self.observe().action != op:
            raise NotStarted()
        index = int(op.job.split("-")[1])
        if op.step == "BUILD":
            value = subprocess.check_output(
                [sys.executable, "-I", "-B", "-c",
                 "import sys; print(int(sys.argv[1])**2)", str(index)],
                timeout=10, cwd=self.root, stdin=subprocess.DEVNULL).decode().strip()
        elif op.step == "VERIFY":
            built = json.loads((self.root/(op.job+".BUILD")).read_text())
            check(int(built["value"]) == index * index, "sample mismatch")
            value = "verified"
        else:
            value = {"PUBLISH":"local-copy", "REVIEW":"reviewed"}[op.step]
        with self.path(op).open("x") as f:
            json.dump(dict(input=op.proof, value=value), f)
            f.flush()
            os.fsync(f.fileno())

    def reconcile(self, op):
        path = self.path(op)
        if not path.exists():
            return None
        raw = path.read_bytes()
        row = json.loads(raw)
        i = int(op.job.split("-")[1])
        want = {"BUILD":str(i*i), "VERIFY":"verified", "PUBLISH":"local-copy", "REVIEW":"reviewed"}
        check(row == dict(input=op.proof, value=want[op.step]), "wrong sample")
        return digest(op.job, op.step, raw.hex())


def demo(count=2, verbose=True):
    check(1 <= count <= 100, "choose 1 to 100 demo jobs")
    with tempfile.TemporaryDirectory(prefix="autopy-demo-") as temp:
        root = Path(temp).resolve()
        driver = Example(root, count)
        for n in range(8 * count + 1):
            # Reopen the ledger between every call, including after publish.
            with session(root, "demo") as c:
                view = c.step(driver)
                if verbose and view.state == "SUBMITTED":
                    print(line(view), c.pending().step)
                if view.state == "DONE":
                    break
        check(view.state == "DONE" and n == 8 * count, "demo did not complete")
        print(f"DEMO • {count} jobs • {4*count} actions confirmed • temporary data only")


def load_adapter(path, expected):
    """Run only a local adapter the operator has explicitly trusted."""
    check(HEX.fullmatch(expected), "expected SHA-256 required")
    path = Path(path).absolute()
    check(path.resolve() == path and path.is_file(), "regular adapter file required")
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == expected, "adapter digest changed")
    module = types.ModuleType("autopy_adapter")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module.connect(sys.modules[__name__])


# 32 x 30 RGB sampling of the mark for terminals using half-block glyphs.
_MARK = (
    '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'
)


def terminal_logo():
    import base64
    import zlib
    rgb = zlib.decompress(base64.b64decode(_MARK))
    rows = []
    for y in range(0, 30, 2):
        cells = []
        for x in range(32):
            i = (32*y + x)*3
            cells.append("\033[38;2;%d;%d;%d;48;2;%d;%d;%dm▀" %
                         tuple(rgb[i:i+3] + rgb[i+96:i+99]))
        rows.append("".join(cells) + "\033[0m")
    return rows


def banner():
    """A compact fallback works in a plain shell, logs and small terminals."""
    import shutil
    if not sys.stdout.isatty() or os.getenv("TERM") == "dumb" or "NO_COLOR" in os.environ \
            or shutil.get_terminal_size().columns < 63 or \
            not "▀".encode(sys.stdout.encoding or "ascii", errors="ignore"):
        return "AutoPy   /   Continuity Engine   /   " + VERSION
    lines = terminal_logo()
    lines[5] += "   \033[1;97mA U T O P Y\033[0m"
    lines[7] += "   \033[38;2;100;230;255mCONTINUITY ENGINE\033[0m"
    lines[9] += "   \033[38;2;188;152;255mV " + VERSION + "\033[0m"
    return "\n".join(lines)


# Keep Tk's event loop out of the controller process. No adapter is loaded here.
_GUI = r"""
import sys, tkinter as tk, time
win = tk.Tk()
win.withdraw()
win.title("AutoPy")
win.overrideredirect(True)
win.configure(background="#030811")
photo = tk.PhotoImage(file=sys.argv[1])
w, h = photo.width(), photo.height()
sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
if sw < w or sh < h:
    photo = photo.subsample(2)
    w, h = photo.width(), photo.height()
win.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2)}")
pane = tk.Canvas(win, width=w, height=h, highlightthickness=0, bd=0)
pane.pack()
pane.create_image(0, 0, anchor="nw", image=photo)
win.bind("<Escape>", lambda _: win.destroy())
win.bind("<Button-1>", lambda _: win.destroy())
win.deiconify()
win.lift()
duration = float(sys.argv[2])
# A moving light on the bottom rule. This never represents task progress.
pulse = pane.create_line(0, 0, 0, 0, fill="#bcfaff", width=2)
start = time.monotonic()
def animate():
    p = (time.monotonic()-start)/duration
    if p >= 1:
        win.destroy()
        return
    x, y = w*(.041 + .87*p), h*520/556
    pane.coords(pulse, x, y, x+.045*w, y)
    win.after(25, animate)
animate()
win.mainloop()
"""


def splash(path=None, *, preview=False, show_banner=True):
    """Print the brand and optionally open a short non-blocking local splash."""
    if not preview and (not sys.stdout.isatty() or os.getenv("AUTOPY_NO_SPLASH") == "1"):
        return
    if show_banner:
        print(banner(), flush=True)
    if not os.getenv("DISPLAY"):
        return
    try:
        import threading
        src = Path(path) if path else Path(__file__).resolve().parent/"assets"/"splash.png"
        if not src.is_file():
            return
        proc = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", _GUI, str(src), "5" if preview else "2.7"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        def reap():
            try:
                return proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                return proc.wait()
        if preview:
            if reap():
                print("Graphical preview unavailable. Check Tk and the display.")
        else:
            threading.Thread(target=reap, daemon=True).start()
    except OSError:
        pass  # Optional graphics must never interrupt the control loop.


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--splash", action="store_true", help="preview the plasma wreath and exit")
    mode.add_argument("--demo", action="store_true", help="use isolated local sample jobs")
    mode.add_argument("--run", action="store_true", help="run a trusted local adapter")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--interval", type=int, default=5)
    args = parser.parse_args()
    os.umask(0o077)
    if args.splash:
        splash(preview=True)
        return 0
    if args.demo:
        if args.adapter or args.sha256 or not 1 <= args.jobs <= 100:
            parser.error("use --demo with an optional --jobs 1..100")
        splash()
        demo(args.jobs)
        return 0
    if not args.adapter or not args.sha256 or os.getuid() == 0:
        parser.error("use a normal account and provide --adapter FILE --sha256 HASH")
    root = Path.home()/".local/state/autopy"
    check(not any(os.path.lexists(root/n) for n in ("STOP", "PAUSE")), "paused")
    driver = load_adapter(args.adapter, args.sha256)
    splash()
    run(driver, root, driver.namespace, interval=args.interval)
    return 0


if __name__ == "__main__":
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        sys.exit(main())
    except (KeyboardInterrupt, Pause):
        print("AutoPy stopped. Pending operations are preserved.")
    except Exception as error:
        print("AutoPy stopped:", type(error).__name__, file=sys.stderr)
        sys.exit(2)
