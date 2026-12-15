import contextlib
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import autopy as core


class Driver:
    def __init__(self):
        self.op = core.Action("case-01", "START", core.digest("approved", 1))
        self.outcome = None
        self.calls = 0
        self.checks = 0

    def observe(self):
        self.checks += 1
        return core.Frame("READY", self.op.job, self.op)

    def perform(self, op):
        self.calls += 1

    def reconcile(self, op):
        return self.outcome


class TestFlow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.d = Driver()

    def advance(self):
        with core.session(self.root, "example") as c:
            return c.step(self.d).state

    def test_late_confirmation(self):
        self.assertEqual(self.advance(), "SUBMITTED")
        for _ in range(5):
            self.assertEqual(self.advance(), "WAIT_READBACK")
        self.d.outcome = core.digest("done")
        self.assertEqual(self.advance(), "CONFIRMED")
        self.assertEqual(self.advance(), "ALREADY_HANDLED")
        self.assertEqual(self.d.calls, 1)

    def test_change_of_intent(self):
        self.advance()
        self.d.outcome = core.digest("record")
        self.advance()
        self.d.op = core.Action("case-01", "START", core.digest("other"))
        self.assertEqual(self.advance(), "CONFLICT")
        self.assertEqual(self.d.calls, 1)

    def test_no_parallel_job_while_unresolved(self):
        self.advance()
        self.d.op = core.Action("other", "START", core.digest("other"))
        self.assertEqual(self.advance(), "WAIT_READBACK")
        self.assertEqual(self.d.calls, 1)
        self.d.outcome = core.digest("first complete")
        self.advance()
        self.assertEqual(self.advance(), "SUBMITTED")
        self.assertEqual(self.d.calls, 2)

    def test_timeout_preserves_intent(self):
        def timeout(op):
            with self.assertRaises(BlockingIOError):
                self.advance()
            raise TimeoutError()
        self.d.perform = timeout
        self.assertEqual(self.advance(), "DELIVERY_UNCERTAIN")
        self.assertEqual(self.advance(), "WAIT_READBACK")

    def test_no_unsolicited_retry_after_hard_exit(self):
        program = """
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import autopy as a
class Test:
    def observe(self):
        return a.Frame("READY","case-01",a.Action("case-01","START",a.digest("approved",1)))
    def perform(self,op):
        os._exit(70)
with a.session(Path(sys.argv[2]),"example") as c:
    c.step(Test())
"""
        r = subprocess.run([sys.executable, "-I", "-B", "-c", program,
                            str(Path(__file__).resolve().parent), str(self.root)], timeout=5)
        self.assertEqual(r.returncode, 70)
        self.assertEqual(self.advance(), "WAIT_READBACK")
        self.assertEqual(self.d.calls, 0)

    def test_before_send_deferral(self):
        prior = self.d.perform
        def defer(op):
            raise core.NotStarted()
        self.d.perform = defer
        self.assertEqual(self.advance(), "DEFERRED")
        self.d.perform = prior
        self.assertEqual(self.advance(), "SUBMITTED")

    def test_changed_approval(self):
        old = self.d.observe
        def changed():
            if self.d.checks:
                return core.Frame("HOLD")
            return old()
        self.d.observe = changed
        self.assertEqual(self.advance(), "CHANGED_DURING_CHECK")
        self.assertFalse(self.d.calls)

    def test_stop_while_observing(self):
        old = self.d.observe
        def stop():
            (self.root/"STOP").touch()
            return old()
        self.d.observe = stop
        with self.assertRaises(core.Pause):
            self.advance()
        self.assertFalse(self.d.calls)

    def test_pause_preserves_unresolved_action(self):
        self.advance()
        (self.root/"PAUSE").touch()
        with self.assertRaises(core.Pause):
            self.advance()
        with core.session(self.root, "example") as c:
            self.assertEqual(c.pending(), self.d.op)

    def test_damaged_response_not_accepted(self):
        self.advance()
        self.d.outcome = "yes"
        with self.assertRaises(ValueError):
            self.advance()
        with core.session(self.root, "example") as c:
            self.assertEqual(c.pending(), self.d.op)

    def test_single_instance(self):
        with core.session(self.root, "example"):
            with self.assertRaises(BlockingIOError):
                self.advance()

    def test_new_profile_cannot_take_control(self):
        self.advance()
        with self.assertRaises(ValueError):
            with core.session(self.root, "other"):
                pass

    def test_status_only(self):
        self.d.observe = lambda: core.Frame("WAIT")
        for _ in range(3):
            self.assertEqual(self.advance(), "WAIT")
        with core.session(self.root, "example") as c:
            self.assertEqual(len(c.recent()), 1)
        self.assertFalse(self.d.calls)

    def test_invalid_job_id(self):
        for value in ("../escape", "blank space", "command\n", "\x1b[1m"):
            with self.assertRaises(ValueError):
                core.Action(value, "START", core.digest(1))

    def test_no_adapter_on_bad_digest(self):
        path = self.root/"adapter.py"
        path.write_text("raise AssertionError('must never load')")
        with self.assertRaises(ValueError):
            core.load_adapter(path, core.digest("other"))

    def test_trusted_adapter(self):
        path = self.root/"adapter.py"
        path.write_text("def connect(api): return api.Frame('WAIT')")
        ref = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(core.load_adapter(path, ref), core.Frame("WAIT"))

    def test_symlink(self):
        (self.root/"actions.sqlite").symlink_to(self.root/"unrelated")
        with self.assertRaises(ValueError):
            self.advance()

    def test_observer_error_redacted(self):
        def failure():
            raise RuntimeError("some provider text")
        self.d.observe = failure
        with contextlib.redirect_stdout(io.StringIO()) as output:
            view = core.run(self.d, self.root, "example", once=True)
        self.assertEqual(view.state, "ADAPTER_UNAVAILABLE")
        self.assertNotIn("provider text", output.getvalue())

    def test_real_child_two_cycles(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            core.demo(2)
        self.assertIn("8 actions confirmed", output.getvalue())


class Brand(unittest.TestCase):
    def test_terminal_mark(self):
        import re
        rows = core.terminal_logo()
        self.assertEqual(len(rows), 15)
        for row in rows:
            self.assertEqual(re.sub(r"\033\[[0-9;]+m", "", row), "▀"*32)
            self.assertTrue(row.endswith("\033[0m"))

    def test_graphic_asset(self):
        path = Path(core.__file__).parent / "assets/splash.png"
        image = path.read_bytes()
        self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(image[16:20], "big"), 1280)
        self.assertEqual(int.from_bytes(image[20:24], "big"), 800)
        compile(core._GUI, "splash", "exec")

    def test_redirected_demo_has_no_brand_or_tk(self):
        from unittest.mock import patch
        with contextlib.redirect_stdout(io.StringIO()) as out, patch.object(core.subprocess, "Popen") as pop:
            core.splash()
        pop.assert_not_called()
        self.assertEqual(out.getvalue(), "")

    def test_graphics_can_run_separately_from_terminal(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {"DISPLAY": ":local"}, clear=True), patch.object(
                core.subprocess, "Popen") as pop, contextlib.redirect_stdout(io.StringIO()) as out:
            pop.return_value.wait.return_value = 0
            core.splash(preview=True, show_banner=False)
        pop.assert_called_once()
        self.assertEqual(out.getvalue(), "")
        root = Path(core.__file__).resolve().parent
        hero = (root / "README.md").read_text(encoding="utf-8").splitlines()[0]
        self.assertRegex(hero, r"^!\[[^\]]+\]\(assets/splash\.png\)$")
        preview_path = Path(pop.call_args.args[0][-2])
        self.assertEqual(preview_path, root / "assets/splash.png")

    def test_splash_without_display(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(io.StringIO()) as out:
            core.splash(preview=True)
        self.assertIn("AutoPy", out.getvalue())


if __name__ == "__main__":
    unittest.main()
