"""Pre-industrial (1850-1900) monthly climate at RMMCH from CMIP6 historical runs.

Writes data/preindustrial_rmmch_cmip6_1850_1900.csv (12 rows, one per month) and
outputs/preindustrial_by_model.csv (one row per model and month). The daily run only reads the CSV;
this script is run by hand once (make preindustrial).

Source: CMIP6 historical, table Amon, member r1i1p1f1, every model on the public Pangeo Google Cloud
copy that has tas, tasmax and pr. One run per model, equal weight.
Site value: bilinear interpolation of each model's grid to the RMMCH point.

Per model and calendar month:
  mean   = average of the 51 yearly values (1850-1900)
  sd     = year-to-year standard deviation of those 51 values (natural variability in that model)
Across models (what the CSV holds):
  *_mean      = multi-model mean of the model means
  *_sd        = multi-model mean of the year-to-year SDs (the "typical year" spread)
  *_model_sd  = SD of the model means (how much the models disagree)

Needs xarray, zarr, gcsfs, scipy and cftime (not in requirements.txt; the daily run does not need them).
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from heatews import config  # noqa: E402

CATALOGUE = "https://storage.googleapis.com/cmip6/pangeo-cmip6.csv"
VARS = ["tas", "tasmax", "pr"]
YEARS = (1850, 1900)
MEMBER = "r1i1p1f1"
OUT = ROOT / "data" / "preindustrial_rmmch_cmip6_1850_1900.csv"
BY_MODEL = ROOT / "outputs" / "preindustrial_by_model.csv"


def stores():
    c = pd.read_csv(CATALOGUE)
    c = c[(c.experiment_id == "historical") & (c.table_id == "Amon") & (c.member_id == MEMBER)
          & c.variable_id.isin(VARS)]
    # Latest version only if a model has more than one
    c = c.sort_values("version").groupby(["source_id", "variable_id"]).tail(1)
    full = c.groupby("source_id").variable_id.nunique()
    c = c[c.source_id.isin(full[full == len(VARS)].index)]
    return {(r.source_id, r.variable_id): r.zstore for r in c.itertuples()}


def site_series(zstore, var, lat, lon):
    """Monthly values at the site: DataFrame with year, month, value. Works on any model calendar."""
    ds = xr.open_zarr(zstore, storage_options={"token": "anon"}, consolidated=True, use_cftime=True)
    da = ds[var].sortby("time")
    da = da.isel(time=(da.time.dt.year >= YEARS[0]) & (da.time.dt.year <= YEARS[1]))
    lon_name = "lon" if "lon" in da.dims else "longitude"
    lat_name = "lat" if "lat" in da.dims else "latitude"
    x = lon % 360 if da[lon_name].values.max() > 180 else lon
    p = da.interp({lat_name: lat, lon_name: x}, method="linear").load()
    v = p.values.astype(float)
    if var in ("tas", "tasmax"):
        v = v - 273.15                                   # K to degrees C
    else:
        v = v * 86400 * p.time.dt.days_in_month.values   # kg m-2 s-1 to mm per month (model calendar)
    df = pd.DataFrame({"year": p.time.dt.year.values, "month": p.time.dt.month.values, "value": v})
    return df.drop_duplicates(["year", "month"])


def main():
    cfg = config.load()
    lat, lon = cfg["site"]["latitude"], cfg["site"]["longitude"]
    z = stores()
    models = sorted({m for m, _ in z})
    rows = []
    for m in models:
        try:
            got = {v: site_series(z[(m, v)], v, lat, lon) for v in VARS}
        except Exception as e:  # a broken store should not stop the rest
            print(f"skip {m}: {type(e).__name__}: {e}")
            continue
        for v, s in got.items():
            n = len(s)
            if n != 12 * (YEARS[1] - YEARS[0] + 1) or s.value.isna().any():
                print(f"skip {m} {v}: {n} months, {int(s.value.isna().sum())} missing")
                break
        else:
            for v, s in got.items():
                for month, vals in s.groupby("month").value:
                    rows.append({"model": m, "variable": v, "month": month, "mean": vals.mean(),
                                 "sd": vals.std(ddof=1), "n_years": len(vals)})
            print(f"ok {m}")
    by = pd.DataFrame(rows)
    BY_MODEL.parent.mkdir(exist_ok=True)
    by.round(3).to_csv(BY_MODEL, index=False)
    agg = by.groupby(["variable", "month"]).agg(mean=("mean", "mean"), sd=("sd", "mean"),
                                                 model_sd=("mean", "std"), n_models=("model", "nunique"))
    out = pd.DataFrame({"month": range(1, 13)})
    for v, name in [("tas", "tmean"), ("tasmax", "tmax"), ("pr", "rain")]:
        a = agg.loc[v]
        out[f"{name}_mean"] = a["mean"].values
        out[f"{name}_sd"] = a["sd"].values
        out[f"{name}_model_sd"] = a["model_sd"].values
    out["n_models"] = agg.loc["tas", "n_models"].values
    out = out.round({c: 1 for c in out.columns if c not in ("month", "n_models")})
    out.to_csv(OUT, index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
