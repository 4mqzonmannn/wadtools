"""How hard an osu!mania difficulty is, now and at other speeds.

The star rating is osu!'s own calculation, and the patterns are ManiaMapAnalyser's by
Leo_Black. Dan estimates are there for those who add them, see bundle.py. All are JavaScript, joined in bundle.js and run by
QuickJS (quickjs.dll), which lets go of Python's lock while it works."""

import ctypes
import json
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
DAN = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'malody2osu', 'dan.js')


class Stopped(Exception):
    pass


class Engine:
    """One QuickJS. Belongs to the thread that made it, but for stop()."""

    def __init__(self, dan=''):
        dll = self.dll = ctypes.CDLL(os.path.join(HERE, 'quickjs.dll'))
        this, text = ctypes.c_void_p, ctypes.c_char_p
        for name, gives, takes in (('new', this, []), ('free', None, [this]),
                                   ('stop', None, [this, ctypes.c_int]), ('last', text, [this]),
                                   ('eval', ctypes.c_int, [this, text, text]),
                                   ('call', ctypes.c_int, [this, text, text, text])):
            call = getattr(dll, 'engine_' + name)
            call.restype, call.argtypes = gives, takes
        self.engine = dll.engine_new()
        if not self.engine:
            raise MemoryError('QuickJS did not start')
        with open(os.path.join(HERE, 'bundle.js'), 'rb') as fp:
            if dll.engine_eval(self.engine, fp.read(), b'bundle.js'):
                raise RuntimeError(dll.engine_last(self.engine).decode('utf-8', 'replace'))
        #An extra that does not load is only a missing extra.
        if dan and os.path.isfile(dan):
            dll.engine_eval(self.engine, read(dan), b'dan.js')

    def call(self, name, osu, extra=''):
        self.dll.engine_stop(self.engine, 0)
        failed = self.dll.engine_call(self.engine, name.encode(), osu, str(extra).encode())
        said = self.dll.engine_last(self.engine).decode('utf-8', 'replace')
        if failed:
            raise Stopped if 'interrupted' in said else RuntimeError(said)
        return json.loads(said)

    def stop(self):
        self.dll.engine_stop(self.engine, 1)

    def close(self):
        self.dll.engine_free(self.engine)


def read(path):
    with open(path, 'rb') as fp:
        return fp.read().replace(b'\0', b'')


class Analyst:
    """Works difficulties out on a thread of its own, what is on screen first.

    post((kind, path, value)) is called from that thread, with kind one of
      'overview'  notes, stars, density...      'patterns'  what it is made of
      'stars'     {rate: stars}                 'dan'       {rate: estimate}
    and value None when a file is not osu!mania or cannot be read."""

    def __init__(self, post):
        self.post = post
        self.wake = threading.Condition()
        self.path, self.rates, self.dans, self.others = None, [], [], []
        self.known = {}             #path: what has been worked out for it
        self.engine = self.thread = None
        self.broken = ''            #why there is no engine, if there is none

    def look(self, path, rates=(), dans=(), others=()):
        """What is wanted now: all of `path`, its stars at `rates` and its dan at `dans`,
        then the stars of `others`."""
        with self.wake:
            moved = path != self.path
            self.path, self.rates, self.dans, self.others = path, list(rates), list(dans), list(others)
            if moved and self.engine:
                self.engine.stop()
            self.wake.notify()
            if self.thread is None:
                self.thread = threading.Thread(target=self._work, daemon=True)
                self.thread.start()

    def forget(self):
        with self.wake:
            self.known = {}

    def get(self, path, kind, rate=None):
        found = self.known.get(path, {}).get(kind)
        return found if rate is None or found is None else found.get(rate)

    def _next(self):
        """(path, kind, extra) for the most useful thing not known yet, or None."""
        if self.path:
            known = self.known.get(self.path, {})
            if 'overview' not in known:
                return self.path, 'overview', None
            if known['overview']:
                missing = [r for r in self.rates if r not in known.get('stars', {})]
                if missing:
                    return self.path, 'stars', missing[:8]
                if 'patterns' not in known:
                    return self.path, 'patterns', None
                for rate in [1.0] + self.dans:
                    if rate not in known.get('dan', {}):
                        return self.path, 'dan', rate
        for path in self.others:
            if 'overview' not in self.known.get(path, {}):
                return path, 'overview', None
        return None

    def _work(self):
        try:
            self.engine = Engine(DAN)
        except Exception as e:
            self.broken = str(e) or type(e).__name__
            self.post(('broken', None, self.broken))
            return
        while True:
            with self.wake:
                while not (job := self._next()):
                    self.wake.wait()
                known = self.known
            path, kind, extra = job
            try:
                osu = read(path)
                if kind == 'stars':
                    value = dict(zip(extra, self.engine.call('stars', osu, json.dumps(extra))))
                elif kind == 'dan':
                    value = {extra: self.engine.call('dan', osu, extra)}
                else:
                    value = self.engine.call(kind, osu)
            except Stopped:
                continue
            except Exception:
                value = {r: None for r in extra} if kind == 'stars' else {extra: ''} if kind == 'dan' else None
            with self.wake:
                if known is not self.known:
                    continue        #forgotten meanwhile; the file may have changed
                mine = known.setdefault(path, {})
                #Replaced rather than changed, as the window may be reading the old one.
                mine[kind] = {**mine.get(kind, {}), **value} if kind in ('stars', 'dan') else value
            self.post((kind, path, value))
