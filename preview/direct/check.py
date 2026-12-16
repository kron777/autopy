from pathlib import Path
import sys,sqlite3,contextlib,types,unittest
root=Path(__file__).resolve().parent
assert sys.flags.isolated and sys.dont_write_bytecode
sys.path[:0]=[str(root)]
from readiness import transition
from transfer import Boundary
from transfer import Hold
from dataclasses import dataclass,replace

@dataclass(frozen=True)
class Drain:
    boundary: Boundary
    all_claim_paths_fenced: bool=True
    wrapper_complete: bool=True
    job_terminal: bool=True
    delivery_reconciled: bool=True
    pending_claims: tuple=()
    pending_handoffs: tuple=()

class Outer(unittest.TestCase):
    def setUp(self):
        b=Boundary('minute','11111111-1111-4111-8111-111111111111','boot','old','new',8,500,'prior','a'*64)
        self.drain=Drain(b)
        db=self.db=sqlite3.connect(':memory:',isolation_level=None)
        self.addCleanup(db.close)
        db.executescript("""
        CREATE TABLE minute_schedule(scheduler PRIMARY KEY,owner,boot,session,revision,due_ns,active_event,enabled,paused,stopped);
        CREATE TABLE minute_completions(scheduler,event,owner,boot,session,revision,next_ns,record_digest);
        CREATE TABLE retired(scheduler,generation,session,event);""")
        db.execute('INSERT INTO minute_schedule VALUES(?,?,?,?,8,500,NULL,1,0,0)',(b.scheduler,b.owner,b.boot,b.outgoing))
        db.execute('INSERT INTO minute_completions VALUES(?,?,?,?,?,7,500,?)',(b.scheduler,b.last_event,b.owner,b.boot,b.outgoing,b.last_digest))
        h=self.h=types.SimpleNamespace(connection=db,owner=b.owner,boundary=b,expires_ns=400,
            boottime_ns=lambda:100,valid_for=lambda c,x:x is b,authorized_phase=lambda p,x:p=='retire',
            current_outer_drain=lambda x:self.drain,verify_outer_drain=lambda x,d:d is self.drain)
        h.schedule_transfer_guard=lambda c:contextlib.nullcontext(h)
    def blocked(self):
        with self.assertRaises(Hold):transition(self.h,self,phase='retire')
        self.assertEqual(self.db.execute('select enabled,revision from minute_schedule').fetchone(),(1,8))
        self.assertEqual(self.db.execute('select count(*) from retired').fetchone()[0],0)
    def test_missing(self):
        del self.h.current_outer_drain
        self.blocked()
    def test_wrapper_idle_outer_running(self):
        self.drain=replace(self.drain,job_terminal=False)
        self.blocked()
    def test_pending(self):
        for k,v in [('pending_claims',('old',)),('pending_handoffs',('old',)),('all_claim_paths_fenced',False),('delivery_reconciled',False),('wrapper_complete',False)]:
            with self.subTest(k=k):
                self.drain=replace(Drain(self.h.boundary),**{k:v})
                self.blocked()
    def test_replaced_after_update(self):
        self.h.current_outer_drain=lambda x:replace(self.drain) if self.db.execute('select count(*) from retired').fetchone()[0] else self.drain
        self.blocked()
    def test_unauthenticated(self):
        self.h.verify_outer_drain=lambda x,d:False
        self.blocked()
    def test_drained(self):
        transition(self.h,self,phase='retire')
        self.assertEqual(self.db.execute('select enabled,revision from minute_schedule').fetchone(),(0,9))
if __name__=='__main__':unittest.main()
