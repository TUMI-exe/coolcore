"""In-memory mock of every system operation CoolCore performs (no real changes)."""
import time

from coolcore import winapi
from coolcore.processes import ProcInfo


NORMAL = int(winapi.normal_value())
ABOVE = int(winapi.above_normal_value())


class MockOps:
    def __init__(self):
        self.procs = {}          # pid -> {"ctime", "priority", "throttling"}
        self.power = {"max_state": [100, 100], "boost": [2, 2]}
        self.overlay = winapi.OVERLAY_BALANCED
        self.startup = {}
        self.power_supported = True
        self.fail_writes = set()     # kinds whose writes fail
        self.ignore_writes = set()   # kinds whose writes "succeed" but don't stick
        self.unreadable = set()      # kinds that can't be read
        self.calls = []

    def add_proc(self, pid, ctime=1000.0, priority=NORMAL, throttling=(0, 0)):
        self.procs[pid] = {"ctime": ctime, "priority": priority,
                           "throttling": list(throttling) if throttling is not None else None}

    def process_alive(self, pid, ctime):
        p = self.procs.get(pid)
        return p is not None and abs(p["ctime"] - ctime) < 1

    def _w(self, kind, fn):
        self.calls.append(kind)
        if kind in self.fail_writes:
            return winapi.Result(False, "Access denied (mock)", 5)
        if kind not in self.ignore_writes:
            fn()
        return winapi.Result(True)

    def get_priority(self, pid):
        if "priority" in self.unreadable or pid not in self.procs:
            return None
        return self.procs[pid]["priority"]

    def set_priority(self, pid, v):
        return self._w("priority", lambda: self.procs[pid].__setitem__("priority", v))

    def get_throttling(self, pid):
        if "throttling" in self.unreadable or pid not in self.procs:
            return None
        t = self.procs[pid]["throttling"]
        return list(t) if t is not None else None

    def set_throttling(self, pid, v):
        return self._w("throttling", lambda: self.procs[pid].__setitem__("throttling", list(v)))

    def read_power(self, key):
        return None if key in self.unreadable else list(self.power[key])

    def write_power(self, key, v):
        return self._w(key, lambda: self.power.__setitem__(key, list(v)))

    def get_overlay(self):
        return None if "overlay" in self.unreadable else self.overlay

    def set_overlay(self, g):
        return self._w("overlay", lambda: setattr(self, "overlay", g))

    def read_startup(self, ref):
        return self.startup.get(ref["name"])

    def write_startup(self, ref, v):
        def do():
            if v is None:
                self.startup.pop(ref["name"], None)
            else:
                self.startup[ref["name"]] = bytes(v)
        return self._w("startup", do)


class FakeMonitor:
    def __init__(self):
        self.demand = {}

    def need_processes(self, who, on):
        self.demand[who] = on


class Snap:
    def __init__(self, processes, temp=None, ts=None):
        self.ts = ts or time.time()
        self.cpu = 30.0
        self.ram_percent = 50.0
        self.cpu_temp = temp
        self.processes = processes


def P(pid, name, cpu, ctime=None, **kw):
    d = dict(pid=pid, name=name, exe=None, cpu=cpu, mem=100 << 20, priority=NORMAL, efficiency=None,
             create_time=ctime if ctime is not None else 1000.0, essential=False, security=False,
             game=False)
    d.update(kw)
    return ProcInfo(**d)
