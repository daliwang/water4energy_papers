# Revision Changelog: `v2` $\rightarrow$ `v3` (Zero-Embargo Operational Archive Revision)

**Target Journal:** *Climate Services* (Elsevier)  
**Manuscript:** `manuscript_v3/climate_services_main_v3.tex` (`climate_services_main_v3.pdf`)  
**Tracked-Changes Diff:** `manuscript_v3/climate_services_v2_to_v3_diff.pdf`

---

## Motivation

To enable immediate journal submission without waiting for the embargoed E3SMv3 S2S2D first-paper release (scheduled for May next year), `v3` removes **100% of E3SMv3 S2S2D data, results, figures, citations, and text** and replaces it with three stronger, publicly available, zero-embargo operational datasets while preserving `v1` (`manuscript/`, `results/`, `figures/`) and `v2` (`manuscript_v2/`, `results_v2/`, `figures_v2/`) completely untouched.

---

## Major Scientific & Methodological Upgrades (`v2` $\rightarrow$ `v3`)

### 1. Complete Removal of Embargoed E3SMv3 S2S2D $\rightarrow$ Replaced by 7-Model Operational NOAA NMME (`1982–2024`)
- **Removed:** All E3SMv3 S2S2D hindcast extractions, tables, Figure 4 (`fig4_e3sm_s2s2d_dual_assessment.png`), references (`xie2025e3smv3`, `golaz2022e3sm`), CRediT role note, and acknowledgments.
- **Added (`data_staged/nmme_tva_multimodel_*.csv*`, 225,531 member-month rows via IRI Data Library):**
  - All 7 long-record operational NOAA NMME systems (`COLA-CCSM4`, `COLA-CESM1`, `NCEP-CFSv2`, `CanSIPS-IC3`, `NASA-GEOSS2S`, `GFDL-FLOR-A06`, `GFDL-SPEAR`; $M = 4$--$108$ members) across Feb/May/Aug/Oct/Nov initializations (Leads 1--3 / 3--9~months).
  - **Planetary ENSO skill:** `NMME_MME_ALL` Niño-3.4 reaches $r = 0.941$ (`Nov-L1`), $0.926$ (`Oct-L1`), $0.882$ (`Aug-L2`), and $0.800$ (`May-L3`, 9~mo across spring barrier; `CanSIPS-IC3` $0.877$--$0.981$).
  - **CFSv2 Outlier Diagnosis:** Proves `NCEP-CFSv2` is a wrong-sign regional outlier ($r_{\mathrm{int}} = -0.494$, pre/post-2011 flip $+0.170 \rightarrow -0.241$), whereas `COLA-CESM1` ($+0.567$), `COLA-CCSM4` ($+0.487$), and `CanSIPS-IC3` ($+0.243$) match ERA5 ($+0.362$).
  - **Direct Atmospheric Breakthroughs + SNR Paradox:** `Feb-L1` spring rainfall `NMME_MME5` hits $M_i$-EMOS $\mathrm{RPSS} = +0.213$ $[+0.03, +0.34]^*$ ($r = +0.538$, $\mathrm{RPC} = 2.44$); winter `Nov-L1`/`Aug-L2` `MME5` achieve significant Fair RPSS ($+0.101^*$, $+0.077^*$; $\mathrm{RPC} = 2.28$--$2.55$); detrended JJA $T_{2m}$ collapses `MME_ALL` ($+0.139 \rightarrow +0.019$) **except `GFDL-SPEAR`** ($r = +0.380$, $M_i$-EMOS $+0.170^*$, Fair $+0.247^*$).
  - **Direct Coupled Hydrological Runoff (`NMME_Hydro3`) vs. `P2Q`:** Direct coupled runoff from `COLA-CCSM4`, `COLA-CESM1`, and `NASA-GEOSS2S` achieves strong winter skill against USGS at 3--6~months (`Nov-L1` East AW $M_i$-EMOS $+0.358^*$, HCDN-6 Fair $+0.169^*$, dry $\mathrm{iREV} = 0.146$, prospective roll-25yr All-8 $+0.298^*$ and 3-Gauge $+0.421^*$; `Aug-L2` HCDN-6 Fair $+0.190^*$), completely beating statistical `P2Q` ($-0.001$ to $+0.001$), before terminating before 9~months (`May-L3` `NMME_Hydro2` $-0.033$).
  - **Multi-Model Mechanism Attribution (`C8`):** Proves `COLA-CCSM4`/`CESM1` combine initialized land memory (`sw0` $r = +0.61$--$+0.73$) with genuine coupled ENSO$\rightarrow$RO forcing at `Nov-L1` (partial $r \mid \text{sw0} = +0.461 / +0.412$), decouple from `sw0` at `May-L3`, and reveal a regional Gulf SST coupling gap captured primarily by `GFDL-SPEAR` ($+0.563$) and `GFDL-FLOR` ($+0.444$).

