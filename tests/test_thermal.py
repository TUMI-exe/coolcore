from coolcore.thermal import CRITICAL, NORMAL, WARNING, ThermalGuard


def feed(g, start, seconds, temp, step=1.0):
    changes = []
    t = start
    while t < start + seconds:
        c = g.update(t, temp)
        if c:
            changes.append((t, c))
        t += step
    return t, changes


def test_brief_spike_does_not_trigger():
    g = ThermalGuard(warning=85, critical=95, sustain_s=30, recover_s=60, hysteresis=8)
    t, _ = feed(g, 0, 60, 60)
    t, ch = feed(g, t, 10, 92)          # 10 s spike
    t, ch2 = feed(g, t, 60, 60)
    assert g.state == NORMAL
    assert not ch and not ch2


def test_sustained_heat_then_recovery_with_hysteresis():
    g = ThermalGuard(warning=85, critical=95, sustain_s=30, recover_s=60, hysteresis=8)
    t, _ = feed(g, 0, 30, 60)
    t, ch = feed(g, t, 40, 88)
    assert g.state == WARNING
    # dropping just under the warning threshold is not enough (hysteresis)
    t, _ = feed(g, t, 120, 83)
    assert g.state == WARNING
    t, ch = feed(g, t, 120, 70)
    assert g.state == NORMAL


def test_critical_and_unknown():
    g = ThermalGuard(warning=85, critical=95, sustain_s=20, recover_s=40, hysteresis=8)
    t, _ = feed(g, 0, 40, 97)
    assert g.state == CRITICAL
    g.update(t, None)
    assert g.state == "unknown"
