from belle_relay.limits import COOLDOWN, check_send_allowed, cooldown_after_strikes


def test_first_send_allowed():
    assert check_send_allowed([], 1000.0).allowed


def test_min_gap_three_seconds():
    d = check_send_allowed([1000.0], 1001.0)
    assert not d.allowed and d.reason == "too_fast" and d.retry_after == 2
    assert check_send_allowed([1000.0], 1003.0).allowed


def test_burst_of_five_then_refill():
    # 3 s apart refills 0.25 token per gap: sends 1-6 pass, the 7th hits the empty bucket
    hist = [1000.0 + 3 * i for i in range(6)]
    for i, t in enumerate(hist):
        assert check_send_allowed(hist[:i], t).allowed
    d = check_send_allowed(hist, hist[-1] + 3)
    assert not d.allowed and d.reason == "burst"
    assert 1 <= d.retry_after <= 12
    assert check_send_allowed(hist, hist[-1] + 3 + d.retry_after).allowed


def test_steady_one_per_twelve_seconds_never_blocks():
    hist: list[float] = []
    t = 0.0
    for _ in range(50):
        assert check_send_allowed(hist, t).allowed
        hist.append(t)
        t += 12.0


def test_hourly_cap():
    hist = [i * 59.0 for i in range(60)]  # 60 sends inside one hour, slow enough for the bucket
    d = check_send_allowed(hist, hist[-1] + 30)
    assert not d.allowed and d.reason == "hourly_cap"


def test_daily_cap():
    hist = [i * 280.0 for i in range(300)]  # 300 sends spread over ~23 h
    d = check_send_allowed(hist, hist[-1] + 280)
    assert not d.allowed and d.reason == "daily_cap"


def test_three_strikes_in_ten_minutes_cool_down():
    assert cooldown_after_strikes([100, 200], 300) == 0
    assert cooldown_after_strikes([100, 200, 300], 300) == 300 + COOLDOWN
    assert cooldown_after_strikes([0, 50, 900], 1000) == 0  # old strikes don't count