### 2. Three-Way Multi-LSM Attribution (`C2`) Using Gauge-Forced NOAA CPC Land Reanalysis (`1980–2025`)
- **Added (`data_staged/cpc_tva_monthly_hydro_1980_2025.csv`):** $0.5^\circ$ NOAA CPC Global Monthly Soil Moisture (`GMSM`, Fan & van den Dool 2004) and NOAA CPC U.S. Climate Division leaky-bucket soil moisture & runoff (Huang et al. 1996).
- **Winter Secular Drift Proof:** While exact ERA5 tracks interannual HCDN-6 runoff well ($r = 0.78$--$0.84$; CPC Div runoff $r = 0.87$--$0.92$), **only ERA5 HTESSEL dried** (SON soil $-4.32\%$, DJF `ssro` $-10.24\%$), whereas **both NOAA CPC ($+2.09\%$--$+3.45\%$ soil, $+20.73\%$ DJF runoff) and USGS ($+21.2\%$--$+27.7\%$) wetted in agreement**.
- **Prospective 2009–2023 Shootout Upgrade:** Frozen `ONI+CPC GMSM Soil` achieves $+0.266^*$ (`HCDN-6`), $+0.262^*$ (`All-8`), $+0.270^*$ (`Clinch`), and $+0.304^*$ (`3-Gauge AW`), pairing with rolling-25yr `ONI+Q` ($+0.368^*$) and `ONI+Q+CPC` ($+0.375^*$) while frozen `ONI+ERA5 Soil` collapses ($-0.030$ to $-0.438$).
- **Summer (`JJA`) Breakthrough:** While exact ERA5-on-ERA5 `ssro` ($+0.478^*$ box, $+0.382^*$ HUC-06) still overstates ERA5-soil $\rightarrow$ USGS (`HCDN-6` $+0.031$, `All-8` $+0.023$), **gauge-forced CPC soil unlocks significant JJA streamflow skill** on `All-8` ($+0.248^*$; `CPC Div` $+0.289^*$), `3-Gauge AW` ($+0.305^*$, **boundary-free Mar–Apr $+0.308^*$**), `East AW` ($+0.212^*$), and `French Broad` ($+0.327^*$, **Mar–Apr $+0.339^*$**).

### 3. Closed `C3` (Exact Calendar-Month Daily ERA5) & `C4` (Exact HUC-06 Polygon + East/CW Split)
- **Added (`data_staged/era5_tva_exact_monthly_hydro_1980_2025.csv`):** Standalone daily $1^\circ$ ERA5 aggregations (`D-1` shifted fluxes, 24-h daily `T2m` removing $+1.84\,^\circ\mathrm{C}$ 00~UTC offset, exact 2022/2023 seam continuity) over the box ($400{,}102\ \mathrm{km}^2$), exact HUC-06 mask ($93{,}178\ \mathrm{km}^2$, ratio $4.294\times$), East ($45{,}459\ \mathrm{km}^2$), and Central--West ($47{,}719\ \mathrm{km}^2$).
- **Quantitative Closure:** Seasonal 7-day vs. exact-box parity is $r = 0.9981$ (DJF `ro_tot`) / $0.9991$ (JJA `ssro`) with $0\%$ tercile flips; exact box vs. HUC-06 introduces $14.3\%$ (DJF) and $21.4\%$ (JJA) flips and sharpens the East ($+0.269^*$) vs. Central--West ($-0.032$) sub-basin skill gradient.

### 4. Preserved Baselines, Clean Bibliography, and Updated Figures
- **Preserved identically:** Zero-embargo `v2` atmospheric ordinal CV (Table 2; 0/32 BH-FDR) and `C1` Lead-0 NAO $2\times 2$ factorial + adaptive normal benchmarks (Table 5; causal expanding linear `[21,17,22]`).
- **Figures (`figures_v3/`):** All 5 figures regenerated cleanly at 300~DPI from `results_v3/` (`scripts/plot_v3_figures.py`) and visually inspected with zero label overlaps.
- **Bibliography (`manuscript_v3/references_v3.bib`):** Purged `xie2025e3smv3` and `golaz2022e3sm`; added 8 CrossRef-verified NOAA CPC and NMME model papers (`fan2004cpcsoil`, `huang1996leaky`, `becker2020nmme`, `delworth2020spear`, `lin2020cansips`, `molod2020geos`, `infanti2016ccsm4`, `vecchi2014flor`); verified exact 1-to-1 citation parity (58 entries, 0 missing, 0 unused).
