"""The email goes out on every day of a heatwave, even when the level is No alert.

Replays 27 and 28 Dec 2026: No alert on both days with a heatwave under way, and no email on the second.
"""
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from heatews import alert as A, notify, run

SAST = timezone(timedelta(hours=2))


@pytest.fixture
def sent(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "DOCS", tmp_path)
    monkeypatch.setattr(run, "STATE", tmp_path / "status.json")
    monkeypatch.setattr(run, "LOG", tmp_path / "runs.csv")
    monkeypatch.setattr(run, "MAPPING", tmp_path / "none.json")
    out = []
    monkeypatch.setattr(run.notify, "send", lambda msg, rec: out.append(msg) or "sent")
    return out


def go(day, hot):
    """Run at 07:05 on `day` in Dec 2026 with 31 °C on the days in `hot` and 24 °C otherwise (threshold 29.5)."""
    def fetch(lat, lon, model, days, past_days=0, **kw):
        dates = pd.date_range(date(2026, 12, day) - timedelta(days=past_days), periods=days + past_days, freq="D")
        v = [31.0 if (d.month == 12 and d.day in hot) else 24.0 for d in dates]
        return dates, np.tile(v, (51, 1)), {"fetched_utc": "x", "members": 51}
    return run.main(fetcher=fetch, now=datetime(2026, 12, day, 7, 5, tzinfo=SAST))


def test_second_day_of_heatwave_at_no_alert_is_emailed(sent):
    go(26, hot=())                                       # No alert, first run
    n = len(sent)
    r = go(28, hot=(27, 28))                             # last day of a two-day heatwave: level is still No alert
    assert r["status"] == A.NO_ALERT
    assert len(sent) == n + 1
    assert "Heatwave now: yes, day 2" in sent[-1].get_body(("plain",)).get_content()


def test_quiet_days_stay_quiet(sent):
    go(26, hot=())
    n = len(sent)
    go(27, hot=())
    go(28, hot=())
    assert len(sent) == n


def test_quiet_again_once_the_heatwave_is_over(sent):
    go(28, hot=(27, 28))
    n = len(sent)
    assert go(29, hot=(27, 28))["status"] == A.NO_ALERT
    assert len(sent) == n


def test_other_modes_keep_their_meaning():
    d = date(2026, 12, 28)
    assert notify.should_send("No alert", "No alert", "alerts", d, None, heatwave_now=True)
    assert not notify.should_send("No alert", "No alert", "alerts", d, None)
    assert not notify.should_send("No alert", "No alert", "on_change", d, None, heatwave_now=True)


def test_replay_27_to_30_dec(sent):
    """The live chances: 45%, 31%, 20% and 37%, all No alert. The run log shows one email, on 27 Dec."""
    HOT, COOL = 31.0, 24.0

    def members(both=(), first=(), second=(), pair=()):
        """51 runs of 17 days (2 past). `pair` gives the two day indices the counts refer to."""
        m = np.full((51, 17), COOL)
        i, (a, b) = 0, pair
        for n, days in ((both, (a, b)), (first, (a,)), (second, (b,))):
            m[i:i + n, list(days)] = HOT
            i += n
        return m

    # 27 Dec: 23 runs hot today and tomorrow, 6 today only, 6 tomorrow only, so both medians are hot at a 45% chance
    d27 = members(23, 6, 6, (2, 3))
    d28 = members(16, 0, 0, (5, 6)); d28[:, [1, 2]] = HOT        # hot yesterday and today, 31% again on 31 Dec
    d29 = members(10, 0, 0, (4, 5)); d29[:, [0, 1]] = HOT        # over, 20% later in the week
    d30 = members(19, 20, 0, (2, 3)); d30[:, 0] = HOT            # one hot day, 37% that it runs on
    seen = []
    prev = go(26, hot=(29, 30))                                  # an alert level, so 27 Dec is a change
    assert prev["status"] in A.ALERT_LEVELS
    for day, m in ((27, d27), (28, d28), (29, d29), (30, d30)):
        def fetch(lat, lon, model, days, past_days=0, m=m, day=day, **kw):
            return pd.date_range(date(2026, 12, day) - timedelta(days=2), periods=17), m, {"fetched_utc": "x", "members": 51}
        n = len(sent)
        r = run.main(fetcher=fetch, now=datetime(2026, 12, day, 7, 5, tzinfo=SAST))
        assert r["status"] == A.NO_ALERT
        seen.append((round(r["frac_warning_window"] * 100), sent[-1]["Subject"].split(": ")[1] if len(sent) > n else None))
    assert seen == [(45, "Heatwave forecast from today"), (31, "Heatwave under way, day 2"), (20, None), (37, None)]
    assert all("Nothing to do" not in m.get_body(("plain",)).get_content() for m in sent[-2:])
