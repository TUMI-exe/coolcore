import json
import time

from coolcore.config import Settings
from coolcore.storage import Storage


def test_settings_defaults_are_safe(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert s.get("safe_test_mode") is True
    assert s.get("optimiser_enabled") is False
    assert s.get("auto_cooling") is False
    assert "mixora.exe" in s.protected_exes() and "fl64.exe" in s.protected_exes()


def test_old_settings_are_migrated_to_safe_defaults(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"optimiser_enabled": True, "auto_cooling": True, "temp_warning": 80}))
    s = Settings(p)
    assert s.get("optimiser_enabled") is False and s.get("safe_test_mode") is True
    assert s.get("temp_warning") == 80


def test_settings_roundtrip(tmp_path):
    s = Settings(tmp_path / "s.json")
    s.set("temp_warning", 80)
    assert Settings(tmp_path / "s.json").get("temp_warning") == 80
    assert s.add_protected("MyDaw")
    assert "mydaw.exe" in s.protected_exes()
    s.remove_protected("mydaw.exe")
    assert s.approve_app("Chrome.exe") and "chrome.exe" in s.approved_exes()
    s.reset(keep_protected=True)
    assert s.get("temp_warning") == 85 and "chrome.exe" in s.approved_exes()


def test_history_batch_and_prune(tmp_path):
    st = Storage(tmp_path / "db.sqlite")
    now = time.time()
    st.add_history(now - 10 * 86400, {"cpu": 50})
    st.add_history_many([(now - i * 10, {"cpu": i, "ram": 40}) for i in range(30)])
    assert 1 <= len(st.history(now - 3600, max_points=10)) <= 11
    st.prune(7)
    stats = st.history_stats(0)
    assert stats["count"] == 30 and stats["cpu_temp"] == (None, None)
