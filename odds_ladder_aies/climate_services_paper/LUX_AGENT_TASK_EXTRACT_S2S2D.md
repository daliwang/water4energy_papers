# Lux Agent Task Handoff — Extract `E3SMv3 S2S2D` (10-Member) & `ERA5` Hydro Monthly TVA Tables

**Target Paper:** *Climate Services* (Elsevier, Option A — Seasonal-to-Annual 3–12 Month Water–Energy Study)  
**Host:** OLCF Lux (`geo172`, `torch-gfx950` + `headwater.nc_reader.NetCDFReader` + `hw_h5`)  
**Expected Runtime:** ~2–5 minutes on 1 Lux GPU slice (16 CPUs auto-granted; `< 0.1` GPU-hr).

---

## How Mac ↔ Lux Agents Communicate (No Inbound Push to Lux)

Because OLCF Lux sits behind ORNL's firewall + MFA, an agent running on Mac cannot directly push commands into Lux. Use **GitHub as the pull-only handoff bus** (same architecture as `HEADWATER/docs/LUX_AGENTIC_DISPATCH_ARCHITECTURE_20261203.md`):

1. **On Mac:** Commit & push `odds_ladder_aies/climate_services_paper/` on a feature branch (e.g., `feat/dali/climate-services-s2s2d-extract`) to GitHub.
2. **On Lux (in your Lux agent session — e.g., `agy` / Cursor Remote-SSH / CLI agent on Lux):** Paste the prompt below.
3. **Back on Mac:** `git pull` to receive the two compact CSVs (`< 2 MB` total) in `climate_services_paper/data_staged/`.

---

## Copy-Paste Prompt for Your On-Lux Agent

> Please fetch and check out branch `feat/dali/climate-services-s2s2d-extract` of the `Papers` repository on Lux (use a clean branch or worktree, never dirty `main`).
>
> Run the *Climate Services* OLCF data extraction job following `HEADWATER/AGENTS.md` Rule 7:
> 1. Confirm `/lustre/orion/lrn105/proj-shared/shix/S2S2D` and `/lustre/orion/geo172/proj-shared/water4energy/HEADWATER/runs/wave7_20261218/era5_fm_v2_1980_2025_cube.npz` are readable.
> 2. From the `Papers` repo root, run preflight:
>    `sbatch --test-only odds_ladder_aies/climate_services_paper/scripts/launch_extract_e3sm_s2s2d_lux.sh`
>    (Confirm `--gres=gpu:1`, NO `-c`/`--cpus-per-task`, and `torch-gfx950` + `headwater.nc_reader.NetCDFReader` + `hw_h5`.)
> 3. Submit with `sbatch odds_ladder_aies/climate_services_paper/scripts/launch_extract_e3sm_s2s2d_lux.sh` and wait for completion (~2–5 min).
> 4. Inspect the Slurm log and verify both output CSVs in `odds_ladder_aies/climate_services_paper/data_staged/`:
>    - `e3sm_s2s2d_tva_monthly_10mem.csv` (`< 5 MB`, ~76 complete May/Nov cases 1980–2018 × `EN00–EN09` × 24 lead months, finite `t2m_C`, `tp_mm_day`, `qrunoff_mm_day`, `qover_mm_day`, `qdrai_mm_day`, `sw10_mm`, `sw_root_m3m3`, `tws_mm`, `nino34_C`, `gulf_C`).
>    - `era5_tva_monthly_hydro_1980_2025.csv` (`< 200 KB`, ~549 monthly rows `1980-04..2025-12`, finite `t2m_C`, `tp_mm_day`, `sro_mm_day`, `ssro_mm_day`, `ro_tot_mm_day`, `swvl1`, `soil_root`, `swvl4`, `sw23_tva`, `sw4_tva`, `nino34_C`, `gulf_sst_C`).
> 5. Commit ONLY those two CSVs (plus any script fix if needed; never commit `slurm-*.out`/`.err` logs) to `feat/dali/climate-services-s2s2d-extract` and `git push` back to GitHub so Mac can pull them and complete the *Climate Services* verification & figures.
