# Heat-EWS for BioHEAT (RMMCH)

A daily heat alert for the BioHEAT study at Rahima Moosa Mother and Child Hospital. It checks the ECMWF ensemble forecast against the SOP-BH-13 heatwave definition and tells the study team whether a heatwave is coming in the next 14 days.

It does the forecast check in SOP-BH-13 ("person X or automated"). It does not decide on activation. The PI or designee still does that.

## What the statuses mean

The chance of a heatwave is the share of ECMWF's 51 daily forecast runs that show one.

| Status | When | What to do |
|---|---|---|
| Activate | Chance of a heatwave in the next 7 days is 80% or more | Activate heatwave visits (SOP-BH-13). The email gives the expected heatwave dates and the visit window |
| Prepare | Chance in the next 7 days is 50% to 79% | Pull the list of participants who may need to be contacted. Check tomorrow's update before activating |
| Watch | Chance in days 8 to 14 is 50% or more | No action yet. Check the page each day |
| No alert | None of the above | Nothing |
| System not updated | Today's forecast didn't load | Don't read this as "no heatwave". Check the SAWS forecast by hand and tell Craig or Sam |

A heatwave is daily maximum temperature **above** the monthly 90th percentile (ERA5, 1991 to 2020, RMMCH grid cell) on at least 2 consecutive days, as in the BioHEAT protocol. A day exactly at the threshold doesn't count, as in the SOP's worked example. The visit window is the heatwave days plus 2 days after. Expected heatwave dates are the first run of days on which at least half the forecast runs show a heatwave; when the runs disagree on timing, the email says the dates aren't clear yet.

## Where to see it

