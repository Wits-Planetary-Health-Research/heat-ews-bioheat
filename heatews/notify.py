"""Email on status change. SMTP settings come from environment variables (GitHub Actions secrets):
SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM. Nothing is stored in the repo.

Recipients: the HEATEWS_RECIPIENTS secret (comma-separated), or HEATEWS_TEST_RECIPIENTS when HEATEWS_TEST=1.
Addresses are kept out of config.yaml because the repo is public. Config lists are a fallback.
"""
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape
import os
import re
import smtplib

from . import alert as A


def recipients(cfg, test=False, env=os.environ):
    key = "HEATEWS_TEST_RECIPIENTS" if test else "HEATEWS_RECIPIENTS"
    raw = env.get(key, "")
    # Accept commas, semicolons, spaces or new lines between addresses
    lst = [a.strip() for a in re.split(r"[,;\s]+", raw) if "@" in a]
    return lst or list(cfg["notify"]["test_recipients" if test else "recipients"] or [])


def should_send(prev, now, mode="on_change", today=None, daily_until=None, heatwave_now=False):
    """mode: on_change (only when the status changes), alerts (on change, and every day while there is a
    Watch, Prepare or Activate, or a heatwave is under way), daily_digest (every day). daily_until (a date)
    forces a daily email up to and including that day, whatever the mode."""
    if daily_until is not None and today is not None and today <= daily_until:
        return True
    if mode == "daily_digest":
        return True
    if mode == "alerts" and (now in A.ALERT_LEVELS or heatwave_now):
        return True
    return prev != now


def compose(result, issued, page_url, site, current=None, expected=None, cfg=None, month=None, chart=None):
    """Plain-text email, plus an HTML version with a status banner and the forecast chart.
    chart: dict(dates, members, thresh, pct) to embed the 14-day chart; leave out for text and banner only."""
    from . import climatology
    from .render import CHANCE_NOTE, CURRENT_NOTE, heatwave_lines, lead, level_key
    s = result["status"]
    label, head, meaning, _, level_line = lead(s, expected, current)
    msg = EmailMessage()
    subject = {A.ACTIVATE: "Activate heatwave visits", A.PREPARE: "Get ready, heatwave possible"}.get(s, head)
    msg["Subject"] = f"BioHEAT heat alert ({site}): {subject}"
    lines = [f"{label.upper()}: {head}.", meaning, ""]
    if s != A.NOT_UPDATED:
        now_line, when, visit = heatwave_lines(expected, current)
        if s in (A.ACTIVATE, A.PREPARE):
            if when:
                lines += [f"Expected heatwave: {when}", f"Visit window: {visit}", ""]
            else:
                lines += ["Heatwave dates not clear yet. Check tomorrow's update.", ""]
        lines.append(now_line)
        lines.append(f"Chance of a heatwave in the next 7 days: {round(result['frac_warning_window'] * 100)}%")
        lines.append(f"Chance of a heatwave in days 8 to 14: {round(result['frac_watch_window'] * 100)}%")
        lines += ["", CHANCE_NOTE, ""]
        if level_line:
            lines += [CURRENT_NOTE, level_line, ""]
        pre = climatology.month_line(month) if month else None
        if pre:
            lines += [pre, climatology.NOTE + " All 12 months are on the full forecast page.", ""]
        if cfg:
            lines.append("Levels:")
            lines += [f"{lvl}: {txt}" for lvl, txt in level_key(cfg)]
            lines.append("")
    lines += [f"Issued {issued}.", f"Full forecast: {page_url}"]
    msg.set_content("\n".join(lines))
    try:
        _add_html(msg, result, issued, page_url, current, expected, cfg, month, chart)
    except Exception as e:  # the plain-text alert must always go out
        print(f"HTML email skipped: {type(e).__name__}: {e}")
    return msg


def _p(text, style="margin:0 0 10px;"):
    return f"<p style='{style}'>{escape(text)}</p>"


