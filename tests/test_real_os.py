"""Real OS calls on a disposable child process (priority only; EcoQoS is Windows-only).

Runs on Linux and Windows. On Windows CI this exercises SetPriorityClass and
EcoQoS (SetProcessInformation / GetProcessInformation) for real."""
import os
import subprocess
import sys
import time

import psutil
import pytest

from coolcore import winapi
from coolcore.changes import ChangeManager, SystemOps
from coolcore.journal import Journal
from coolcore.processes import ProcessScanner


@pytest.fixture
def child():
    c = subprocess.Popen([sys.executable, "-c", "import time\nwhile True: time.sleep(0.05)"])
    time.sleep(0.5)
    # CI runners start processes at Below normal; give the child a normal starting priority.
    try:
        psutil.Process(c.pid).nice(winapi.normal_value())
    except psutil.Error:
        pass
    yield c
    c.kill()
    c.wait()


def find(pid):
    for p in ProcessScanner().scan():
        if p.pid == pid:
            return p
    raise AssertionError("child not found")


def test_real_apply_verify_restore(tmp_path, child):
    cm = ChangeManager(Journal(tmp_path / "j.json"), SystemOps())
    p = find(child.pid)
    plan = cm.plan_process(p, protected=False)
    assert plan.eligible, plan.reason
    if winapi.IS_WINDOWS and winapi.efficiency_supported():
        assert any(c.kind == "throttling" for c in plan.changes) or plan.notes
    rep = cm.apply(plan, "user")
    print("apply report:", rep.applied, rep.skipped, rep.failed)
    assert rep.applied and not rep.failed and not rep.skipped, rep
    assert int(psutil.Process(child.pid).nice()) == int(winapi.low_priority_value(False))
    rep = cm.restore_all()
    assert rep.restored and not rep.failed, rep
    assert int(psutil.Process(child.pid).nice()) == int(winapi.normal_value()), (
        rep, cm.journal.entries)


def test_headless_restore_helper(tmp_path, child, monkeypatch):
    monkeypatch.setenv("COOLCORE_DATA_DIR", str(tmp_path))
    from coolcore.app import headless_restore
    cm = ChangeManager(Journal(tmp_path / "recovery_journal.json"), SystemOps())
    cm.apply(cm.plan_process(find(child.pid), protected=False), "user")
    assert int(psutil.Process(child.pid).nice()) != int(winapi.normal_value())
    assert headless_restore(remove_autostart=False) == 0
    assert int(psutil.Process(child.pid).nice()) == int(winapi.normal_value())
    assert (tmp_path / "last_restore_report.json").exists()
