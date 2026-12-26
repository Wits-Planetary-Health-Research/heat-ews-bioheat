"""Replay of the December 2026 alerts: the day number and start date must follow the whole heatwave.

The forecast source only gives the last 2 days of temperatures, so a heatwave older than that
can only be dated from what earlier runs saved in status.json.
"""
from datetime import datetime, timedelta, timezone
import json

import numpy as np
import pandas as pd
import pytest

from heatews import config, forecast, run

SAST = timezone(timedelta(hours=2))

# Median daily maximum (°C, bias-corrected) for the 14 days from each issue date, as published on the page that morning.
PUBLISHED = {
    17: [29.5, 30.6, 33.1, 32.2, 31.9, 33.1, 30.5, 24.9, 23.3, 24.1, 26.1, 27.2, 28.2, 28.9],
    18: [31.8, 33.6, 32.8, 32.3, 33.6, 32.3, 24.4, 23.6, 24.9, 26.8, 27.9, 29.2, 30.2, 30.1],
    19: [33.3, 31.3, 31.0, 32.8, 32.1, 24.5, 23.3, 24.9, 27.2, 28.8, 28.3, 29.5, 29.2, 28.4],
    20: [33.4, 28.8, 31.6, 31.1, 22.6, 21.7, 25.3, 27.6, 28.0, 29.5, 29.5, 28.4, 27.6, 26.3],
    21: [31.3, 31.7, 31.3, 20.4, 20.3, 25.3, 27.8, 27.1, 28.8, 29.8, 29.3, 26.6, 24.7, 25.7],
    22: [31.6, 32.2, 20.1, 20.9, 26.1, 29.1, 28.8, 30.0, 29.9, 28.0, 26.2, 23.5, 23.5, 24.6],
    23: [33.5, 21.0, 21.8, 27.4, 29.3, 28.8, 29.8, 31.4, 30.0, 27.1, 24.7, 23.2, 23.7, 25.1],
    24: [20.1, 21.3, 27.5, 29.6, 29.0, 28.6, 29.9, 27.8, 26.3, 23.8, 23.4, 23.9, 25.8, 25.6],
    25: [21.5, 27.0, 29.4, 28.0, 27.0, 29.0, 28.1, 25.6, 23.7, 22.8, 23.5, 25.0, 25.3, 25.2],
    26: [29.6, 30.4, 30.2, 27.2, 29.5, 29.0, 26.2, 23.4, 23.0, 23.5, 23.5, 25.2, 26.8, 26.7],
}
# What each day settled at once it was in the past. From the day's own morning run, except 17 Dec: that
# morning it sat just under the threshold (29.5), and the runs of 18 and 19 Dec both counted it as hot.
SETTLED = {15: 25.1, 16: 27.0, 17: 30.0, **{d: v[0] for d, v in PUBLISHED.items() if d > 17}}


@pytest.fixture
def morning(tmp_path, monkeypatch):
    """Run the alert for one December morning. Returns the 'Heatwave now' and 'Expected heatwave' email lines."""
    monkeypatch.setattr(run, "DOCS", tmp_path)
    monkeypatch.setattr(run, "STATE", tmp_path / "status.json")
    monkeypatch.setattr(run, "LOG", tmp_path / "runs.csv")
    monkeypatch.setattr(run, "MAPPING", tmp_path / "none.json")
    cfg = config.load()
    cfg["notify"]["mode"] = "daily_digest"   # so every morning gives an email to read
    bodies = []
    monkeypatch.setattr(run.notify, "send",
                        lambda msg, rec: bodies.append(msg.get_body(("plain",)).get_content()) or "sent")

    def go(day, median=None, past=None, fails=False):
        median = median or PUBLISHED[day]
        past = past or [SETTLED[day - 2], SETTLED[day - 1]]

        def fetch(lat, lon, model, days, past_days=0):
            if fails:
                raise forecast.FetchError("HTTP 503")
            temps = past[-past_days:] + median + [20.0]
            dates = pd.date_range(pd.Timestamp(f"2026-12-{day}") - pd.Timedelta(days=past_days), periods=past_days + 15)
            return dates, np.tile(np.asarray(temps, float), (51, 1)), {"fetched_utc": "x", "members": 51}

        bodies.clear()
        run.main(cfg=cfg, fetcher=fetch, now=datetime(2026, 12, day, 7, 5, tzinfo=SAST))
        lines = bodies[-1].splitlines() if bodies else []
        return (next((l for l in lines if l.startswith("Heatwave now")), None),
                next((l for l in lines if l.startswith("Expected heatwave")), None))
    go.state = tmp_path / "status.json"
    return go


