# Mac ↔ OLCF Lux Revision Work Split & NCS Non-Overlap Audit (*Climate Services*)

**Date:** `2026-12-23`  
**Paper:** *Seasonal-to-Annual Probabilistic Outlooks for Regional Water--Energy Planning* (*Climate Services*, Elsevier)  
**Mac Revision Branch:** `feat/dali/climate-services-s2s2d-extract`  
**Lux Parallel Data Branch:** `feat/dali/climate-services-lux-exact-era5-huc06` *(this branch — zero overlap with Mac files!)*  
**Reference Scope Contract:** [`../revision_package/OPTION_A_CLIMATE_SERVICES_PLAN.md`](../revision_package/OPTION_A_CLIMATE_SERVICES_PLAN.md)

---

## 1. Climate Services vs. *Nature Computational Science* (`HEADWATER-FM`) Split Verification

Every Co-Scientist Pass 1 critique (`C1`–`C10` in [`co_scientist_review/triage.json`](co_scientist_review/triage.json)) and the v2 revision pipeline were audited against the locked 6-axis non-overlap contract with our flagship **`HEADWATER-FM` (*Nature Computational Science*)** manuscript:

| Axis | `HEADWATER-FM` (*Nature Computational Science*) | *Climate Services* (v2 Co-Scientist Revision) | Status |
|---|---|---|---|
| **Lead-Time Horizon** | **Days 1–90** (`d1_7` through `d15_90`) | **1–4+ seasons (`3–15` months)** (`DJF/MAM/JJA/SON` + seasonal issue-date cutoffs `JAS/ASO/SON/FMA/MAM`) | **100% Disjoint** |
| **Modeling Stack** | `3.17M` coupled Transformer (`129`-yr frozen `E3SMv3` + `0.044%` adapter + gated `GEFSv12` XAttn) | **Zero deep learning** — ordinal/regularized logistic regression, `M_i`/spread-aware Normal-Quantile EMOS, probabilistic persistence, `CFSv2`, initialized `E3SMv3 S2S2D` | **100% Disjoint** |
| **Forecast Object & Metrics** | Continuous `32×40` `1°` 64-member spatial ensembles (`Fair-CRPS`, `2D Energy Score`, `2D log-PSD`, `SR`) | Regional/sub-basin **categorical tercile probabilities** (plus Q20/Q80 & 3-category utility): `RPSS`, Weigel/Ferro fair RPSS, outer-tercile `BSS`, Murphy `REL/RES`, Richardson `REV` | **100% Disjoint** |
| **Coupled-Model Data** | *Uninitialized* `1850–1978` `E3SMv3` historical pretraining (`129` pre-observational years) | *Initialized* `1980–2018` `E3SMv3 S2S2D` 24-month coupled hindcasts (May/Nov starts, 3–10 members) | **100% Disjoint** |
| **Operational Dynamical Baseline** | `NOAA GEFSv12` (Days 1–28) | `NOAA CFSv2` (seasonal Oct-1) | **100% Disjoint** |
| **Hydrological Validation & Downstream** | `REFINE (4 km) → 52-site TVA HBV-ResLSTM` regulated reservoir inflows (`Exp D1`) + `15` CONUS USGS gauges across 3 regimes (`Exp D2`, Days 1–90 `Fair-CRPS`) | Public unregulated/minimally regulated TVA USGS tributary monthly discharge (`8` gauges, seasonal `3–15` mo terciles); explicitly stops before reservoir routing | **100% Disjoint** |

### Three Mandatory Scientific-Consistency Guardrails (So *Climate Services* Protects & Strengthens NCS)

1. **`C2` (ERA5 vs. USGS Secular Runoff Drift) Framing Guardrail:**  
   Do **not** generalize the opposite-sign `1983–2024` winter trend between ERA5 HTESSEL (`ssro`/`soil_root` drying) and USGS gauges (wetting) into a blanket claim that *"ERA5 runoff/soil moisture are unphysical."* State the exact verified scope: ERA5 `R_tot` tracks interannual TVA runoff closely across all four seasons (`r = 0.77–0.89`), while the failure is specifically (a) **multi-decadal secular trend divergence** in frozen/prospective `15`-yr outlooks and (b) **seasonal-lead (`3–6` month) ERA5-on-ERA5 summer baseflow persistence inflation**. This framing resolves `C2` completely while directly reinforcing why `HEADWATER-FM` (NCS) enforces fold-internal detrending and independent USGS (`Exp D2`) + `REFINE → 52-site TVA` (`Exp D1`) checks.
