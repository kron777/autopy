"""Local protocol tests, no credentials, model or running Codex required."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import unittest
import autopy
from codex_approvals import METHOD, RULE
from codex_live import Live, Hold, policy_for, unique


class Channel:
    def __init__(self):
        self.queue = []
        self.calls = []
        self.responses = []
        self.thread = dict(id='t', name='example', cwd='/work', ephemeral=False,
                           status=dict(type='active', activeFlags=['waitingOnApproval']))
        self.rule = {RULE: {'execpolicy_amendment': ['pwd']}}
        self.req = dict(id=0, method=METHOD, params=dict(threadId='t', turnId='v', itemId='i',
                        kind='command', startedAtMs=1000, cwd='/work', environmentId='local',
                        command='/bin/bash -lc pwd', proposedExecpolicyAmendment=['pwd'],
                        availableDecisions=['accept', self.rule, 'cancel']))
        self.turn = 'v'
        self.goal = None
        self.lose = self.race = False
        self.reviewer = 'user'

    def resolved(self, key=0, thread='t'):
        self.queue.append(dict(method='serverRequest/resolved',
                               params=dict(requestId=key, threadId=thread)))

    def ready(self, wait):
        return bool(self.queue)

    def read(self, end):
        return self.queue.pop(0)

    def write(self, msg):
        if 'result' in msg:
            self.responses.append(msg)
            if self.lose:
                raise TimeoutError()
            return
        m = msg['method']
        self.calls.append(m)
        if m == 'initialized':
            return
        if m == 'initialize':
            result = {}
        elif m == 'thread/read':
            result = dict(thread=self.thread)
        elif m == 'thread/resume':
            assert msg['params'] == {'threadId':'t', 'excludeTurns':True}
            result = dict(thread=self.thread, approvalsReviewer=self.reviewer, cwd='/work')
            self.queue.append(self.req)
        elif m == 'thread/turns/list':
            if self.race and self.calls.count(m) == 2:
                self.resolved()
            result = dict(data=[dict(id=self.turn, status='inProgress')])
        elif m == 'thread/goal/get':
            result = dict(goal=self.goal)
        else:
            raise AssertionError(m)
        self.queue.append(dict(id=msg['id'], result=result))


class TestLive(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.channel = Channel()
        self.logs = []
        self.p = self.channel.req['params']
        self.live = Live(self.channel, 't', '/work', self.guard, policy_for([], ['pwd']),
                         lambda *x: self.logs.append(x), 'example')

    def guard(self):
        if (self.root/'PAUSE').exists():
            raise autopy.Pause()

    def tick(self):
        with autopy.session(self.root, self.live.adapter.namespace) as c:
            return self.live.poll(c)

    def enable(self, mode="yes-all"):
        self.live = Live(self.channel, 't', '/work', self.guard, {},
                         lambda *x: self.logs.append(x), 'example', answer_mode=mode)

    def test_dynamic_rule_for_unlisted_python(self):
        import shlex
        argv = ['/usr/bin/python3', '-I', '-B', '-c', "print('fixture')"]
        rule = {RULE: {'execpolicy_amendment': argv[:]}}
        self.p.update(command=shlex.join(['/bin/bash', '-lc', shlex.join(argv)]),
                      proposedExecpolicyAmendment=argv,
                      availableDecisions=['cancel', 'acceptForSession', rule, 'accept'])
        self.assertEqual(self.tick(), "NEEDS_REVIEW")
        self.assertEqual(self.live.review_reason, "COMMAND_OUTSIDE_LIST")
        self.enable()
        self.assertEqual(self.tick(), "SUBMITTED")
        self.assertEqual(self.channel.responses, [dict(id=0, result=dict(decision=rule))])
        self.assertEqual(self.logs[-1][0], "YES_RULE")
        self.channel.resolved()
        self.assertEqual(self.tick(), 'CONFIRMED')
        self.channel.queue.append(deepcopy(self.channel.req))
        self.assertEqual(self.tick(), 'ALREADY_HANDLED')
        self.assertEqual(len(self.channel.responses), 1)

    def test_dynamic_unlisted_once(self):
        self.enable()
        self.p.update(command='printf other', availableDecisions=['cancel','accept'])
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses[0]['result'], {'decision':'accept'})
        self.assertEqual(self.logs[-1][0], "YES_ONCE")

    def test_dynamic_session(self):
        self.enable()
        self.p.update(command='printf another', availableDecisions=['acceptForSession','accept'])
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses[0]['result'], {'decision':'acceptForSession'})
        self.assertEqual(self.logs[-1][0], "YES_SESSION")

    def test_dynamic_once_mode_saves_nothing(self):
        self.enable('yes')
        self.p['availableDecisions'].append('acceptForSession')
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses[0]['result'], {'decision':'accept'})
        self.assertEqual(self.logs[-1][0], "YES_ONCE")

    def test_dynamic_reject_unrelated_prefix(self):
        self.enable()
        self.p['command'] = 'printf pwd'
        self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.assertEqual(self.live.review_reason, 'CHECK_PROPOSED_PREFIX')
        self.assertFalse(self.channel.responses)

    def script_offer(self, body="x='fixture'\nprint(x)"):
        import shlex
        argv = ['/usr/bin/python3', '-I', '-B', '-c', body]
        rule = {RULE: {'execpolicy_amendment': argv[:]}}
        self.p.update(command=shlex.join(['/bin/bash', '-lc', shlex.join(argv)]),
                      proposedExecpolicyAmendment=argv,
                      availableDecisions=[rule, 'acceptForSession', 'cancel', 'accept'])

    def test_multiline_offer_once_and_readback(self):
        self.script_offer()
        self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.enable()
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses, [dict(id=0, result=dict(decision='accept'))])
        self.assertEqual([e[0] for e in self.logs[-2:]], ['MULTILINE_RULE_NOT_SAVED', 'YES_ONCE'])
        self.channel.resolved()
        self.assertEqual(self.tick(), 'CONFIRMED')
        self.channel.queue.append(deepcopy(self.channel.req))
        self.assertEqual(self.tick(), 'ALREADY_HANDLED')
        self.assertEqual(len(self.channel.responses), 1)

    def test_script_once_mode(self):
        self.script_offer('if True:\r\n\tprint(42)')
        self.enable('yes')
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses[0]['result'], dict(decision='accept'))

    def test_multiline_requires_explicit_once(self):
        self.enable()
        self.script_offer()
        self.p['availableDecisions'].remove('accept')
        self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.assertEqual(self.live.review_reason, 'CHECK_ONE_TIME_OFFER')
        self.assertFalse(self.channel.responses)

    def test_multiline_reject_invalid_or_unrelated_offer(self):
        self.enable()
        for change in ('command', 'rule', 'duplicate', 'access', 'turn', 'cwd'):
            self.script_offer()
            original = deepcopy(self.p)
            if change == 'command':
                self.p['command'] = 'pwd'
            elif change == 'rule':
                self.p['availableDecisions'][0][RULE]['execpolicy_amendment'][-1] += ' '
            elif change == 'duplicate':
                self.p['availableDecisions'].append('accept')
            elif change == 'access':
                self.p['additionalPermissions'] = {}
            elif change == 'turn':
                self.p['turnId'] = 'old'
            else:
                self.p['cwd'] = '/other'
            self.assertEqual(self.tick(), 'NEEDS_REVIEW', change)
            self.p.clear()
            self.p.update(original)
        self.assertFalse(self.channel.responses)

    def test_script_reject_control_chars(self):
        self.enable()
        for char in ('\x00', '\x1b', '\x07', '\u202e', '\u200b'):
            self.script_offer('x=1\n#' + char)
            self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.assertFalse(self.channel.responses)

    def test_script_manual_resolution_wins(self):
        self.enable()
        self.script_offer()
        self.channel.race = True
        self.assertEqual(self.tick(), 'DEFERRED')
        self.assertFalse(self.channel.responses)

    def test_dynamic_scope_and_malformed(self):
        self.enable()
        for field, value in [('networkApprovalContext', {}), ('proposedNetworkPolicyAmendments', []),
                             ('additionalPermissions', {}), ('approvalId','nested'),
                             ('kind','writeStdin'), ('kind','humanCommand'), ('turnId','old'),
                             ('environmentId','remote'), ('cwd','/elsewhere'), ('command',None),
                             ('availableDecisions',None), ('availableDecisions',['cancel']),
                             ('availableDecisions',['accept','accept']),
                             ('proposedExecpolicyAmendment',['pwd',{}])]:
            with self.subTest(field=field):
                original = deepcopy(self.p)
                self.p[field] = value
                self.assertEqual(self.tick(), 'NEEDS_REVIEW')
                self.p.clear()
                self.p.update(original)
        self.assertFalse(self.channel.responses)

    def test_dynamic_pause_and_manual_resolution(self):
        self.enable()
        (self.root/'PAUSE').touch()
        self.assertRaises(autopy.Pause, self.tick)
        (self.root/'PAUSE').unlink()
        self.channel.race = True
        self.assertEqual(self.tick(), 'DEFERRED')
        self.assertFalse(self.channel.responses)

    def test_dynamic_file_prompt(self):
        self.enable()
        self.channel.req["method"] = "item/fileChange/requestApproval"
        self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.assertEqual(self.live.review_reason, 'NOT_COMMAND_APPROVAL')
        self.assertFalse(self.channel.responses)

    def test_dynamic_multiple_callbacks(self):
        self.enable()
        self.channel.queue.append(dict(self.channel.req, id=2))
        self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.assertEqual(self.live.review_reason, 'MULTIPLE_REQUESTS')
        self.assertFalse(self.channel.responses)

    def test_dynamic_flags(self):
        import os, sys
        from unittest.mock import patch
        self.addCleanup(os.umask, os.umask(0o077))
        import codex_live
        for flag, mode in [('--yes-all','yes-all'),('-y','yes-all'),('--yes','yes'),('-yes','yes')]:
            with self.subTest(flag=flag), patch.object(sys, 'argv', ['test', '--run', flag]), \
                    patch.object(codex_live, 'serve') as serve, patch.object(codex_live, 'report'):
                def target(args):
                    return 'codex', 't', '/work', self.root, self.guard, None
                self.assertEqual(codex_live.main(target), 0)
                self.assertEqual(serve.call_args.kwargs['answer_mode'], mode)

    def test_second_yes(self):
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses, [dict(id=0, result=dict(decision=self.channel.rule))])
        self.assertEqual(self.tick(), 'WAIT_READBACK')
        self.channel.resolved()
        self.assertEqual(self.tick(), 'CONFIRMED')
        self.assertNotIn('COMMAND_OK', [x[0] for x in self.logs])
        self.channel.queue.append(deepcopy(self.channel.req))
        self.assertEqual(self.tick(), 'ALREADY_HANDLED')
        self.assertEqual(len(self.channel.responses), 1)

    def test_first_yes(self):
        self.p.update(availableDecisions=['accept','cancel'], proposedExecpolicyAmendment=None)
        self.assertEqual(self.tick(), 'SUBMITTED')
        self.assertEqual(self.channel.responses[0]['result'], {'decision':'accept'})

    def test_wrong_target(self):
        self.channel.thread['name'] = 'other'
        self.assertRaises(Hold, self.tick)
        self.assertEqual(self.channel.responses, [])

    def test_manual_resolution_race(self):
        self.channel.race = True
        self.assertEqual(self.tick(), 'DEFERRED')
        self.assertEqual(self.channel.responses, [])

    def test_lost_connection(self):
        self.channel.lose = True
        self.assertEqual(self.tick(), 'DELIVERY_UNCERTAIN')
        self.assertEqual(self.tick(), 'WAIT_READBACK')
        self.assertEqual(len(self.channel.responses), 1)

    def test_foreign_receipts(self):
        self.tick()
        self.channel.resolved(thread='other')
        self.channel.resolved(key='0')
        self.assertEqual(self.tick(), 'WAIT_READBACK')

    def test_two_callbacks(self):
        self.channel.queue.append(dict(self.channel.req, id=2))
        self.assertEqual(self.tick(), 'NEEDS_REVIEW')
        self.assertFalse(self.channel.responses)

    def test_no_approval_flag(self):
        self.channel.thread['status']['activeFlags'] = ['waitingOnUserInput']
        self.assertEqual(self.tick(), 'WATCHING')
        self.assertNotIn('thread/resume', self.channel.calls)

    def test_holds(self):
        self.channel.goal = {'status':'paused'}
        self.assertEqual(self.tick(), 'GOAL_HELD')
        (self.root/'PAUSE').touch()
        self.assertRaises(autopy.Pause, self.tick)
        self.assertFalse(self.channel.responses)

    def test_automatic_reviewer(self):
        self.channel.reviewer = 'auto_review'
        self.assertRaises(Hold, self.tick)
        self.assertFalse(self.channel.responses)

    def test_untrusted_input(self):
        for key, value in [('command','/bin/bash -lc "pwd; date"'), ('environmentId','remote'),
                           ('cwd','/other'), ('turnId','old'), ('kind','humanCommand'),
                           ('approvalId','nested'), ('additionalPermissions',{}),
                           ('networkApprovalContext',{}), ('availableDecisions',['cancel'])]:
            with self.subTest(key=key):
                before = deepcopy(self.p)
                self.p[key] = value
                self.assertEqual(self.tick(), 'NEEDS_REVIEW')
                self.p.clear()
                self.p.update(before)
        self.assertFalse(self.channel.responses)

    def test_completion_bound(self):
        self.tick()
        def entry(item, code):
            return dict(method='item/completed', params=dict(threadId='t',turnId='v',
                        item=dict(id=item, type='commandExecution', status='completed',exitCode=code)))
        self.live.event(entry('other',0))
        self.live.event(entry('i',1))
        self.assertEqual(self.logs[-1][0], 'COMMAND_NOT_SUCCESSFUL')
        self.assertNotIn('COMMAND_OK', [x[0] for x in self.logs])

    def test_valid_completion(self):
        self.tick()
        self.live.event(dict(method='item/completed', params=dict(threadId='t',turnId='v',
                     item=dict(id='i',type='commandExecution',status='completed',exitCode=0))))
        self.assertEqual(self.logs[-1][0], 'COMMAND_OK')

    def test_duplicate_json(self):
        self.assertRaises(Hold, unique, [('command','x'),('command','y')])

    def test_policy(self):
        self.assertRaises(Hold, policy_for, [], ['git status && echo hi'])
        policy = policy_for(['git diff --check'], ['git status --porcelain=v1'])
        self.assertEqual(policy["/bin/bash -lc 'git diff --check'"], ())
        self.assertNotIn("git status", policy)
        self.assertNotIn("git diff --check --output=x", policy)


if __name__ == '__main__':
    unittest.main()
