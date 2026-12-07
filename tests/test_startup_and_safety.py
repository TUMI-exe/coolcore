from coolcore import safety, startup


def test_approved_bytes_roundtrip():
    assert startup.parse_approved(None) is True
    assert startup.parse_approved(startup.approved_bytes(True)) is True
    assert startup.parse_approved(startup.approved_bytes(False)) is False
    assert len(startup.approved_bytes(False)) == 12


def test_startup_classification():
    assert safety.classify_startup("SecurityHealth", r"C:\Windows\system32\SecurityHealthSystray.exe")
    assert safety.classify_startup("RtkAudUService", r"C:\Windows\RtkAudUService64.exe")
    assert safety.classify_startup("Spotify", r"C:\Users\a\AppData\Roaming\Spotify\Spotify.exe") is None


def test_essential_and_security():
    assert safety.is_essential("csrss.exe")
    assert safety.is_essential("SVCHOST.EXE")
    assert not safety.is_essential("chrome.exe")
    assert safety.is_security("MsMpEng.exe")
    assert safety.is_security("avp.exe")
    assert safety.is_game_path(r"D:\SteamLibrary\steamapps\common\Game\game.exe".replace("\\", __import__("os").sep))


def test_audio_and_driver_processes_are_locked():
    from coolcore.processes import ProcInfo
    def mk(name):
        return ProcInfo(pid=100, name=name, exe=None, cpu=1, mem=1, priority=0, efficiency=None,
                        create_time=1.0, essential=safety.is_essential(name),
                        security=safety.is_security(name), game=False)
    for n in ("audiodg.exe", "FocusriteControl.exe", "RME TotalMix.exe", "voicemeeter.exe",
              "NVDisplay.Container.exe", "igfxEM.exe", "MsMpEng.exe", "csrss.exe"):
        assert mk(n).locked, n
    assert not mk("chrome.exe").locked