2. **`C3` (Exact Calendar-Month ERA5) Completely Decouples the Data Pipelines:**  
   Replacing the 7-day midpoint-bucketed CSV (originally derived from `HEADWATER`'s weekly `era5_fm_v2` cube) with exact calendar-month aggregations directly from the standalone daily `1°` ERA5 archives (`t2m_1deg_daily`, `tp_1deg_daily`, `sro_1deg_daily`, `ssro_1deg_daily`, `era5_wb2`) eliminates both the boundary-storm leak/`00 UTC` `T2m` offset **and** any pipeline dependency on `HEADWATER-FM`'s weekly cube.
3. **`C4` (HUC-06 Watershed Mask & 8-Gauge USGS Network) Boundary:**  
   Use the HUC-06 Tennessee River boundary (union of TVA watershed polygons) strictly as a **pure geographic mask** for ERA5 and E3SMv3 seasonal averages—never ingest `REFINE` downscaling, `HBV-ResLSTM` regulated 52-dam inflows, or Days 1–90 weekly targets into *Climate Services*. Purge the 13 leftover AI/ML/S2S keys from `manuscript/references.bib` (`C10`), and verify the Data Availability DOI before submission so *Climate Services* and NCS maintain cleanly separate software/data capsules.

---

## 2. Parallel Mac ↔ OLCF Lux Work Split (Zero File Collisions)

| Host | Branch | Owned Critiques & Deliverables | Files Touched (Strictly Disjoint) |
|---|---|---|---|
| **Mac (Active Now)** | `feat/dali/climate-services-s2s2d-extract` | `C1, C2, C5, C6, C7, C8, C9, C10` + 8-gauge USGS (`C4` gauges): `fetch_usgs_expanded.py`, `verify_v2_mac_revision.py`, Co-Scientist Pass 2/3, figure scripts, `manuscript/*.tex`, `references.bib` | `scripts/fetch_usgs_expanded.py`, `scripts/verify_v2_mac_revision.py`, `data_staged/usgs_tva_expanded_*.csv`, `results_v2/`, `figures/`, `manuscript/`, `co_scientist_review/` |
| **OLCF Lux (Launch Now)** | `feat/dali/climate-services-lux-exact-era5-huc06` | **`C3`** (exact calendar-month ERA5 hydro `1980–2025` from daily `1°` archives, including `t2m_daily_mean` vs. `t2m_00utc` diagnostic) + **`C4` spatial** (HUC-06 watershed + East vs. Central-West sub-basin masking for both ERA5 and all 77 `E3SMv3 S2S2D` cases) | `scripts/extract_exact_era5_and_huc06_lux.py`, `scripts/launch_extract_exact_era5_huc06_lux.sh`, `data_staged/era5_tva_exact_monthly_hydro_1980_2025.csv`, `data_staged/e3sm_s2s2d_huc06_monthly_10mem.csv`, `data_staged/lux_exact_era5_huc06_qc.json` |

*Note on Autonomous Workflow:* Keep `HEADWATER`'s `lux_runner.py` / `Task 3a-lite` `--replay` engine strictly for `HEADWATER` GPU Slurm waves. This Lux extraction is a single self-contained ~2–5 minute Slurm job (`1` GPU slice = `16` CPUs auto-granted, `< 0.1` GPU-hr).

---

## 3. Launch Now on OLCF Lux

### Option A — Direct Terminal Commands on Lux Login Node

```bash
cd /path/to/water4energy_papers   # your Papers clone on Lux (keep main clean!)
git fetch origin
git checkout -B feat/dali/climate-services-lux-exact-era5-huc06 origin/feat/dali/climate-services-lux-exact-era5-huc06

# 1. Preflight Slurm contract check (Rule 7 compliant: --gres=gpu:1, zero -c/--cpus-per-task)
sbatch --test-only odds_ladder_aies/climate_services_paper/scripts/launch_extract_exact_era5_huc06_lux.sh

# 2. Submit (~2-5 min on 1 Lux GPU slice / 16 CPUs)
sbatch odds_ladder_aies/climate_services_paper/scripts/launch_extract_exact_era5_huc06_lux.sh
```

### Option B — Copy-Paste Prompt for Your On-Lux Agent

> Fetch `origin` in the `Papers` repo on Lux and check out branch `feat/dali/climate-services-lux-exact-era5-huc06` (never edit `main`).
>
> Run the *Climate Services* `C3` (exact calendar-month ERA5) + `C4` (HUC-06 watershed & East/Central-West sub-basin) extraction job:
> 1. Run preflight from the `Papers` repo root:
>    `sbatch --test-only odds_ladder_aies/climate_services_paper/scripts/launch_extract_exact_era5_huc06_lux.sh`
> 2. Submit:
>    `sbatch odds_ladder_aies/climate_services_paper/scripts/launch_extract_exact_era5_huc06_lux.sh`
>    and wait for completion (~2–5 min; if you prefer splitting E3SM into 2 parallel shards, you can also run `--export=ALL,SHARD_IDX=0,NUM_SHARDS=2` and `SHARD_IDX=1,NUM_SHARDS=2`).
> 3. Inspect `odds_ladder_aies/climate_services_paper/data_staged/lux_exact_era5_huc06_qc.json` and verify all three outputs exist and are compact (`< 3 MB` total):
>    - `data_staged/era5_tva_exact_monthly_hydro_1980_2025.csv` (exact calendar months `1980-01..2025-12`, finite `box`, `huc06`, `east`, `cw` columns, `r > 0.99` vs. `tva_monthly_means_1980_2024.csv`).
>    - `data_staged/e3sm_s2s2d_huc06_monthly_10mem.csv` (~77 cases × up to 10 members × 24 lead months, finite `huc06_*`, `east_*`, `cw_*` columns).
>    - `data_staged/lux_exact_era5_huc06_qc.json`.
> 4. Commit ONLY those three files (plus any script fix if needed; NEVER commit `slurm-*.out`/`.err`) on `feat/dali/climate-services-lux-exact-era5-huc06` and `git push -u origin feat/dali/climate-services-lux-exact-era5-huc06`.

---

## 4. Merge Back on Mac (Zero Conflicts)

Once Lux pushes the extracted CSVs back to GitHub, pull them into the Mac revision branch cleanly:

```bash
cd /Users/7xw/Documents/Work/Water4Energy/Papers
git fetch origin
git merge origin/feat/dali/climate-services-lux-exact-era5-huc06
```

Then re-run the Mac v2 verification against `data_staged/era5_tva_exact_monthly_hydro_1980_2025.csv` and `data_staged/e3sm_s2s2d_huc06_monthly_10mem.csv` to finalize `C3` and `C4` tables/figures before Pass 3 re-review.
