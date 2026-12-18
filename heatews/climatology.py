"""Pre-industrial (1850-1900) monthly climate at the site, for context in the email and on the page.

Values come from data/preindustrial_rmmch_cmip6_1850_1900.csv, built once by scripts/build_preindustrial.py
from CMIP6 historical runs. Nothing is fetched during the daily run. If the file is missing, the email and
page simply leave the line out.
"""
import calendar

import pandas as pd

from .config import ROOT

TABLE = ROOT / "data" / "preindustrial_rmmch_cmip6_1850_1900.csv"
SOURCE = "CMIP6 historical runs, 1850-1900"


def load(path=TABLE):
    try:
        return pd.read_csv(path).set_index("month")
    except (FileNotFoundError, pd.errors.EmptyDataError):
        return None


def month_line(month, table=None):
    """One plain-text line for the given calendar month, or None if there is no table."""
    t = load() if table is None else table
    if t is None or month not in t.index:
        return None
    r = t.loc[month]
    return (f"Pre-industrial {calendar.month_name[month]} at this site ({SOURCE}, "
            f"{int(r.n_models)} climate models): mean temperature {r.tmean_mean:.1f} °C (SD {r.tmean_sd:.1f}), "
            f"daily maximum {r.tmax_mean:.1f} °C (SD {r.tmax_sd:.1f}), "
            f"rainfall {r.rain_mean:.0f} mm (SD {r.rain_sd:.0f}).")


NOTE = ("SD is the year-to-year standard deviation, so roughly two years in three fell within one SD of the mean. "
        "The alerts use daily maximum temperature. Rainfall is matched to measured rain (GPCP, 1985-2014) and "
        "adjusted by the models' change since 1850-1900, because the models run about a third too wet here. "
        "Temperatures are the models' averages, not yet checked against local records.")
