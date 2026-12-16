"""Run the Hub's multi-provider checks without credentials, services or network."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock
import autopy_hub as h
import providers as p


def example(service,text):
    if service=='claude':
        return dict(type='message',role='assistant',stop_reason='end_turn',
                    content=[dict(type='thinking',thinking='private'),dict(type='text',text=text)])
    if service=='gemini':
        return dict(candidates=[dict(finishReason='STOP',content=dict(role='model',
                    parts=[dict(text='private',thought=True),dict(text=text)]))])
    if service=='openai':
        return dict(status='completed',output=[dict(type='reasoning'),
                    dict(type='message',role='assistant',status='completed',
                         content=[dict(type='output_text',text=text)])])
    if service=='mistral':
        return dict(choices=[dict(finish_reason='stop',message=dict(role='assistant',content=text))])
    raise AssertionError()


class RouteChecks(unittest.TestCase):
    def setUp(self):
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root=Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()/'temp'
        self.book=stack.enter_context(h.workspace(self.root))
        self.accounts=[p.Account(k,'model-'+k,'dummy-'+k+'-123456') for k in p.CATALOG]
        self.pool={a.name:a for a in self.accounts}
        stack.enter_context(mock.patch.dict(p.ENABLED,self.pool,clear=True))
        self.calls=[]
        self.wire=stack.enter_context(mock.patch.object(p,'transport',side_effect=self.simulate))
        stack.enter_context(mock.patch('socket.create_connection',side_effect=AssertionError('Network disabled')))
        self.c,self.g,self.o,self.m=list(self.pool)
        self.brief='Suggest a short heading.'
        self.task=self.book.create(self.brief)

    def simulate(self,host,path,headers,body):
        a=next(a for a in self.accounts if p.CATALOG[a.service][1]==host)
        self.calls.append((a.service,path,headers,body))
        marker=re.search(r'reference ([0-9A-F]{6}) exactly',str(body))
        return example(a.service,a.service+' answer'+(' '+marker[1] if marker else ''))

    def plan(self,cloud=True):
        d=p.pool()
        return self.book.plan(1,1,'cycle',self.c,d[self.c],(self.g,d[self.g]),(self.o,d[self.o]),cloud=cloud)

    def test_routing(self):
        self.book.run_plan(self.plan())
        self.assertEqual([x[0] for x in self.calls],['claude','gemini','openai'])
        self.assertEqual(self.calls[0][3]['messages'][0]['content'],self.brief)
        self.assertIn('claude answer',self.calls[1][3]['contents'][0]['parts'][0]['text'])
        self.assertIn('gemini answer',self.calls[2][3]['input'])
        self.assertIn('claude answer',self.calls[2][3]['input'])
        self.assertNotIn('private',self.calls[2][3]['input'])
        task=self.book.active()
        self.assertEqual(task['state'],'Review')
        self.assertEqual([e['source'] for e in self.book.events(task) if e['kind']=='Cloud reply'],[self.c,self.g,self.o])
        self.assertNotIn('dummy-',self.book.export(1))
        self.assertIn('3/3 replies saved',h.stage_view(task,self.book.events(task)))

    def test_all_adapters(self):
        for a in self.accounts:
            self.assertEqual(h.ask(a.name,a.digest,'hi'),a.service+' answer')
            s,path,headers,body=self.calls[-1]
            self.assertTrue(any(a.key in v for v in headers.values()))
            self.assertNotIn(a.key,path+json.dumps(body)+repr(a))
            self.assertNotIn('tools',body)
        self.assertEqual([x[1] for x in self.calls],['/v1/messages','/v1beta/models/model-gemini:generateContent',
                                                     '/v1/responses','/v1/chat/completions'])
        self.assertFalse(self.calls[2][3]['store'])
        self.assertIn('x-api-key',self.calls[0][2])
        self.assertIn('x-goog-api-key',self.calls[1][2])
        self.assertIn('Authorization',self.calls[3][2])

    def test_off_by_default(self):
        with mock.patch.dict(os.environ,{'GEMINI_API_KEY':'non-empty-key'}):
            p.configure([])
            self.assertEqual(p.pool(),{})
            self.assertNotIn('GEMINI_API_KEY',os.environ)
            with self.assertRaises(h.Problem):
                h.ask(self.g,self.accounts[1].digest,'here')
        self.wire.assert_not_called()

    def test_missing_consent(self):
        with self.assertRaises(h.Problem):
            self.plan(False)
        self.assertEqual(self.book.active()['rev'],1)
        self.wire.assert_not_called()

    def test_unavailable_finisher(self):
        d=p.pool()
        del p.ENABLED[self.o]
        with self.assertRaises(h.Problem):
            self.book.plan(1,1,'cycle',self.c,d[self.c],(self.g,d[self.g]),(self.o,d[self.o]),True)
        self.wire.assert_not_called()

    def test_held_reply_and_retry(self):
        self.wire.side_effect=[example('claude','saved draft'),OSError("hidden remote detail")]
        self.book.run_plan(self.plan())
        t=self.book.active()
        self.assertEqual(t['state'],'Blocked')
        self.assertNotIn("hidden remote detail",self.book.export(1))
        self.assertEqual(self.wire.call_count,2)
        d=p.pool()[self.g]
        with self.assertRaises(h.Problem):
            self.book.plan(1,t['rev'],'retry',self.g,d)
        self.wire.side_effect=self.simulate
        self.book.run_plan(self.book.plan(1,t['rev'],'retry',self.g,d,cloud=True))
        self.assertEqual([x[0] for x in self.calls],['gemini','openai'])
        self.assertIn('saved draft',self.calls[-1][3]['input'])

    def test_incomplete(self):
        for service in p.CATALOG:
            data=example(service,'truncated')
            if service=='claude': data['stop_reason']='max_tokens'
            if service=='gemini': data['candidates'][0]['finishReason']='MAX_TOKENS'
            if service=='openai': data['status']='incomplete'
            if service=='mistral': data['choices'][0]['finish_reason']='length'
            with self.assertRaises(p.ProviderError):
                p.answer(service,data)

    def test_reject_tool_requests_and_blocked_content(self):
        for service in p.CATALOG:
            data=example(service,'text')
            if service=='claude': data['content'].append(dict(type='tool_use'))
            if service=='gemini': data['candidates'][0]['content']['parts'].append(dict(functionCall={}))
            if service=='openai': data['output'].append(dict(type='function_call'))
            if service=='mistral': data['choices'][0]['message']['tool_calls']=[{}]
            with self.assertRaises(p.ProviderError):
                p.answer(service,data)
        blocked=example('gemini','text')
        blocked['promptFeedback']={'blockReason':'SAFETY'}
        with self.assertRaises(p.ProviderError):
            p.answer('gemini',blocked)

    def test_credential_checks(self):
        for secret in ['my API_KEY=value','/home/user/key','http://localhost:777/private',
                       self.accounts[1].key,'Bearer zzzzzzzzzzz','AIza'+'x'*35]:
            with self.assertRaises(h.Problem):
                h.ask(self.c,p.pool()[self.c],secret)
        self.wire.assert_not_called()
        with self.assertRaises(h.Problem):
            self.book.manual(1,1,'note',text=self.accounts[1].key)

    def test_intermediate_reply_is_screened(self):
        self.wire.side_effect=[example('claude','/home/user/private')]
        self.book.run_plan(self.plan())
        self.assertEqual(self.wire.call_count,1)
        self.assertEqual(self.book.active()['state'],'Blocked')

    def test_only_required_inputs(self):
        t=self.book.manual(1,1,'note',text='private note')
        t=self.book.manual(1,t['rev'],'reply','Claude','pasted draft')
        self.book.run_plan(self.book.plan(1,t['rev'],'critique',self.m,p.pool()[self.m],cloud=True))
        body=self.calls[0][3]['messages'][1]['content']
        self.assertIn('pasted draft',body)
        self.assertNotIn('private note',body)

    def test_reject_targets(self):
        for name in ['a/b','../foo','https://bad.example','x?y','sk-fake-secret','x\r\ny','']:
            with self.assertRaises(p.ProviderError):
                p.Account('gemini',name,'dummy-token')
        with self.assertRaises(p.ProviderError):
            p.Account('other','valid','dummy-token')

    def test_mixed_local_and_cloud(self):
        d='1'*64
        with mock.patch.object(h,'models',return_value={'demo':d}),mock.patch.object(h,'ollama',
                side_effect=[{},dict(done=True,model='demo',message=dict(role='assistant',content='a local draft'))]):
            with self.assertRaises(h.Problem):
                self.book.plan(1,1,'cycle','demo',d,(self.g,p.pool()[self.g]),(self.m,p.pool()[self.m]))
            self.book.run_plan(self.book.plan(1,1,'cycle','demo',d,(self.g,p.pool()[self.g]),(self.m,p.pool()[self.m]),True))
        self.assertEqual([x[0] for x in self.calls],['gemini','mistral'])
        self.assertIn('a local draft',str(self.calls[-1][3]))
        self.assertEqual(self.book.active()['state'],'Review')

    def test_redirect_and_transport_limits(self):
        with mock.patch.object(p,'transport',ORIGINAL_TRANSPORT),mock.patch.object(
                p.http.client,'HTTPSConnection') as conn:
            r=conn.return_value.getresponse.return_value
            statuses=(301,307,401,403,404,429,500,200)
            for status in statuses:
                r.status=status
                r.read.return_value=b' '*(p.LIMIT+1)
                with self.assertRaises(h.Problem):
                    h.ask(self.c,p.pool()[self.c],'hello')
            self.assertEqual(conn.call_count,len(statuses))
            self.assertEqual(r.read.call_count,1)
            self.assertEqual(conn.return_value.close.call_count,len(statuses))

    def test_reopen_proof(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(h.prove_cycle([self.c,self.g,self.o]),0)
        self.assertNotIn(self.brief,str(self.calls))
        self.assertEqual(self.book.active()['rev'],1)

    def test_manual(self):
        for n,service in enumerate(p.MANUAL):
            self.book.manual(1,n+1,'reply',service,service+' sample')
        self.wire.assert_not_called()


ORIGINAL_TRANSPORT=p.transport


def run():
    print("Offline only • simulated replies • no charges or saved Hub tasks",flush=True)
    result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(RouteChecks))
    if result.wasSuccessful():
        print("PASS  Claude, Gemini, OpenAI, Mistral, local and manual routing checks")
    return int(not result.wasSuccessful())
