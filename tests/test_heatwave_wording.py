"""When a heatwave is under way at No alert or Watch, the email and page must not say there is nothing to do.

The 27 Dec 2026 email opened "No heatwave expected in the next 14 days. Nothing to do." and then said a heatwave
was on day 1. Figures below are from the published runs of 27, 28 and 30 Dec 2026.
"""
import numpy as np
import pandas as pd
import pytest

from heatews import alert as A, config, notify, render

CONTRADICTIONS = ("No heatwave expected", "Nothing to do", "No action yet. Keep an eye")


def outputs(status, p7, p14, day=None, start="2026-12-27", end="2026-12-28", issued="x"):
    """Email subject, plain text and HTML, and the page, for one morning."""
    cfg = config.load()
    current = expected = None
    first = pd.Timestamp("2026-12-27")
    if day:
        s, e = pd.Timestamp(start), pd.Timestamp(end)
        first = s + pd.Timedelta(days=day - 1)
        current = {"start": s, "end": e, "day_number": day, "length_days": (e - s).days + 1, "runs_past_forecast": False}
        expected = A.expected_heatwave([], {}, cfg, current)
    result = {"status": status, "frac_warning_window": p7, "frac_watch_window": p14, "median": np.full(14, 28.0),
              "hw_median": np.zeros(14, bool), "member_prob_days": np.zeros(14)}
    msg = notify.compose(result, issued, "https://x", "RMMCH", current, expected, cfg)
    page = render.page(result, issued, "src", "RMMCH", list(pd.date_range(first, periods=14)), np.full((51, 14), 28.0),
                       np.full(14, 29.5), current=current, expected=expected, cfg=cfg)
    return msg["Subject"], msg.get_body(("plain",)).get_content(), msg.get_body(("html",)).get_content(), page


@pytest.mark.parametrize("status", [A.NO_ALERT, A.WATCH])
@pytest.mark.parametrize("day", [1, 2])
def test_no_contradiction_while_a_heatwave_is_under_way(status, day):
    for text in outputs(status, 0.45, 0.10, day):
        for c in CONTRADICTIONS:
            assert c not in text


def test_27_dec_first_day():
    subject, plain, html, page = outputs(A.NO_ALERT, 0.45, 0.10, day=1)
    assert subject == "BioHEAT heat alert (RMMCH): Heatwave forecast from today"
    assert plain.startswith("HEATWAVE NOW: Heatwave forecast from today.")
    for text in (plain, html, page):
        assert "Sun 27 Dec to Wed 30 Dec" in text        # visit window
        assert "Level today: No alert" in text


def test_28_dec_second_day():
    subject, plain, html, page = outputs(A.NO_ALERT, 0.31, 0.12, day=2)
    assert subject == "BioHEAT heat alert (RMMCH): Heatwave under way, day 2"
    assert "Heatwave now: yes, day 2, likely to last until Mon 28 Dec." in plain
    for text in (plain, html, page):
        assert "Sun 27 Dec to Wed 30 Dec" in text
        assert render.CURRENT_NOTE in text
    assert "Heatwave day" in page.split("Mon 28 Dec</td>")[1].split("</tr>")[0]
    assert "Heatwave day" not in page.split("Tue 29 Dec</td>")[1].split("</tr>")[0]


def test_30_dec_quiet_day_reads_as_before():
    subject, plain, html, page = outputs(A.NO_ALERT, 0.37, 0.06)
    assert subject.endswith("No heatwave expected in the next 14 days")
    assert plain.startswith("NO ALERT: No heatwave expected in the next 14 days.\nNothing to do.")
    assert "Level today" not in plain + html + page and render.CURRENT_NOTE not in plain + html + page


@pytest.mark.parametrize("status, subject", [(A.ACTIVATE, "Activate heatwave visits"),
                                             (A.PREPARE, "Get ready, heatwave possible")])
def test_activate_and_prepare_keep_their_wording(status, subject):
    s, plain, _, _ = outputs(status, 0.9, 0.1, day=2)
    assert s.endswith(subject)
    assert plain.startswith(f"{status.upper()}: {render.HEADLINE[status]}.\n{render.MEANING[status]}")
