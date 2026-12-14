"""Short-lived immutable market snapshots for deferred chart analysis only."""
from collections import OrderedDict
import copy
import secrets
import threading
import time

_lock=threading.Lock()
_pages=OrderedDict()
TTL=20
CAPACITY=3


def stage(identity,page):
    # Retain the original two predecessor rows, which are needed by the rule.
    rows=page.pop('_analysis_rows',None)
    if rows is None or len(rows)>302:return None
    frozen=copy.deepcopy({**page,'bars':rows})
    now=time.monotonic();token=secrets.token_hex(16)
    with _lock:
        for key in list(_pages):
            if _pages[key][0]<now:_pages.pop(key)
        while len(_pages)>=CAPACITY:_pages.popitem(last=False)
        _pages[token]=(now+TTL,identity,frozen)
    return token


def take(token,identity):
    if not isinstance(token,str) or len(token)!=32:return None
    with _lock:
        value=_pages.get(token)
        if value is None:return None
        expires,expected,page=value
        if expires<time.monotonic():_pages.pop(token,None);return None
        if identity!=expected:return None
        _pages.pop(token)
    return page
