"""Offline manager integration proposal. No startup, scheduling or dispatch API.
Both executors must already obey the SAME durable claim and session fence.
"""
from dataclasses import dataclass
import uuid
import re

class Hold(Exception):
    pass

def require(ok,label):
    if not ok:
        raise Hold(label)

def identifier(x):
    return type(x) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,95}',x)

def sha(x):
    return type(x) is str and re.fullmatch('[a-f0-9]{64}',x)

def uid(x):
    try:
        return type(x) is str and str(uuid.UUID(x))==x and uuid.UUID(x).int!=0
    except ValueError:
        return False

@dataclass(frozen=True)
class Boundary:
    scheduler:str
    owner:str
    boot:str
    outgoing:str
    incoming:str
    revision:int
    due_ns:int
    last_event:str
    last_digest:str

def route_valid(b):
    return (type(b.revision) is int and 0<b.revision<2**63-1 and
            type(b.due_ns) is int and 0<b.due_ns<2**63 and sha(b.last_digest))
