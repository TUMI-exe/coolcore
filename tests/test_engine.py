"""Engine safety rules: Safe Test Mode, allowlist-only automation, STOP & RESTORE."""
import time

import pytest

from coolcore import winapi
from coolcore.config import Settings
from coolcore.journal import Journal
from coolcore.optimizer import OptimizerEngine
from coolcore.storage import Storage
from tests.mocks import ABOVE, NORMAL, FakeMonitor, MockOps, P, Snap


FG = {"pid": None}


@pytest.fixture
def env(tmp_path, monkeypatch):
    FG["pid"] = None
    monkeypatch.setattr(winapi, "foreground_pid", lambda: FG["pid"])
    ops = MockOps()
    eng = OptimizerEngine(Settings(tmp_path / "s.json"), Storage(tmp_path / "d.db"), FakeMonitor(),
                          Journal(tmp_path / "j.json"), ops)
    eng.start()
    return eng, ops


def run(eng, plist, n, temp=None):
    for _ in range(n):
        eng.on_snapshot(Snap(plist, temp=temp))


def unlock(eng, approve=("miner.exe",)):
    eng.settings.set("safety_acknowledged", True)
    eng.set_safe_mode(False)
    eng.settings.set("manual_test_passed", True)
    for a in approve:
        eng.settings.approve_app(a)
    eng.settings.set("optimiser_enabled", True)


def test_first_launch_is_safe_and_read_only(env):
    eng, ops = env
    assert eng.safe_mode and not eng.auto_active
    ops.add_proc(10)
    run(eng, [P(10, "miner.exe", 60)], 6)
    recs = eng.recommendations()
    assert recs and recs[0]["status"] == "Not applied"
    assert recs[0]["recommendation"] == "Enable Efficiency Mode"
    rep = eng.apply_plans([eng.plan_for(recs[0]["proc"])], "user")
    assert rep.skipped and not rep.applied
    rep = eng.apply_mode("cooling", eng.plan_mode("cooling"))
    assert rep.skipped
    assert ops.calls == [] and eng.journal.entries == []


def test_automatic_is_off_by_default_and_gated(env):
    eng, _ = env
    eng.settings.set("optimiser_enabled", True)
    assert not eng.auto_active and len(eng.auto_blockers()) == 4
    unlock(eng)
    assert eng.auto_active


def test_automatic_only_touches_allowlisted_background_apps(env):
    eng, ops = env
    unlock(eng, approve=("miner.exe",))
    for pid in (10, 11, 12, 13):
        ops.add_proc(pid)
    plist = [P(10, "miner.exe", 60), P(11, "unknown.exe", 60), P(12, "fl64.exe", 60),
             P(13, "audiodg.exe", 60)]
    eng.settings.approve_app("fl64.exe")   # protected wins over approval
    run(eng, plist, 6)
    assert set(eng.restricted) == {10}


def test_foreground_app_is_never_auto_restricted_and_is_restored(env):
    eng, ops = env
    unlock(eng)
    ops.add_proc(10)
    FG['pid'] = 10
    run(eng, [P(10, "miner.exe", 60, foreground=True)], 6)
    assert eng.restricted == {}
    FG['pid'] = None
    run(eng, [P(10, "miner.exe", 60)], 6)
    assert 10 in eng.restricted
    FG['pid'] = 10
    eng.on_snapshot(Snap(None))
    assert eng.restricted == {}


def test_manual_test_passes_after_apply_and_restore(env):
    eng, ops = env
    eng.settings.set("safety_acknowledged", True)
    eng.set_safe_mode(False)
    ops.add_proc(20)
    p = P(20, "chrome.exe", 30)
    eng.processes = [p]
    rep = eng.apply_plans([eng.plan_for(p)], "user")
    assert rep.applied
    eng.restore_pid(20)
    assert eng.settings.get("manual_test_passed") is True


def test_no_sensor_means_no_temperature_actions(env):
    eng, ops = env
    unlock(eng)
    eng.settings.set("auto_cooling", True)
    eng.settings.set("power_changes_consent", True)
    t = time.time()
    for i in range(80):
        eng.on_snapshot(Snap(None, temp=None, ts=t + i))
    assert eng.mode == "smart" and ops.calls == []


def test_auto_cooling_with_sensor_applies_and_reverts(env):
    eng, ops = env
    unlock(eng)
    eng.settings.set("auto_cooling", True)
    eng.settings.set("power_changes_consent", True)
    t = time.time()
    for i in range(60):
        eng.on_snapshot(Snap(None, temp=92, ts=t + i))
    assert eng.mode == "cooling" and ops.power["max_state"] == [80, 70]
    for i in range(60, 400):
        eng.on_snapshot(Snap(None, temp=55, ts=t + i))
    assert eng.mode == "smart" and ops.power["max_state"] == [100, 100]


def test_stop_and_restore_reports_everything(env):
    eng, ops = env
    eng.settings.set("safety_acknowledged", True)
    eng.set_safe_mode(False)
    ops.add_proc(10)
    ops.add_proc(11)
    eng.processes = [P(10, "a.exe", 30), P(11, "b.exe", 30)]
    eng.apply_plans([eng.plan_for(p) for p in eng.processes], "user")
    eng.apply_mode("cooling", eng.plan_mode("cooling"))
    ops.procs[11]["priority"] = ABOVE        # user changed b.exe afterwards
    ops.fail_writes = {"boost"}
    eng.settings.set("optimiser_enabled", True)
    rep = eng.emergency_restore()
    assert eng.settings.get("optimiser_enabled") is False
    assert len(rep.skipped) == 1 and len(rep.failed) == 1
    assert len(rep.restored) == 5
    assert ops.procs[10]["priority"] == NORMAL and ops.procs[11]["priority"] == ABOVE
    assert eng.mode == "smart"


def test_exit_restores_temporary_changes_only(env):
    eng, ops = env
    eng.settings.set("safety_acknowledged", True)
    eng.set_safe_mode(False)
    ops.add_proc(10)
    eng.processes = [P(10, "a.exe", 30)]
    eng.apply_plans([eng.plan_for(eng.processes[0])], "user")
    ref = {"scope": "user", "subkey": "Run", "name": "X"}
    eng.apply_plans([eng.changes.plan_startup(ref, "X", False)], "user")
    eng.shutdown()
    assert ops.procs[10]["priority"] == NORMAL
    assert "X" in ops.startup                # deliberate startup choice is kept on exit
    assert [e["kind"] for e in eng.journal.active()] == ["startup"]
