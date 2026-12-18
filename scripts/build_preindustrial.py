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

Rainfall is corrected to measured rain, because the models run about 30% too wet here
(see outputs/preindustrial_rain_check.csv):
  for each model, ratio = model rain 1850-1900 / the same model's rain over REF_YEARS
  rain_mean = GPCP observed mean over REF_YEARS x multi-model mean ratio
  rain_sd   = GPCP observed year-to-year SD over REF_YEARS x the same ratio
The raw model values are kept as rain_raw_mean and rain_raw_sd. Temperatures are raw model values.
GPCP v2.3 monthly (gauge plus satellite, 2.5 degrees) is read from NOAA's public copy on AWS.

Needs xarray, zarr, gcsfs, scipy, cftime and h5netcdf (not in requirements.txt; the daily run does not need them).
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
RAIN_CHECK = ROOT / "outputs" / "preindustrial_rain_check.csv"
REF_YEARS = (1985, 2014)   # last 30 years of the CMIP6 historical runs, also covered by GPCP
GPCP = "https://noaa-cdr-precip-gpcp-monthly-pds.s3.amazonaws.com"


def stores():
    c = pd.read_csv(CATALOGUE)
    c = c[(c.experiment_id == "historical") & (c.table_id == "Amon") & (c.member_id == MEMBER)
          & c.variable_id.isin(VARS)]
    # Latest version only if a model has more than one
    c = c.sort_values("version").groupby(["source_id", "variable_id"]).tail(1)
    full = c.groupby("source_id").variable_id.nunique()
    c = c[c.source_id.isin(full[full == len(VARS)].index)]
    return {(r.source_id, r.variable_id): r.zstore for r in c.itertuples()}


def site_series(zstore, var, lat, lon, years=YEARS):
    """Monthly values at the site: DataFrame with year, month, value. Works on any model calendar."""
    ds = xr.open_zarr(zstore, storage_options={"token": "anon"}, consolidated=True, use_cftime=True)
    da = ds[var].sortby("time")
    da = da.isel(time=(da.time.dt.year >= years[0]) & (da.time.dt.year <= years[1]))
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


def gpcp_site(lat, lon, years=REF_YEARS):
    """Observed monthly rain (mm) at the site from GPCP v2.3: DataFrame with year, month, value."""
    import io
    import re
    import requests
    rows = []
    for y in range(years[0], years[1] + 1):
        keys = re.findall(r"<Key>([^<]*)</Key>",
                          requests.get(f"{GPCP}/", params={"list-type": "2", "prefix": f"data/{y}/"}, timeout=60).text)
        for k in sorted(keys):   # sorted, so a later processing version of the same month wins
            m = int(re.search(r"_d\d{4}(\d{2})_", k)[1])
            b = requests.get(f"{GPCP}/{k}", timeout=120).content
            with xr.open_dataset(io.BytesIO(b), engine="h5netcdf") as ds:
                v = float(ds["precip"].squeeze().interp(latitude=lat, longitude=lon % 360).values)
            rows.append({"year": y, "month": m, "value": v * pd.Period(f"{y}-{m:02d}").days_in_month})
    return pd.DataFrame(rows).drop_duplicates(["year", "month"], keep="last")


def correct_rain(pi, ref, obs):
    """Rain corrected to observations by each model's own change.
    pi, ref: DataFrames model, month, mean (model rain 1850-1900 and over REF_YEARS).
    obs: DataFrame year, month, value (observed rain over REF_YEARS).
    Returns a DataFrame indexed by month with rain_mean, rain_sd, rain_model_sd, ratio, obs_mean, obs_sd."""
    r = pi.merge(ref, on=["model", "month"], suffixes=("_pi", "_ref"))
    r["ratio"] = r.mean_pi / r.mean_ref
    o = obs.groupby("month").value.agg(obs_mean="mean", obs_sd=lambda x: x.std(ddof=1))
    g = r.groupby("month").ratio.agg(ratio="mean", ratio_sd=lambda x: x.std(ddof=1))
    out = o.join(g)
    out["rain_mean"] = out.obs_mean * out.ratio
    out["rain_sd"] = out.obs_sd * out.ratio
    out["rain_model_sd"] = out.obs_mean * out.ratio_sd
    return out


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
            # The same model's rain over the reference years, for the correction
            pr_ref = site_series(z[(m, "pr")], "pr", lat, lon, REF_YEARS)
            if len(pr_ref) != 12 * (REF_YEARS[1] - REF_YEARS[0] + 1):
                print(f"skip {m}: reference rain has {len(pr_ref)} months")
                continue
            for v, s in list(got.items()) + [("pr_ref", pr_ref)]:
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
    # Rainfall: correct to measured rain (GPCP) by each model's own change since 1850-1900
    out["rain_raw_mean"], out["rain_raw_sd"] = out.rain_mean.values, out.rain_sd.values
    obs = gpcp_site(lat, lon)
    sel = lambda v: by[by.variable == v][["model", "month", "mean"]]
    c = correct_rain(sel("pr"), sel("pr_ref"), obs)
    out["rain_mean"], out["rain_sd"], out["rain_model_sd"] = (c.rain_mean.values, c.rain_sd.values,
                                                             c.rain_model_sd.values)
    check = pd.DataFrame({"month": range(1, 13), "gpcp_1985_2014": c.obs_mean.values,
                          "gpcp_sd": c.obs_sd.values,
                          "models_1985_2014": by[by.variable == "pr_ref"].groupby("month")["mean"].mean().values,
                          "models_1850_1900": out.rain_raw_mean.values, "ratio_1850_1900_to_1985_2014": c.ratio.values,
                          "corrected_1850_1900": c.rain_mean.values})
    check["model_wet_bias_pct"] = (check.models_1985_2014 / check.gpcp_1985_2014 - 1) * 100
    check.round(2).to_csv(RAIN_CHECK, index=False)
    print(check.round(1).to_string(index=False))
    out = out.round({c: 1 for c in out.columns if c not in ("month", "n_models")})
    out.to_csv(OUT, index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
