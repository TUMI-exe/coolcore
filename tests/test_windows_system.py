"""Real Windows API round-trips. Only run on a disposable Windows machine (CI or a VM):
set COOLCORE_ALLOW_SYSTEM_TESTS=1. Every change is restored and verified."""
import os
import sys

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("COOLCORE_ALLOW_SYSTEM_TESTS") != "1",
    reason="needs a disposable Windows machine")


def test_power_settings_roundtrip(tmp_path):
    from coolcore.changes import ChangeManager
    from coolcore.journal import Journal
    cm = ChangeManager(Journal(tmp_path / "j.json"))
    before = {k: cm.ops.read_power(k) for k in ("max_state", "boost")}
    overlay_before = cm.ops.get_overlay()
    plan = cm.plan_mode("cooling")
    print("plan:", [(c.label, c.original_text, c.new_text) for c in plan.changes], plan.notes)
    rep = cm.apply(plan, "user")
    print("apply:", rep)
    rep = cm.restore_all()
    print("restore:", rep)
    assert not rep.failed
    assert {k: cm.ops.read_power(k) for k in ("max_state", "boost")} == before
    assert cm.ops.get_overlay() == overlay_before


def test_startup_approved_roundtrip(tmp_path):
    from coolcore import startup
    from coolcore.changes import ChangeManager
    from coolcore.journal import Journal
    cm = ChangeManager(Journal(tmp_path / "j.json"))
    ref = {"scope": "user", "subkey": "Run", "name": "CoolCoreCITestEntry"}
    assert startup.read_approved(ref) is None
    cm.apply(cm.plan_startup(ref, "CoolCoreCITestEntry", False), "user")
    assert startup.parse_approved(startup.read_approved(ref)) is False
    rep = cm.restore_all()
    assert not rep.failed and startup.read_approved(ref) is None
    assert isinstance(startup.list_items(), list)


def test_efficiency_mode_roundtrip(tmp_path):
    import subprocess
    import time
    from coolcore import winapi
    from coolcore.changes import ChangeManager
    from coolcore.journal import Journal
    from coolcore.processes import ProcessScanner
    child = subprocess.Popen([sys.executable, "-c", "import time\nwhile True: time.sleep(0.05)"])
    try:
        time.sleep(0.5)
        p = [x for x in ProcessScanner().scan() if x.pid == child.pid][0]
        before = winapi.get_power_throttling(child.pid)
        print("throttling before:", before)
        import psutil
        assert before is not None, "GetProcessInformation(ProcessPowerThrottling) failed"
        pr0 = psutil.Process(child.pid).nice()
        r = winapi.set_power_throttling(child.pid, 1, 1)
        print("EcoQoS-only probe:", r, "priority", int(pr0), "->", int(psutil.Process(child.pid).nice()))
        winapi.set_power_throttling(child.pid, *before)
        print("after reset:", int(psutil.Process(child.pid).nice()), winapi.get_power_throttling(child.pid))
        if int(psutil.Process(child.pid).nice()) != int(pr0):
            psutil.Process(child.pid).nice(pr0)
        cm = ChangeManager(Journal(tmp_path / "j.json"))
        plan = cm.plan_process(p, protected=False)
        rep = cm.apply(plan, "user")
        print("apply:", rep)
        assert not rep.failed
        if before is not None:
            assert winapi.get_efficiency(child.pid) is True
        cm.restore_all()
        assert winapi.get_power_throttling(child.pid) == before
    finally:
        child.kill()
