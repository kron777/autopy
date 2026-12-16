"""One call per existing scheduler observation, no extra timer or queue."""
from dataclasses import dataclass

PERIOD=60_000_000_000
@dataclass(frozen=True)
class Cursor:
    anchor:int
    last:int=-1
    observed:int=-1
    streak:int=0
    def tick(self,now,healthy):
        if (any(type(i)!=int for i in (self.anchor,self.last,self.observed,self.streak,now))
            or type(healthy)!=bool or self.anchor<0 or now<self.anchor
            or self.last< -1 or self.streak<0 or self.streak>self.last+1
            or (self.last==-1 and self.observed!=-1)
            or (self.last>=0 and (self.observed-self.anchor)//PERIOD!=self.last)
            or now<self.observed):
            raise ValueError('CLOCK_OR_CURSOR_INVALID')
        slot=(now-self.anchor)//PERIOD
        if slot==self.last:return self,'ALREADY_SEEN',0
        missed=slot-self.last-1
        pair=not missed and self.last>=0 and 45_000_000_000<=now-self.observed<=75_000_000_000
        streak=(self.streak+1 if pair else 1) if healthy else 0
        return Cursor(self.anchor,slot,now,streak),('HELD' if not healthy else
            'GAP' if missed else 'PAIR' if streak>=2 else 'FIRST'),missed
    def next_due(self):
        return self.anchor+(self.last+1)*PERIOD