def test_replay_17_to_24_december(morning):
    assert morning(17)[0] == "Heatwave now: no."
    got = {d: morning(d) for d in range(18, 24)}
    ends = {18: "Wed 23 Dec", 19: "Wed 23 Dec", 20: "Sun 20 Dec", 21: "Wed 23 Dec", 22: "Wed 23 Dec", 23: "Wed 23 Dec"}
    lengths = {18: 7, 19: 7, 20: 4, 21: 7, 22: 7, 23: 7}
    for d in got:
        assert got[d] == (f"Heatwave now: yes, day {d - 16}, likely to last until {ends[d]}.",
                          f"Expected heatwave: Thu 17 Dec to {ends[d]} ({lengths[d]} days)")
    assert morning(24)[0] == "Heatwave now: no."


def test_replay_25_to_29_december(morning):
    """A new heatwave starts again at day 1. From 27 Dec on, the 26 Dec forecast is taken to come true."""
    for d in range(17, 26):
        morning(d)
    assert morning(26) == ("Heatwave now: yes, day 1, likely to last until Mon 28 Dec.",
                           "Expected heatwave: Sat 26 Dec to Mon 28 Dec (3 days)")
    f = PUBLISHED[26]
    assert morning(27, f[1:] + [25.0], [21.5, 29.6])[0].startswith("Heatwave now: yes, day 2,")
    assert morning(28, f[2:] + [25.0] * 2, [29.6, 30.4])[0].startswith("Heatwave now: yes, day 3,")
    assert morning(29, f[3:] + [25.0] * 3, [30.4, 30.2])[0] == "Heatwave now: no."


def test_first_run_after_the_fix_reads_the_old_state_file(morning):
    """status.json written before this change has no heatwave_run_start."""
    morning.state.write_text(json.dumps({"status": "Activate", "last_good_date": "2026-12-19", "heatwave_now": True,
                                         "heatwave_start": "2026-12-17", "heatwave_end": "2026-12-23"}))
    assert morning(20)[0].startswith("Heatwave now: yes, day 4,")


def test_count_survives_a_morning_with_no_forecast(morning):
    for d in (17, 18, 19):
        morning(d)
    morning(20, fails=True)
    assert morning(21)[0].startswith("Heatwave now: yes, day 5,")


def test_second_run_the_same_day_does_not_add_a_day(morning):
    for d in (17, 18, 19, 20):
        morning(d)
    assert morning(20)[0].startswith("Heatwave now: yes, day 4,")


def test_saved_start_is_ignored_once_a_cool_day_breaks_the_run(morning):
    for d in (17, 18, 19):
        morning(d)
    # 19 Dec turns out cool after all, so the heat on 20 Dec is a new run
    assert morning(20, [31.0] * 14, [31.8, 28.0])[0].startswith("Heatwave now: yes, day 1,")


def test_saved_start_is_ignored_when_too_old_to_join_up(morning):
    for d in (17, 18):
        morning(d)
    # No runs on 19 to 21 Dec: nothing is known about 19 Dec, so the count starts at the first day seen
    assert morning(22)[0].startswith("Heatwave now: yes, day 3,")
