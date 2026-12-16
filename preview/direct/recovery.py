"""Post-loss H1 diagnostics. No result authorizes execution or retry."""
from dataclasses import dataclass
from enum import Enum
from transfer import Boundary,route_valid,identifier,sha,uid

class Held(Enum):
    UNKNOWN='unknown'
    PRIOR_IMAGE='retired outside local store, prior image visible'
    RETIRED='retired, no successor authority'
    ABORTED='abort confirmed, current authority still requires revalidation'
    CONFLICT='inconsistent evidence'
    def __bool__(self):
        raise TypeError('H1 diagnostics cannot grant admission')

@dataclass(frozen=True)
class Request:
    boundary: Boundary
    transaction: str
    claims_digest: str
    sequence: int

@dataclass(frozen=True)
class Decision:
    request: Request
    outcome: str
    next_revision: int

def inspect_loss(db,request,manager):
    """Manager supplies independent authenticated current decision under guard.
    A missing capability, stale snapshot, conflicting record or I/O error holds.
    """
    try:
        if type(request) is not Request:return Held.UNKNOWN
        b=request.boundary
        if not (type(b) is Boundary and route_valid(b) and uid(b.owner) and
                all(identifier(i) for i in (request.transaction,b.scheduler,b.boot,
                    b.outgoing,b.incoming,b.last_event)) and b.incoming!=b.outgoing
                and sha(request.claims_digest) and type(request.sequence) is int
                and 0<request.sequence<2**63 and not db.in_transaction
                and db.execute('PRAGMA query_only').fetchone()[0]==1):
            return Held.UNKNOWN
        with manager.retirement_read_guard(request) as guard:
            decision=guard.current()
            if not (type(decision) is Decision and decision.request is request
                    and type(decision.next_revision) is int
                    and decision.outcome in ('retired','aborted')
                    and decision.next_revision==b.revision+int(decision.outcome=='retired')
                    and guard.verify_independent(request,decision) is True):
                return Held.UNKNOWN
            def rows(sql,*args):
                return [tuple(r) for r in db.execute(sql,(b.scheduler,*args))]
            db.execute('BEGIN')
            try:
                history=rows('''SELECT event,record_digest,next_ns,revision,boot,owner,session
                    FROM minute_completions WHERE scheduler=? AND revision>=? LIMIT 2''',b.revision-1)
                markers=rows('SELECT generation,session,event FROM retired WHERE scheduler=? AND generation>=? LIMIT 2',b.revision)
                schedule=rows('''SELECT owner,boot,session,revision,due_ns,active_event,
                        enabled,paused,stopped FROM minute_schedule WHERE scheduler=? LIMIT 2''')
            finally:
                db.execute('ROLLBACK')
            if guard.current() is not decision or guard.verify_independent(request,decision) is not True:
                return Held.UNKNOWN
            if history!=[(b.last_event,b.last_digest,b.due_ns,b.revision-1,b.boot,b.owner,b.outgoing)]:
                return Held.CONFLICT
            def state(delta):
                return [(b.owner,b.boot,b.outgoing,b.revision+delta,b.due_ns,None,1-delta,0,0)]
            if not markers and schedule==state(0):
                return Held.PRIOR_IMAGE if decision.outcome=='retired' else Held.ABORTED
            if (decision.outcome=='retired' and schedule==state(1) and
                markers==[(b.revision,b.outgoing,b.last_event)]):
                return Held.RETIRED
            return Held.CONFLICT
    except Exception:
        return Held.UNKNOWN
    return Held.UNKNOWN
