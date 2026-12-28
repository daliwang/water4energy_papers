# Reproducibility Archive: Seasonal-to-Annual Probabilistic Outlooks for Regional Water–Energy Planning in the Tennessee Valley

**Manuscript:** *Seasonal-to-Annual Probabilistic Outlooks for Regional Water–Energy Planning: Multi-Model Dynamical Benchmarks, Multi-LSM Land-Memory Hydrology, and Non-Stationarity in the Tennessee Valley* (submitted to *Climate Services*, Elsevier)

**Authors:**
- **Dali Wang** (Corresponding; `wangd@ornl.gov`, ORCID: [0000-0001-6806-5108](https://orcid.org/0000-0001-6806-5108)) — Environmental Sciences Division, Oak Ridge National Laboratory
- **Daniel M. Ricciuto** (`ricciutodm@ornl.gov`, ORCID: [0000-0002-3668-3021](https://orcid.org/0000-0002-3668-3021)) — Environmental Sciences Division, Oak Ridge National Laboratory
- **Xiaoying Shi** (`shix@ornl.gov`, ORCID: [0000-0001-8994-5032](https://orcid.org/0000-0001-8994-5032)) — Environmental Sciences Division, Oak Ridge National Laboratory
- **Deeksha Rastogi** (`rastogid@ornl.gov`, ORCID: [0000-0002-0462-4027](https://orcid.org/0000-0002-0462-4027)) — Computational Sciences and Engineering Division, Oak Ridge National Laboratory

**DOI:** [https://doi.org/10.5281/zenodo.25589822](https://doi.org/10.5281/zenodo.25589822)

**Funding & Notice:** Supported by the U.S. Department of Energy Genesis Mission / Water4Energy project under award `DE-SCL0000253` (`DE-FOA-0003612`), using resources of the Oak Ridge Leadership Computing Facility (OLCF), managed by UT-Battelle, LLC under contract `DE-AC05-00OR22725`. Companion foundational TVA Tier-1 raw observation collection: [doi:10.13139/ORNLNCCS/3398576](https://doi.org/10.13139/ORNLNCCS/3398576).

---

## 1. Contents

```text
├── data_staged/                            # Publicly derived TVA monthly tables (~6.8 MB)
│   ├── era5_tva_exact_monthly_hydro_1980_2025.csv   # Exact calendar-month & HUC-06 / East / CW ERA5
│   ├── era5_tva_monthly_hydro_1980_2025.csv         # 7-day sample baseline for C3 temporal-aliasing audit
│   ├── era5_huc06_extraction_qc.json                # Exact-month & HUC-06 polygon QC receipt
│   ├── tva_monthly_means_1980_2024.csv              # Exact monthly ERA5 T2m & P over TVA box
│   ├── tva_monthly_means_daymet_1980_2024.csv       # 1-km Daymet V4 monthly T2m & P over TVA box
│   ├── cpc_tva_monthly_hydro_1980_2025.csv          # NOAA CPC GMSM (0.5 deg) & Climate Division soil/runoff
│   ├── usgs_tva_expanded_monthly_1980_2024.csv      # 8 USGS tributary gauges + HCDN-6 / All-8 / East / CW composites
│   ├── usgs_tva_unimpaired_monthly_1980_2024.csv    # Core 3-gauge HCDN-2009 monthly series
│   ├── nmme_tva_multimodel_members_1982_2024.csv.gz # 7-model operational NOAA NMME (225,531 member-month rows)
│   ├── nmme_tva_multimodel_ensmean_1982_2024.csv    # 7-model NMME ensemble-mean table
│   ├── oni.ascii.txt                                # NOAA CPC Oceanic Nino Index (1950-2024)
│   └── nao.data                                     # NOAA PSL monthly NAO index (1950-2024)
├── scripts/
│   ├── verification_core.py                # Ordinal logistic, M_i-aware NQ-EMOS, Fair RPSS, MBB, BH-FDR, REV
│   ├── verify_atmospheric_and_normals.py   # Atmospheric CV, Lead-0 NAO 2x2 factorial, adaptive normal sweep
│   ├── verify_multi_lsm_and_nmme.py        # Multi-LSM drift/CV/shootout + 7-model NMME verification
│   ├── plot_all_figures.py                 # Generates Figures 1-5 at 300 DPI
│   ├── fetch_cpc_land_reanalysis.py        # Upstream downloader for NOAA CPC GMSM & Climate Division data
│   └── fetch_nmme_multimodel.py            # Upstream downloader for 7-model NMME from IRI Data Library
├── results/                                # Pre-computed JSON summaries matching all manuscript tables
│   ├── atmospheric_and_normals_summary.json
│   ├── multi_lsm_and_nmme_summary.json
│   └── usgs_multilsm_verification.json
├── figures/                                # 300-DPI publication figures (Figures 1-5)
├── requirements.txt
├── CITATION.cff
├── LICENSE
└── sha256sums.txt
```

## 2. Quick-Start Reproduction

Tested on Python 3.10+ (`numpy`, `scipy`, `matplotlib`):

```bash
pip install -r requirements.txt

# 1. Recompute atmospheric teleconnection CV, Lead-0 NAO 2x2 factorial, & adaptive normals
python3 scripts/verify_atmospheric_and_normals.py

# 2. Recompute multi-LSM drift audit, USGS hydrological CV/shootout, & 7-model NMME verification
python3 scripts/verify_multi_lsm_and_nmme.py

# 3. Regenerate all five 300-DPI publication figures into figures/
python3 scripts/plot_all_figures.py
```

*(Optional)* To re-download the NOAA CPC and 7-model NOAA NMME tables directly from NOAA PSL/NCEI and the IRI Data Library:

```bash
python3 scripts/fetch_cpc_land_reanalysis.py
python3 scripts/fetch_nmme_multimodel.py
```

## 3. Integrity Check

```bash
shasum -a 256 -c sha256sums.txt
```