def _add_html(msg, result, issued, page_url, current, expected, cfg, month, chart):
    from . import climatology
    from .render import CHANCE_NOTE, COLOURS, CURRENT_NOTE, chart_png, heatwave_lines, lead, level_key
    s = result["status"]
    label, head, meaning, c, level_line = lead(s, expected, current)
    font = "font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:#101828;"
    h = [f"<div style=\"{font}max-width:600px;margin:0 auto;line-height:1.45;font-size:15px;\">"]
    # Banner: the one thing people must see
    h.append(f"<div style='background:{c};color:#ffffff;padding:16px 18px;border-radius:6px;'>"
             f"<div style='font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;"
             f"opacity:.9;'>{escape(label)}</div>"
             f"<div style='font-size:22px;font-weight:700;line-height:1.25;margin:4px 0 6px;'>{escape(head)}</div>"
             f"<div style='font-size:15px;'>{escape(meaning)}</div></div>")
    img = ""
    if s != A.NOT_UPDATED:
        now_line, when, visit = heatwave_lines(expected, current)
        if s in (A.ACTIVATE, A.PREPARE):
            if when:
                h.append(f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
                         f"style='margin:10px 0;border:2px solid {c};border-radius:6px;'><tr>"
                         f"<td style='padding:10px 14px;'><div style='font-size:12px;color:#475467;'>Expected heatwave</div>"
                         f"<div style='font-weight:700;'>{escape(when)}</div></td>"
                         f"<td style='padding:10px 14px;'><div style='font-size:12px;color:#475467;'>Visit window</div>"
                         f"<div style='font-weight:700;'>{escape(visit)}</div></td></tr></table>")
            else:
                h.append(_p("Heatwave dates not clear yet. Check tomorrow's update.", "margin:10px 0;"))
        p7 = round(result["frac_warning_window"] * 100)
        p14 = round(result["frac_watch_window"] * 100)
        now_val = f"Yes, day {current['day_number']}" if current else "No"
        tiles = [("Heatwave now?", now_val, bool(current)), ("Chance, next 7 days", f"{p7}%", p7 >= 50),
                 ("Chance, days 8 to 14", f"{p14}%", p14 >= 50)]
        cells = "".join(
            f"<td width='33%' style='padding:10px 12px;border:1px solid #d0d5dd;vertical-align:top;'>"
            f"<div style='font-size:12px;color:#475467;'>{escape(k)}</div>"
            f"<div style='font-size:24px;font-weight:700;color:{c if hot else '#101828'};'>{escape(v)}</div></td>"
            for k, v, hot in tiles)
        h.append("<table role='presentation' width='100%' cellpadding='0' cellspacing='6' "
                 f"style='margin:6px -6px;border-collapse:separate;'><tr>{cells}</tr></table>")
        if chart is not None:
            cid = make_msgid(domain="heatews")
            img = chart_png(chart["dates"], chart["members"], chart["thresh"], f"P{chart['pct']}")
            h.append(f"<img src='cid:{cid[1:-1]}' width='560' alt='14-day forecast of daily maximum temperature "
                     f"against the heatwave threshold' style='display:block;width:100%;max-width:560px;height:auto;"
                     f"margin:8px 0;'>")
        h.append(_p(CHANCE_NOTE, "margin:0 0 12px;font-size:13px;color:#475467;"))
        if level_line:
            h.append(_p(f"{CURRENT_NOTE} {level_line}", "margin:0 0 12px;font-size:13px;color:#475467;"))
        pre = climatology.month_line(month) if month else None
        if pre:
            h.append(_p(pre, "margin:0 0 4px;font-size:13px;"))
            h.append(_p(climatology.NOTE, "margin:0 0 12px;font-size:13px;color:#475467;"))
        if cfg:
            rows = "".join(f"<tr><td style='padding:3px 10px 3px 0;font-weight:700;white-space:nowrap;"
                           f"vertical-align:top;color:{COLOURS[l]};'>{escape(l)}</td>"
                           f"<td style='padding:3px 0;'>{escape(t[0].upper() + t[1:])}</td></tr>"
                           for l, t in level_key(cfg))
            h.append(f"<table role='presentation' style='font-size:13px;margin:0 0 12px;'>{rows}</table>")
    h.append(f"<p style='margin:12px 0 0;'><a href='{escape(page_url)}' style='display:inline-block;"
             f"background:#101828;color:#ffffff;text-decoration:none;padding:10px 16px;border-radius:6px;"
             f"font-weight:600;'>Open the full forecast</a></p>")
    h.append(_p(f"Issued {issued}.", "margin:10px 0 0;font-size:12px;color:#475467;"))
    h.append("</div>")
    msg.add_alternative("".join(h), subtype="html")
    if img:
        msg.get_payload()[1].add_related(img, "image", "png", cid=cid)


def send(msg, recipients, env=os.environ):
    if not recipients:
        return "no recipients configured"
    host = env.get("SMTP_HOST")
    if not host:
        return "SMTP not configured"
    if not env.get("SMTP_USER") or not env.get("SMTP_PASSWORD"):
        return "SMTP credentials not set"
    msg["From"] = env.get("SMTP_FROM") or env["SMTP_USER"]
    msg["To"] = ", ".join(recipients)
    try:
        with smtplib.SMTP(host, int(env.get("SMTP_PORT") or 587), timeout=60) as s:
            s.starttls()
            s.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
            s.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        # A mail failure must never stop the page from updating
        return f"email failed: {type(e).__name__}: {e}"
    return f"sent to {len(recipients)}"
