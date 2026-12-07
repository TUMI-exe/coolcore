"""ChangeManager: plan -> approve -> apply -> verify -> journal -> restore (mocked system)."""
from coolcore import winapi
from coolcore.changes import ChangeManager
from coolcore.journal import Journal
from tests.mocks import ABOVE, NORMAL, MockOps, P

LOW = int(winapi.low_priority_value(False))
LOW_IDLE = int(winapi.low_priority_value(True))


def make(tmp_path):
    ops = MockOps()
    cm = ChangeManager(Journal(tmp_path / "j.json"), ops)
    return ops, cm


def test_plan_records_originals_and_disadvantages(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    plan = cm.plan_process(P(10, "chrome.exe", 20), protected=False)
    kinds = {c.kind for c in plan.changes}
    assert kinds == {"throttling", "priority"}
    assert plan.disadvantages and plan.benefit
    assert all(c.original is not None for c in plan.changes)


def test_locked_protected_and_unknown_originals_are_not_offered(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    assert not cm.plan_process(P(10, "audiodg.exe", 20), protected=False).eligible
    assert not cm.plan_process(P(10, "FocusriteControl.exe", 20), protected=False).eligible
    assert not cm.plan_process(P(10, "MsMpEng.exe", 20), protected=False).eligible
    assert not cm.plan_process(P(10, "FL64.exe", 20), protected=True).eligible
    ops.unreadable = {"throttling"}
    plan = cm.plan_process(P(10, "chrome.exe", 20), protected=False)
    assert {c.kind for c in plan.changes} == {"priority"}
    assert any("could not be restored reliably" in n for n in plan.notes)
    ops.unreadable = {"throttling", "priority"}
    assert not cm.plan_process(P(10, "chrome.exe", 20), protected=False).eligible


def test_apply_verify_journal_and_restore(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    rep = cm.apply(cm.plan_process(P(10, "chrome.exe", 20), False), "user")
    assert len(rep.applied) == 2 and rep.ok
    assert ops.procs[10]["priority"] == LOW and ops.procs[10]["throttling"] == [1, 1]
    assert len(cm.journal.active()) == 2
    # journal is persistent (crash recovery)
    assert len(Journal(tmp_path / "j.json").active()) == 2
    rep = cm.restore_all()
    assert len(rep.restored) == 2
    assert ops.procs[10]["priority"] == NORMAL and ops.procs[10]["throttling"] == [0, 0]
    assert cm.journal.active() == []


def test_failed_write_leaves_nothing_changed(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    ops.fail_writes = {"priority"}
    rep = cm.apply(cm.plan_process(P(10, "chrome.exe", 20), False), "user")
    assert len(rep.failed) == 1 and len(rep.applied) == 1
    assert ops.procs[10]["priority"] == NORMAL


def test_unverifiable_write_is_rolled_back(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    ops.ignore_writes = {"throttling"}
    rep = cm.apply(cm.plan_process(P(10, "chrome.exe", 20), False), "user")
    assert any("verified" in f for f in rep.failed)
    assert [e for e in cm.journal.entries if e["kind"] == "throttling"][0]["status"] == "failed"


def test_setting_changed_after_review_is_not_applied(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    plan = cm.plan_process(P(10, "chrome.exe", 20), False)
    ops.procs[10]["priority"] = LOW_IDLE         # changed by someone else before approval
    rep = cm.apply(plan, "user")
    assert any("changed after you reviewed" in s for s in rep.skipped)


def test_restore_does_not_overwrite_unrelated_changes(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    cm.apply(cm.plan_process(P(10, "chrome.exe", 20), False), "user")
    ops.procs[10]["priority"] = ABOVE         # user changed it in Task Manager afterwards
    rep = cm.restore_all()
    assert len(rep.skipped) == 1 and ops.procs[10]["priority"] == ABOVE
    assert len(rep.restored) == 1


def test_restore_when_app_closed(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    cm.apply(cm.plan_process(P(10, "chrome.exe", 20), False), "user")
    del ops.procs[10]
    rep = cm.restore_all()
    assert len(rep.restored) == 2 and not rep.failed


def test_failed_restore_is_reported(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    cm.apply(cm.plan_process(P(10, "chrome.exe", 20), False), "user")
    ops.fail_writes = {"priority", "throttling"}
    rep = cm.restore_all()
    assert len(rep.failed) == 2


def test_power_mode_plan_apply_restore(tmp_path):
    ops, cm = make(tmp_path)
    plan = cm.plan_mode("cooling")
    assert {c.kind for c in plan.changes} == {"overlay", "max_state", "boost"}
    cm.apply(plan, "user")
    assert ops.power["max_state"] == [80, 70] and ops.power["boost"] == [0, 0]
    assert ops.overlay == winapi.OVERLAY_BEST_EFFICIENCY
    rep = cm.restore_all()
    assert len(rep.restored) == 3
    assert ops.power == {"max_state": [100, 100], "boost": [2, 2]}
    assert ops.overlay == winapi.OVERLAY_BALANCED


def test_power_never_raises_cap_except_performance(tmp_path):
    ops, cm = make(tmp_path)
    ops.power["max_state"] = [60, 50]
    plan = cm.plan_mode("cooling")
    ms = [c for c in plan.changes if c.kind == "max_state"]
    assert not ms
    assert any(c.kind == "max_state" for c in cm.plan_mode("performance").changes)


def test_unreadable_power_setting_not_offered(tmp_path):
    ops, cm = make(tmp_path)
    ops.unreadable = {"boost", "overlay"}
    plan = cm.plan_mode("cooling")
    assert {c.kind for c in plan.changes} == {"max_state"}
    assert len(plan.notes) == 2


def test_startup_change_restores_missing_value(tmp_path):
    ops, cm = make(tmp_path)
    ref = {"scope": "user", "subkey": "Run", "name": "Spotify"}
    cm.apply(cm.plan_startup(ref, "Spotify", False), "user")
    assert ops.startup["Spotify"][0] == 3
    cm.restore_all()
    assert "Spotify" not in ops.startup


def test_crash_between_journal_and_apply(tmp_path):
    ops, cm = make(tmp_path)
    ops.add_proc(10)
    # Simulate a crash: journal entry written, change never applied.
    cm.journal.add("priority", {"pid": 10, "ctime": 1000.0, "name": "x.exe"}, "x.exe: priority",
                   NORMAL, LOW, "user", "g")
    j2 = Journal(tmp_path / "j.json")
    assert len(j2.active()) == 1
    rep = ChangeManager(j2, ops).restore_all()
    assert len(rep.restored) == 1 and ops.procs[10]["priority"] == NORMAL