- The page: GitHub Pages for this repo (link in the repo's About box). It shows today's status, a 14-day chart against the threshold and a day-by-day table.
- Email: every morning until 27 Oct 2026 (first week). After that, on days with a Watch, Prepare or Activate, on every day a heatwave is under way, and whenever the status changes. Other No alert days send nothing, so no email on those days is normal. When a heatwave is under way at No alert or Watch, the email opens with the heatwave and its visit window, and gives the level lower down. Set by `notify.mode` and `notify.daily_until` in `config.yaml`.

## Change something

Everything you'd want to change is in `config.yaml`. Edit it on GitHub (pencil icon), then commit. The next run picks it up.

- Add or remove an email recipient: the list is the `HEATEWS_RECIPIENTS` secret (Settings, Secrets and variables, Actions), comma-separated. GitHub doesn't show a secret's value, so click the pencil and paste the whole new list. Addresses aren't kept in `config.yaml` because the repo is public.
- Change the run length: `alert.run_length_days` (SOP says 2).
- Switch between P90 and P95: `thresholds.percentile` (90 now, per the protocol). `thresholds.source: sop` uses SOP-BH-13 Appendix 1 instead.
- Use thresholds computed from a different period: set `use_sop_table: false` and set `reference_period`, for example `[1991, 2020]`. You'll need to rerun `make era5` first.
- Count a day exactly at the threshold as hot: `alert.comparison: inclusive`.
- Change the cut-offs: `alert.activate_member_fraction` (0.8), `alert.prepare_member_fraction` (0.5), `alert.watch_member_fraction` (0.5).
- Change the visit window: `alert.visit_days_after` (SOP says 2).

To run it straight away, go to Actions, pick "Daily heat alert" and press "Run workflow". Tick "test email" to send only to `HEATEWS_TEST_RECIPIENTS` (falls back to the sending Gmail address).

## What starts it each morning

GitHub's own schedule is unreliable: on 21 Oct 2026 it dropped the 07:13 and 08:17 slots and ran the 09:41 slot 2.5 hours late. So an outside timer (cron-job.org) starts the run at 07:05 SAST through GitHub's API, using a token that can only run this repo's workflows. GitHub's schedule stays on as a backup. Whichever starts first does the day's run, and the others that day stop without emailing.

Timer settings: POST `https://api.github.com/repos/Wits-Planetary-Health-Research/heat-ews-bioheat/actions/workflows/daily.yml/dispatches`, headers `Accept: application/vnd.github+json`, `Authorization: Bearer <token>`, `X-GitHub-Api-Version: 2022-11-28`, body `{"ref":"main","inputs":{"source":"timer"}}`. A good call returns 204. The token is a fine-grained token on the Wits-Planetary-Health-Research org, this repo only, Actions read and write. It expires, so renew it before the expiry date.

## If it stops

- The page says "System not updated": the forecast service didn't answer. It normally sorts itself out by the next day. If it lasts more than 2 days, check the Actions tab for the error.
- No new page for a day or more: GitHub may have paused the schedule. This happens after 60 days with no commits on the repo. Open Actions and re-enable the workflow.
- Emails stopped: check the secrets under Settings, Secrets and variables, Actions. `SMTP_USER` is the Gmail address and the Gmail app password is stored as `EWS_RH` (a secret called `SMTP_PASSWORD` would take priority).

## How it works

1. Each morning GitHub Actions runs at 07:13 SAST, with backup slots at 08:17 and 09:41 because GitHub sometimes skips scheduled runs. The first slot that gets a good forecast does the day's work and the later ones stop. It fetches the latest ECMWF IFS ensemble (51 members, 0.25°) for the site from Open-Meteo, which serves ECMWF open data.
2. Each member's hourly temperature becomes a daily maximum over the SAST day.
3. Each forecast day is bias-corrected to ERA5 with a mean shift by lead time, fitted on past IFS forecasts (`data/bias_mapping.json`). The raw forecast runs about 1 °C cold. Days 9 to 14 use the lead 7 correction because there's no open archive past that.
4. The thresholds are the monthly P90 from ERA5 1991 to 2020 at RMMCH (`data/thresholds_rmmch_1991_2020.csv`).
5. Each of the 51 members is checked for a heatwave. The share that has one in days 1 to 7 sets Activate or Prepare; the share in days 8 to 14 sets Watch.

## Rebuild from scratch

```
make all
```

This installs pinned packages, pulls the ERA5 block (about 15 minutes), builds the threshold tables and checks, fits the bias correction, runs the tests and does one alert run. Each step also runs on its own: `make era5`, `make thresholds`, `make bias`, `make test`, `make run`.

## Data

- ERA5 hourly 2 m temperature, 0.25°, from the public NSF NCAR copy on AWS (`s3://nsf-ncar-era5`). No account needed.
- ECMWF IFS ensemble and past IFS forecasts through Open-Meteo (CC BY 4.0, free for non-commercial use).
- SAWS Johannesburg International (68368) daily Tmax from NOAA GHCN-Daily, used only for the station check.
- The on-site Davis Vantage Pro2 (SOP-BH-07) isn't connected yet.

No participant data goes into this system.

## Checks and what they showed

The full log is in `PROGRESS.md`. Short version:

- SOP replication: the code reproduces SOP-BH-13 Appendix 1 from raw ERA5 for the Soweto grid cell (-26.25, 27.75), 2016 to 2019, for all 12 months. Max difference 0.27 °C (P90) and 0.22 °C (P95).
- Independent recompute: see `outputs/D1_independent.csv` and `scripts/compare_recompute.py`.
- Station check: ERA5 against SAWS Johannesburg International, Sept to April 1991 to 2020: bias -0.45 °C, RMSE 1.8 °C, same 95th percentile within 0.1 °C.
- Bias correction: mean shift brings the cold bias to near zero and keeps hot days within 0.3 °C. Quantile mapping was tried and dropped because it made hot days 2 °C colder.
- Hindcast, 2024/25 and 2025/26: a Warning in days 1 to 3 caught 10 of 15 heatwaves, days 4 to 7 caught 15 of 20. More than half of Warnings didn't meet the SOP definition. Full write-up in `outputs/validation_report.md`.

## Known limits

- The SOP thresholds come from four years (2016 to 2019) for Soweto. Four years is a thin base for a 95th percentile, and the site is in a neighbouring grid cell. `outputs/D1_thresholds.csv` sets them beside 1991 to 2020 and RMMCH values so the team can decide.
- Forecasts past about a week have little skill for a 2-day event. Treat Watch as a heads-up, not a forecast.
- Days 8 to 14 can't be scored against past forecasts with open data. See `PROGRESS.md`.
- ERA5 smooths over a 25 km box. The on-site station will show how far the hospital itself differs.

## Contacts

Craig Parker (methods), Sam Zermatten-Jack (build), Ijeoma Solarin (SOP owner).
