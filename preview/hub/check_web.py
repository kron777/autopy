"""Exercise Hub HTTP requests against a temporary loopback instance and a model double."""
import contextlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.parse
import autopy_hub as h

MODEL = 'qwen2.5:3b'
PROBE = dict(op='proof', model=MODEL)


class HubWeb(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        home = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        stack.enter_context(patch.object(h, 'HOME', home))
        stack.enter_context(patch.dict(h.providers.ENABLED, {}, clear=True))
        self.fake = stack.enter_context(patch.object(h, 'ask', side_effect=lambda n,d,t: t.splitlines()[-1]))
        stack.enter_context(patch.object(h, 'models', return_value={'local-b':'2'*64,MODEL:'a'*64}))
        self.book = stack.enter_context(h.workspace(home/'db'))
        self.app = stack.enter_context(h.Hub(self.book))
        self.app.pool = {MODEL:'a'*64}
        worker = threading.Thread(target=self.app.serve_forever, args=(.02,), daemon=True)
        worker.start()
        stack.callback(worker.join, 3)
        stack.callback(self.app.shutdown)

    def call(self, data=None, *, status=200, ui=True, headers=None, duplicate=None, suffix=''):
        with contextlib.closing(http.client.HTTPConnection(self.app.host, timeout=5)) as conn:
            body = b''
            hdr = {'Host': self.app.host, 'Sec-Fetch-Site':'same-origin'}
            if data is not None:
                body = urllib.parse.urlencode(data).encode()
                hdr.update({'Content-Type':'application/x-www-form-urlencoded;charset=UTF-8',
                            'Content-Length': str(len(body)), 'Origin':self.app.origin})
                if ui:
                    hdr['X-AutoPy-UI'] = '1'
            hdr.update(headers or {})
            conn.putrequest('GET' if data is None else 'POST', self.app.prefix+suffix, skip_host=True)
            for name, value in hdr.items():
                if value is not None:
                    conn.putheader(name, value)
            if duplicate:
                conn.putheader(duplicate, hdr[duplicate])
            conn.endheaders(body)
            res = conn.getresponse()
            payload = res.read()
            self.assertEqual(res.status, status)
            self.headers = res.headers
            if ui and data is not None:
                self.assertEqual(self.headers.get_content_type(), 'application/json')
                reply = json.loads(payload)
                self.assertEqual(reply['ok'], status==200)
                return reply
            return payload

    def test_page(self):
        markup = self.call()
        self.assertEqual(self.headers['Referrer-Policy'],'same-origin')
        self.assertIn("form-action 'self'",self.headers['Content-Security-Policy'])
        self.assertIn(b'connection-message', markup)
        self.assertIn(b'Test with a fresh code', markup)
        self.assertIn(b'X-AutoPy-UI',markup)
        self.assertIn(b'result.status===403',markup)
        for key, mime in h.EXTRA_ASSETS.items():
            self.assertTrue(self.call(suffix=key))
            self.assertEqual(self.headers['Content-Type'],mime)

    def test_open_brief_does_not_look_like_a_stalled_request(self):
        self.call(dict(op='create', text='Verify Desktop delivery.'))
        task = self.book.active()
        page = self.call(suffix='?id='+str(task['id']))
        self.assertIn(b'No Hub model request is running.', page)
        self.assertIn(b'Model drafting workflow', page)
        self.assertIn(b'Desktop or Codex session requires a separate connection', page)
        self.assertNotIn(b'id="slow"', page)
        self.book.plan(task['id'], task['rev'], 'answer', MODEL, 'a'*64)
        page = self.call(suffix='?id='+str(task['id']))
        self.assertIn(b'id="slow"', page)
        self.assertIn(b'This model request has been pending', page)
        self.fake.assert_not_called()

    def test_signals_distinguish_free_locks_and_minute_gaps(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            minute = base/'minute-v2'
            minute.mkdir()
            (minute/'health.json').write_text(json.dumps({'ticks': [
                {'start': 480, 'decision': 'IDLE', 'ok': True},
                {'start': 600, 'decision': 'IDLE', 'ok': False},
            ]}))
            with patch.object(h, 'signal_paths', return_value=(base, [
                ('Free', [base/'free']),
                ('Partial', [base/'desktop', base/'free']),
                ('Split', [base/'desktop', base/'other']),
            ])), patch.object(h, 'held', side_effect=['', '12', '', '12', '13']), patch.object(h, 'now', return_value=605):
                readings = dict(h.signals(base))
            self.assertEqual(readings['Free'], 'Not held')
            self.assertEqual(readings['Partial'], 'Some locks held')
            self.assertEqual(readings['Split'], 'Different lock owners')
            self.assertEqual(readings['Minute'], '5s · idle · check failed · last sample interval 2m 0s (gap)')

    def test_probe(self):
        self.assertIn('Round trip passed',self.call(PROBE)['message'])
        self.fake.assert_called_once()
        name,digest,prompt = self.fake.call_args.args
        self.assertEqual((name,digest),(MODEL,'a'*64))
        self.assertRegex(prompt, r'^Reply with only this eight-character code, exactly as written\.\n[A-F0-9]{8}$')
        self.assertIsNone(self.book.active())

    def test_origin(self):
        for origin in (None, 'null', 'http://localhost', self.app.origin + '/'):
            with self.subTest(origin=origin):
                self.call(PROBE, headers={'Origin':origin}, status=403)
        self.fake.assert_not_called()

    def test_guard(self):
        for hdr in ({'Sec-Fetch-Site':'cross-site'}, {'Host':'localhost'}, {'Content-Type':'text/plain'}):
            self.call(PROBE, headers=hdr, status=403)
        self.call(PROBE, suffix='expired',status=403)
        for key in ('Origin','Host','Content-Type','Content-Length'):
            self.call(PROBE, duplicate=key,status=403)
        self.fake.assert_not_called()

    def test_bad_echo(self):
        self.fake.side_effect = lambda *a:'wrong'
        self.assertIn('did not match', self.call(PROBE,status=409)['message'])
        self.fake.assert_called_once()
        self.assertFalse(self.app.busy.locked())

    def test_unavailable(self):
        self.fake.side_effect = h.Problem('Model unavailable.')
        self.assertIn('unavailable',self.call(PROBE,status=409)['message'])
        self.fake.assert_called_once()
        self.assertFalse(self.app.busy.locked())

    def test_busy(self):
        with self.app.busy:
            self.call(PROBE,status=409)
        self.fake.assert_not_called()

    def test_refresh(self):
        self.app.pool = {}
        self.call(PROBE,status=409)
        reply = self.call(dict(op='refresh'))
        self.assertEqual(reply['models'],[MODEL,'local-b'])
        self.assertEqual(reply['local'],2)
        self.fake.assert_not_called()

    def test_browser_fallback(self):
        self.assertIn(b'Round trip passed', self.call(PROBE,ui=False))
        self.call(dict(op='create',text='demo'),ui=False,status=303)
        self.assertEqual(self.headers['Location'],self.app.prefix)

    def test_review(self):
        self.call(dict(op='create',text='private example'))
        t = self.book.active()
        self.call(PROBE)
        self.assertNotIn('private example',self.fake.call_args.args[-1])
        self.assertEqual(t['rev'], self.book.active()['rev'])
        self.call(dict(op='reply',source='ChatGPT',text='synthetic answer',id=t['id'],rev=t['rev']))
        self.call(dict(op='close',text='reviewed',id=t['id'],rev=t['rev']),status=409)
        reply=self.call(dict(op='close',text='reviewed',id=t['id'],rev=self.book.active()['rev']))
        self.assertEqual(reply['task'], t['id'])
        self.assertIsNone(self.book.active())


def run():
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(HubWeb))
    if result.wasSuccessful():
        print('PASS  Hub browser requests, access checks, connection feedback and review')
    return int(not result.wasSuccessful())
