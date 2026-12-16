"""Isolated extension of the existing transfer proposal. No live host or scheduler."""
from transfer import Boundary,route_valid,identifier,uid,require

def transition(host,controller,*,phase):
    require(phase in ('retire','adopt'),'PHASE')
    with host.schedule_transfer_guard(controller) as guard:
        b=guard.boundary
        db=guard.connection
        expiry=guard.expires_ns
        require(type(b) is Boundary and route_valid(b) and uid(b.owner) and
                all(identifier(i) for i in (b.scheduler,b.boot,b.outgoing,b.incoming,b.last_event))
                and b.incoming!=b.outgoing and b.revision<2**63-2 and type(expiry) is int,'BOUNDARY')
        outer=None
        if phase=='retire':
            obtain=getattr(guard,'current_outer_drain',None)
            verify=getattr(guard,'verify_outer_drain',None)
            require(callable(obtain) and callable(verify),'NO_OUTER_GUARD')
            outer=obtain(b)
        def validate():
            require(host.owner==b.owner and guard.boundary is b and guard.connection is db
                    and guard.expires_ns==expiry and guard.valid_for(controller,b) is True
                    and guard.authorized_phase(phase,b) is True,'AUTHORITY')
            if phase=='retire':
                require(outer is not None and obtain(b) is outer and
                        verify(b,outer) is True and outer.boundary is b and
                        outer.all_claim_paths_fenced is True and
                        outer.wrapper_complete is True and outer.job_terminal is True and
                        outer.delivery_reconciled is True and
                        outer.pending_claims==() and type(outer.pending_claims) is tuple and
                        outer.pending_handoffs==() and type(outer.pending_handoffs) is tuple,
                        'OUTER_DRAIN_UNVERIFIED')
            now=host.boottime_ns()
            require(type(now) is int and 0<now<min(expiry,b.due_ns),'EXPIRED')
        require(db.isolation_level is None and not db.in_transaction,'TX')
        validate()
        db.execute('BEGIN IMMEDIATE')
        try:
            validate()
            last=db.execute("""SELECT event,record_digest,next_ns,revision,boot,owner,session
              FROM minute_completions WHERE scheduler=? ORDER BY revision DESC LIMIT 2""",
              (b.scheduler,)).fetchall()
            require(last and tuple(last[0])==(b.last_event,b.last_digest,b.due_ns,
                b.revision-1,b.boot,b.owner,b.outgoing) and
                (len(last)==1 or last[1][3]<b.revision-1),'HISTORY')
            key=(b.scheduler,b.revision,b.outgoing,b.last_event)
            if phase=='retire':
                require(not db.execute("SELECT 1 FROM retired WHERE scheduler=? AND generation>=?",key[:2]).fetchone(),'REPLAY')
                db.execute('INSERT INTO retired(scheduler,generation,session,event) VALUES(?,?,?,?)',key)
            else:
                require([tuple(r) for r in db.execute("SELECT scheduler,generation,session,event FROM retired WHERE scheduler=? AND generation>=?",key[:2])]==[key],'RETIREMENT')
            adopt=int(phase=='adopt')
            n=db.execute("""UPDATE minute_schedule SET enabled=?,session=?,revision=revision+1
                WHERE scheduler=? AND owner=? AND boot=? AND session=? AND revision=? AND
                due_ns=? AND active_event IS NULL AND enabled=? AND paused=0 AND stopped=0""",
                (adopt,b.incoming if adopt else b.outgoing,b.scheduler,b.owner,b.boot,b.outgoing,
                 b.revision+adopt,b.due_ns,1-adopt)).rowcount
            require(n==1,'HELD')
            validate()
            db.execute('COMMIT')
            if phase=='adopt':
                validate()
                return adopted_record(db,b)
        except BaseException:
            if db.in_transaction:db.execute('ROLLBACK')
            raise
    # No permission to start. Independently revalidate under execution admission.

def adopted_record(db,b):
    """Check the exact committed generation before activating a prepared session.
    This read conveys no authority. Caller holds the existing manager guard.
    """
    require(type(b) is Boundary and route_valid(b) and not db.in_transaction,'BOUNDARY')
    rows=db.execute("""SELECT m.owner,m.boot,m.session,m.revision,m.due_ns,
                   t.generation,t.session,t.event,c.record_digest,c.next_ns
            FROM minute_schedule m JOIN retired t ON m.scheduler=t.scheduler
            JOIN minute_completions c ON c.scheduler=t.scheduler AND c.event=t.event
            WHERE m.scheduler=? AND m.enabled=1 AND m.paused=0 AND m.stopped=0
            AND m.active_event IS NULL AND t.generation>=?
            AND c.session=t.session AND c.revision=t.generation-1
            AND c.owner=m.owner AND c.boot=m.boot""",(b.scheduler,b.revision)).fetchall()
    expected=(b.owner,b.boot,b.incoming,b.revision+2,b.due_ns,b.revision,
              b.outgoing,b.last_event,b.last_digest,b.due_ns)
    require([tuple(row) for row in rows]==[expected],'ADOPTION_UNCONFIRMED')
    return expected
