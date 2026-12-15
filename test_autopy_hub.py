import re, http.client, http.server, os, tempfile, json, threading, time, unittest, urllib.parse, contextlib
from pathlib import Path
import autopy_hub as h

try:
    from lxml import html
except ImportError:
    html = None

models=['qwen2.5:3b','checker:1']
class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self,*x):pass
    def result(self,d):
        body=json.dumps(d).encode()
        self.send_response(200)
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        self.result(dict(models=[dict(name=x,digest=self.server.hash,size=100) for x in models+['foo-cloud']]+[dict(name='remote',remote_host="remote",size=1,digest=self.server.hash)]))
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path=='/api/show':
            return self.result({'remote_host':'remote'} if self.server.remote else {'capabilities':['completion']})
        assert self.path=='/api/chat'
        assert not data['stream']
        self.server.calls.append(data)
        prompt=data['messages'][-1]['content']
        answer=prompt.splitlines()[-1] if prompt.startswith("Reply with only") else "Critique" if "QUOTED ANSWER" in prompt else "Draft"
        if "QUOTED DRAFT" in prompt:
            answer="Revised answer"
        code=re.search(r"reference ([A-F0-9]{6}) exactly",prompt)
        if code:
            answer=answer+" "+code[1]
        if self.server.delay:time.sleep(.15)
        self.result(dict(model=data['model'],done=True,done_reason='length' if getattr(self.server,'fail_at',None)==len(self.server.calls) else self.server.finish,message=dict(role='assistant',content=answer)))
class HubTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.addCleanup(setattr, h, "HOME", h.HOME)
        self.addCleanup(setattr, h, "PORT", h.PORT)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        h.HOME=Path(self.tmp.name)
        self.root=h.HOME/'book'
        self.stack=contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.model=self.stack.enter_context(http.server.ThreadingHTTPServer(('127.0.0.1',0),Model))
        self.model.hash="1"*64
        self.model.calls=[]
        self.model.remote=False
        self.model.finish="stop"
        self.model.delay=False
        h.PORT=self.model.server_port
        self.book=self.stack.enter_context(h.workspace(self.root))
        self.server=self.stack.enter_context(h.Hub(self.book))
        for srv in (self.model,self.server):
            threading.Thread(target=srv.serve_forever,args=(.01,),daemon=True).start()
            self.stack.callback(srv.shutdown)
        self.server.refresh()
    def req(self,post=None,path="",status=200,extra=None):
        conn=http.client.HTTPConnection(self.server.host,timeout=4)
        heads={'Origin':self.server.origin,'Sec-Fetch-Site':'same-origin','Content-Type':'application/x-www-form-urlencoded'}
        heads.update(extra or {})
        conn.request('GET' if post is None else 'POST',self.server.prefix+path,urllib.parse.urlencode(post) if post else None,heads)
        r=conn.getresponse()
        body=r.read().decode()
        self.assertEqual(r.status,status,body[:100])
        self.assertEqual(r.getheader("Cache-Control"),"no-store")
        conn.close()
        return body
    def create(self):
        return self.req(dict(op="create",text="What is 2+2?"),status=303)
    def post(self,op,code=303,**kwargs):
        t=self.book.active()
        return self.req(dict(id=t["id"],rev=t["rev"],op=op,**kwargs),status=code)
    def wait(self):
        self.assertTrue(self.server.busy.acquire(timeout=3))
        self.server.busy.release()
    def test_brand(self):
        page = self.req()
        self.assertIn('<img src="./logo.png"', page)
        self.assertIn('rel="icon" type="image/png" href="./logo.png"', page)
        self.assertNotIn("<svg", page)
        expected = (Path(h.__file__).parent / "assets/autopy.png").read_bytes()
        with contextlib.closing(http.client.HTTPConnection(self.server.host, timeout=4)) as conn:
            conn.request("GET", self.server.prefix + "logo.png")
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            self.assertEqual(r.getheader("Content-Type"), "image/png")
            self.assertEqual(r.read(), expected)
        self.assertFalse(self.server.connected.is_set())

    def test_brand_access(self):
        self.req(path="logo.png", extra={"Sec-Fetch-Site":"cross-site"}, status=404)
        self.req(path="logo.png", extra={"Host":"bad"}, status=404)
        self.req(path="../assets/autopy.png", status=404)
        with contextlib.closing(http.client.HTTPConnection(self.server.host, timeout=4)) as conn:
            conn.request("GET", "/logo.png")
            self.assertEqual(conn.getresponse().status, 404)
            conn.request("GET", self.server.prefix)
            response = conn.getresponse()
            self.assertIn("img-src 'self'", response.getheader("Content-Security-Policy"))
            response.read()

    def test_sequence(self):
        self.create()
        self.post('ask',mode='pair',model=models[0],reviewer=models[1])
        self.wait()
        self.assertEqual([r['model'] for r in self.model.calls],models)
        self.assertIn('Draft',self.model.calls[1]['messages'][1]['content'])
        self.assertEqual(self.book.active()["state"],"Review")
        self.assertIn("Critique",self.req())
        self.post('close',text="checked")
        export=json.loads(self.req(path='export?id=1'))
        self.assertEqual(export['task']['state'],'Closed')
        self.assertEqual(len(export['events']),6)
        self.assertTrue(all(e['digest']==h.sha(e['body']) for e in export['events']))
        self.assertFalse(self.book.active())
    def test_manual(self):
        self.server.pool={}
        self.create()
        self.post("close",409,text="false")
        self.post("reply",source="Hermes",text="4")
        self.post("reply",409,source="Hermes",text="4")
        self.post("note",text="tested")
        self.post("close",text="4")
        self.assertEqual(len(self.model.calls),0)
        self.assertIn('Review complete',self.req(path="?id=1"))
    def test_cancel(self):
        self.create()
        self.post('cancel',text="Withdrawn")
        self.assertEqual(self.book.get(1)['state'],'Cancelled')
        self.assertIn("0 closed",self.req())
        self.create()
    def test_wrong_origin(self):
        self.req({'op':'create','text':'bad'},extra={'Origin':'http://outside.test'},status=403)
        self.req({'op':'create','text':'bad'},extra={'Host':'bad'},status=403)
        self.req({'op':'create','text':'bad'},extra={'Sec-Fetch-Site':'cross-site'},status=403)
        self.assertFalse(self.book.active())
    def test_duplicate_start(self):
        self.create()
        self.req(dict(op="create",text="Duplicate"),status=409)
        self.model.delay=True
        self.post('ask',mode='answer',model=models[0])
        self.post('ask',409,mode='answer',model=models[0])
        self.post('cancel',409,text="no")
        self.wait()
        self.req(dict(id=1,rev=1,op="ask",mode="answer",model=models[0]),status=409)
        self.assertEqual(len(self.model.calls),1)
    @unittest.skipUnless(html is not None, "optional lxml for DOM checks")
    def test_html(self):
        source='"><script>alert(1)</script>'
        self.req(dict(op="create",text=source),status=303)
        page=self.req()
        self.assertNotIn(source,page)
        dom=html.fromstring(page)
        self.assertEqual(dom.xpath('//pre[@id="brief"]')[0].text,source)
        self.assertEqual(len(dom.xpath('//script')),1)
        self.assertCountEqual(dom.xpath('//form[@method="post"]/input[@name="op"]/@value'),['ask','ask','note','reply','cancel','refresh','proof'])
        self.assertEqual({el.get('action') for el in dom.xpath('//form')},{'./'})
        self.assertEqual(dom.xpath('//script')[0].text,h.SCRIPT)
    def test_filter(self):
        self.assertEqual(list(self.server.pool),models)
        self.model.remote=True
        self.create()
        self.post("ask",mode="answer",model=models[0])
        self.wait()
        self.assertEqual(self.book.active()["state"],"Blocked")
        self.assertFalse(self.model.calls)
    def test_drift(self):
        self.model.hash='2'*64
        self.create()
        self.post("ask",mode="answer",model=models[0])
        self.wait()
        self.assertEqual(self.book.active()["state"],"Blocked")
        self.assertFalse(self.model.calls)
    def test_partial(self):
        self.model.finish='length'
        self.create()
        self.post("ask",mode="pair",model=models[0])
        self.wait()
        self.assertEqual(len(self.model.calls),1)
        self.assertEqual(self.book.active()["state"],"Blocked")
        self.post("close",409,text="not allowed")
        self.post("reply",source="Other",text="recovered")
        self.post("close",text="verified recovery")
    def test_phony_model(self):
        self.create()
        self.post("ask",409,mode="answer",model='nonexistent')
        self.assertFalse(self.model.calls)
    def test_stale(self):
        self.create()
        self.post('note',text="step 2")
        self.req(dict(id=1,rev=1,op='note',text='stale'),status=409)
    def test_disconnected(self):
        self.create()
        self.assertEqual(len(json.loads(self.req(path='signals'))["items"]),4)
        self.assertIn('No reading',self.req())
    def test_second_instance(self):
        with self.assertRaises(h.Problem):
            with h.workspace(self.root):pass
    def test_prove(self):
        self.assertEqual(h.self_test(),0)
        self.assertEqual(len(self.model.calls),1)
    @unittest.skipUnless(html is not None, "optional lxml for DOM checks")
    def test_form_discovery(self):
        page=html.fromstring(self.req())
        post={e.get("name"):e.get("value") for e in page.xpath("//form[textarea[@name='text']]/input")}
        self.assertEqual(post["op"],"create")
        self.req(dict(post,text="Sample"),status=303)
        self.assertIn('Copy edited handoff',self.req())
    def test_bad_reply(self):
        self.create()
        self.post('reply',409,text='test',source='x')
        self.post('reply',409,text=' ',source='Hermes')
        self.assertEqual(self.book.active()['rev'],1)
    def test_pagination(self):
        for i in range(15):
            self.create()
            self.post('cancel',text='fixture')
        self.assertIn('Older →',self.req())
        self.assertIn('← Newer',self.req(path='?offset=12'))
    def test_untouched(self):
        self.create()
        before=self.book.export(1)
        self.req(dict(op='proof',model=models[0]))
        self.assertEqual(before,self.book.export(1))
        self.assertNotIn("What is",str(self.model.calls))
    def test_local_check_only(self):
        self.assertIn('no browser check',h.inspect_running(self.server.url))
        self.assertFalse(self.server.connected.is_set())
    def test_browser_ack(self):
        self.req(path="signals", extra={"X-AutoPy-View":"loaded"})
        self.assertTrue(self.server.connected.is_set())
        self.assertIn("last browser check",h.inspect_running(self.server.url))
    def test_reject_other(self):
        for url in ["https://localhost/","http://127.0.0.1:9021/drop/",self.server.url+"x",self.server.url.replace("127.0.0.1","localhost")]:
            with self.assertRaises(h.Problem):h.inspect_running(url)
    def test_session_expired(self):
        with self.assertRaises(h.Problem):
            h.inspect_running(self.server.origin+"/"+'Z'*43+"/")
    def test_unchanged(self):
        self.create()
        before=self.book.export(1)
        h.inspect_running(self.server.url)
        self.assertEqual(before,self.book.export(1))
    def test_cycle(self):
        self.create()
        self.post("ask",mode="cycle",model=models[0],reviewer=models[1])
        self.wait()
        self.assertEqual([i["model"] for i in self.model.calls],[models[0],models[1],models[0]])
        last=self.model.calls[2]["messages"][1]["content"]
        for piece in ["What is 2+2?", "QUOTED DRAFT\nDraft", "QUOTED CRITIQUE\nCritique"]:
            self.assertIn(piece,last)
        self.assertEqual(self.book.active()["state"],"Review")
        self.assertIn("3/3 replies saved",self.req())
        self.assertIn("Latest Revision",self.req())
        self.post("close",text="Test acceptance")
        self.assertEqual(self.book.get(1)["state"],"Closed")
        self.assertEqual(len(self.book.events(self.book.get(1))),8)

    def test_self_check(self):
        self.create()
        self.post("ask",mode="cycle",model=models[0])
        self.wait()
        self.assertIn("Same model · self-check",self.req())
        self.assertEqual(len(self.model.calls),3)

    def test_restart_each_step(self):
        for step in range(3):
            with self.subTest(step=step):
                d=self.root/str(step)
                with h.workspace(d) as b:
                    t=b.create("abcd")
                    job=b.plan(1,1,"cycle",models[0],"1"*64,(models[1],"1"*64))
                    for i in range(step):
                        job=b.advance(job[0],["Draft","Critique"][i])
                    wanted=job[3]
                with h.workspace(d) as b:
                    pending=b.active()
                    self.assertEqual(pending["state"],"Blocked")
                    self.assertEqual(len(self.model.calls),0)
                    self.assertRaises(h.Problem,b.manual,1,pending['rev'],"close",text='premature')
                    retry=b.plan(1,pending["rev"],"retry",job[1],job[2])
                    self.assertEqual(retry[3],wanted)
                    b.run_plan(retry)
                    self.assertEqual(len(self.model.calls),3-step)
                    self.assertEqual(b.active()["state"],"Review")
                    self.assertEqual(sum(e["kind"]=="Local reply" for e in b.events(b.active())),3)
                    self.model.calls.clear()

    def test_failed_revision(self):
        self.create()
        self.model.fail_at=3
        self.post("ask",mode="cycle",model=models[0])
        self.wait()
        self.assertEqual(self.book.active()["state"],"Blocked")
        self.assertIn("Retry revision",self.req())
        self.post("note",text="checked missing reply")
        self.post("ask",409,mode="retry",model=models[1])
        self.post("ask",mode="retry",model=models[0])
        self.wait()
        self.assertEqual(len(self.model.calls),4)
        self.assertEqual(self.model.calls[2],self.model.calls[3])
        self.assertEqual(self.book.active()["state"],"Review")

    def test_modified_draft(self):
        self.create()
        self.model.fail_at=3
        self.post("ask",mode="cycle",model=models[0])
        self.wait()
        with self.book.db:
            self.book.db.execute("update events set body='changed' where rev=3")
        self.post("ask",409,mode="retry",model=models[0])
        self.assertEqual(len(self.model.calls),3)

    def test_large_result(self):
        t=self.book.create("what")
        job=self.book.plan(1,1,"cycle",models[0],"1"*64,(models[1],"1"*64))
        self.assertIsNone(self.book.advance(job[0],"x"*40000))
        self.assertEqual(self.book.active()["state"],"Blocked")
        self.assertNotIn("Retry draft",self.req())
        self.assertEqual(self.book.events(self.book.active())[-2]["body"],"x"*40000)

    @unittest.skipUnless(html is not None, "optional lxml for DOM checks")
    def test_preview(self):
        secret="http://127.0.0.1:56789/"+("Z"*43)+"/"
        self.book.create("A private sentence "+secret+"\n/home/example/secret\nAPI_KEY=xyz")
        self.post("reply",text="hidden Bearer abcdefgh1234\nGoodbye.</textarea>",source="ChatGPT")
        doc=html.fromstring(self.req())
        status=doc.get_element_by_id("progress").text
        packet=doc.get_element_by_id("packet").text
        for part in (secret,"xyz","/home/example","abcdefgh1234"):
            self.assertNotIn(part,packet)
        self.assertIn("Goodbye.",packet)
        self.assertNotIn("Goodbye.",status)
        self.assertNotIn("private sentence",status)
        self.assertIn(secret,self.book.active()["brief"])
        self.assertFalse(doc.get_element_by_id('packet').get('readonly'))

    def test_cycle_proof(self):
        self.create()
        old=self.book.export(1)
        self.assertEqual(h.prove_cycle(),0)
        self.assertEqual(len(self.model.calls),3)
        self.assertEqual(old,self.book.export(1))
        self.assertNotIn("2+2",str(self.model.calls))

    def test_no_forged_id(self):
        self.create()
        self.model.fail_at=2
        self.post("ask",mode="cycle",model=models[0])
        self.wait()
        self.server.pool[models[0]]="9"*64
        self.post("ask",409,mode="retry",model=models[0])
        self.assertEqual(len(self.model.calls),2)

if __name__=='__main__':unittest.main()
