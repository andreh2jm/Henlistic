from solus_brain.killswitch import KillSwitch


def test_single_esc_does_nothing():
    ks = KillSwitch()
    assert ks.on_escape(1.0) is False
    assert ks.stopped is False


def test_double_esc_stops():
    ks = KillSwitch(window_s=1.0)
    assert ks.on_escape(1.0) is False
    assert ks.on_escape(1.4) is True
    assert ks.stopped is True
    assert ks.reason == "Esc pressed twice"


def test_slow_second_esc_does_not_stop():
    ks = KillSwitch(window_s=1.0)
    ks.on_escape(1.0)
    assert ks.on_escape(2.5) is False
    assert ks.stopped is False
