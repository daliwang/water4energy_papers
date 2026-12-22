#!/usr/bin/env python3
"""Independent Unimpaired USGS Streamflow Validation for Climate Services Paper.

Verifies causal teleconnection (SON/MAM/JJA/DJF ONI), ERA5 antecedent soil moisture
(soil_root + sw4), combined ONI+soil, observed USGS lagged-discharge persistence, and
initialized E3SMv3 S2S2D coupled hindcasts directly against public monthly mean
discharge (USGS NWIS parameter 00060) at three unregulated Tennessee Valley gauges:
  - 03528000: Clinch River above Tazewell, TN (1,474 sq mi, HCDN-2009, Norris inflow)
  - 03455000: French Broad River near Newport, TN (1,858 sq mi, Douglas inflow)
  - 03604000: Buffalo River near Flat Woods, TN (447 sq mi, HCDN-2009, Lower-West TVA)
and their equal-weight 3-gauge regional composite (specific runoff depth, mm/day).

Inputs (all self-contained in ../data_staged/):
  - usgs_tva_unimpaired_monthly_1980_2024.csv
  - era5_tva_monthly_hydro_1980_2025.csv
  - oni.ascii.txt
  - e3sm_s2s2d_tva_monthly_10mem.csv

Output:
  - ../results/usgs_independent_validation.json
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
PAPER_DIR = SCRIPT_DIR.parent
STAGED_DIR = PAPER_DIR / "data_staged"
OUT_JSON = PAPER_DIR / "results" / "usgs_independent_validation.json"

sys.path.insert(0, str(SCRIPT_DIR))
import verify_seasonal_suite as vss  # noqa: E402


SITES: dict[str, dict[str, Any]] = {
    "03528000": {
        "name": "Clinch River above Tazewell, TN",
        "area_sqmi": 1474,
        "basin": "Upper-North TVA (Norris inflow)",
        "hcdn": True,
    },
    "03455000": {
        "name": "French Broad River near Newport, TN",
        "area_sqmi": 1858,
        "basin": "Upper-East TVA (Douglas inflow)",
        "hcdn": False,
    },
    "03604000": {
        "name": "Buffalo River near Flat Woods, TN",
        "area_sqmi": 447,
        "basin": "Lower-West TVA (unregulated)",
        "hcdn": True,
    },
}

GAUGE_COLUMNS: list[tuple[str, str]] = [
    ("Clinch_03528000", "r_03528000_mm_day"),
    ("FrenchBroad_03455000", "r_03455000_mm_day"),
    ("Buffalo_03604000", "r_03604000_mm_day"),
    ("Composite_3Gauge", "r_3gauge_mean_mm_day"),
]


def load_usgs_staged(path: Path) -> dict[str, dict[tuple[int, int], float]]:
    out: dict[str, dict[tuple[int, int], float]] = {col: {} for _, col in GAUGE_COLUMNS}
    with path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ym = row["month"].strip()
            yr, mo = int(ym[:4]), int(ym[5:7])
            for _, col in GAUGE_COLUMNS:
                val = row.get(col, "").strip()
                if val:
                    out[col][(yr, mo)] = float(val)
    return out


def load_e3sm_seasonal_ensmean(
    e3sm_csv: Path,
    init_month: int,
    target_season: str,
    lead_seasons: int,
    var_col: str = "qrunoff_mm_day",
) -> dict[int, tuple[float, int]]:
    """Aggregate E3SMv3 S2S2D member monthly records to seasonal ensemble-mean by target year."""
    season_months = {"DJF": [12, 1, 2], "MAM": [3, 4, 5], "JJA": [6, 7, 8], "SON": [9, 10, 11]}[target_season]
    # Group by (target_year, member) -> list of monthly values
    mem_vals: dict[tuple[int, str], list[float]] = defaultdict(list)
    with e3sm_csv.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("status", "ok") != "ok":
                continue
            im = int(row["init_month"])
            if im != init_month:
                continue
            iy = int(row["init_year"])
            lead_mo = int(row["lead_month"])  # 1..24
            # Target calendar year/month
            tot_m = (iy * 12 + (im - 1)) + (lead_mo - 1)
            vy, vm = divmod(tot_m, 12)
            vm += 1
            if vm not in season_months:
                continue
            # Assign DJF Dec to year+1
            seas_yr = vy + 1 if (target_season == "DJF" and vm == 12) else vy
            # Verify this matches the requested lead_seasons
            # Lead 1 for Nov->DJF: init_year=Y -> seas_yr=Y+1 (lead_mo 2,3,4)
            # Lead 3 for May->DJF: init_year=Y -> seas_yr=Y+1 (lead_mo 8,9,10)
            # Lead 1 for May->JJA: init_year=Y -> seas_yr=Y   (lead_mo 2,3,4)
            expected_lead_range = {
                (11, "DJF", 1): (2, 4),
                (5, "DJF", 3): (8, 10),
                (5, "JJA", 1): (2, 4),
            }[(init_month, target_season, lead_seasons)]
            if not (expected_lead_range[0] <= lead_mo <= expected_lead_range[1]):
                continue
            val = float(row[var_col])
            if np.isfinite(val):
                mem_vals[(seas_yr, row["member"])].append(val)

    by_yr: dict[int, list[float]] = defaultdict(list)
    for (sy, _mem), vals in mem_vals.items():
        if len(vals) == 3:
            by_yr[sy].append(float(np.mean(vals)))

    return {sy: (float(np.mean(ms)), len(ms)) for sy, ms in by_yr.items() if len(ms) >= 3}


def main() -> int:
    usgs_monthly = load_usgs_staged(STAGED_DIR / "usgs_tva_unimpaired_monthly_1980_2024.csv")
    era5_hydro = vss.load_monthly_target_csv(STAGED_DIR / "era5_tva_monthly_hydro_1980_2025.csv")
    oni_map = vss.parse_oni_cpc(STAGED_DIR / "oni.ascii.txt")

    soil_root_col = "soil_root" if "soil_root" in era5_hydro else "sw23_tva"
    sw4_col = "sw4" if "sw4" in era5_hydro else "sw4_tva"

    seasons = ["DJF", "MAM", "JJA", "SON"]
    regimes = ["detrended", "frozen"]
    years_all = list(range(1983, 2025))

    seasonal_cv: dict[str, dict[str, Any]] = {}
    for g_name, g_col in GAUGE_COLUMNS:
        seasonal_cv[g_name] = {}
        for seas in seasons:
            y_map = vss.compute_seasonal_map(usgs_monthly[g_col], seas, 1981, 2025)
            era5_ro_map = vss.compute_seasonal_map(era5_hydro["ro_tot_mm_day"], seas, 1981, 2025)

            # Strictly causal Lead-1 issue season (shift_season returns (year, season))
            _, iss_seas = vss.shift_season(seas, 2000, 1)
            sr_map = vss.compute_seasonal_map(era5_hydro[soil_root_col], iss_seas, 1980, 2025)
            sw4_map = vss.compute_seasonal_map(era5_hydro[sw4_col], iss_seas, 1980, 2025)
            q_lag_map = vss.compute_seasonal_map(usgs_monthly[g_col], iss_seas, 1980, 2025)

            rows = []
            for yr in years_all:
                iss_y, iss_s = vss.shift_season(seas, yr, 1)
                if (
                    yr in y_map
                    and yr in era5_ro_map
                    and (iss_y, iss_s) in oni_map
                    and iss_y in sr_map
                    and iss_y in sw4_map
                    and iss_y in q_lag_map
                ):
                    rows.append(
                        (
                            yr,
                            y_map[yr],
                            era5_ro_map[yr],
                            oni_map[(iss_y, iss_s)],
                            sr_map[iss_y],
                            sw4_map[iss_y],
                            q_lag_map[iss_y],
                        )
                    )

            yrs = np.array([r[0] for r in rows], dtype=np.int64)
            yv = np.array([r[1] for r in rows], dtype=np.float64)
            e5 = np.array([r[2] for r in rows], dtype=np.float64)
            x_oni = np.array([[r[3]] for r in rows], dtype=np.float64)
            x_soil = np.array([[r[4], r[5]] for r in rows], dtype=np.float64)
            x_comb = np.array([[r[3], r[4], r[5]] for r in rows], dtype=np.float64)
            x_pers = np.array([[r[6]] for r in rows], dtype=np.float64)

            corr_era5 = vss.bootstrap_corr_ci(yv, e5, block_len=2, n_boot=5000)

            for reg in regimes:
                r_oni = vss.evaluate_blocked_cv(yrs, x_oni, yv, regime=reg, n_folds=5, purge_years=1, block_len=2, n_boot=5000)
                r_soil = vss.evaluate_blocked_cv(yrs, x_soil, yv, regime=reg, n_folds=5, purge_years=1, block_len=2, n_boot=5000)
                r_comb = vss.evaluate_blocked_cv(yrs, x_comb, yv, regime=reg, n_folds=5, purge_years=1, block_len=2, n_boot=5000)
                r_pers = vss.evaluate_blocked_cv(yrs, x_pers, yv, regime=reg, n_folds=5, purge_years=1, block_len=2, n_boot=5000)

                y_oof = np.array(r_comb["oof_y"], dtype=np.int64)
                ref_oof = np.array(r_comb["oof_ref"], dtype=np.float64)
                p_vs_oni = vss.paired_bootstrap_diff(
                    y_oof,
                    np.array(r_comb["oof_proba"], dtype=np.float64),
                    np.array(r_oni["oof_proba"], dtype=np.float64),
                    ref_oof,
                    block_len=2,
                    n_boot=5000,
                )
                p_vs_pers = vss.paired_bootstrap_diff(
                    y_oof,
                    np.array(r_comb["oof_proba"], dtype=np.float64),
                    np.array(r_pers["oof_proba"], dtype=np.float64),
                    ref_oof,
                    block_len=2,
                    n_boot=5000,
                )

                seasonal_cv[g_name][f"{seas}_{reg}"] = {
                    "n": int(len(yrs)),
                    "corr_with_era5_ro_tot": corr_era5,
                    "oni_only": vss.strip_oof(r_oni),
                    "era5_soil_only": vss.strip_oof(r_soil),
                    "oni_plus_soil": vss.strip_oof(r_comb),
                    "usgs_persistence": vss.strip_oof(r_pers),
                    "oni_soil_vs_oni": p_vs_oni,
                    "oni_soil_vs_usgs_pers": p_vs_pers,
                }

    # Direct verification of E3SMv3 S2S2D QRUNOFF against USGS 3-gauge composite
    e3sm_csv = STAGED_DIR / "e3sm_s2s2d_tva_monthly_10mem.csv"
    e3sm_vs_usgs: dict[str, Any] = {}
    for label, im, t_seas, l_seas in [
        ("Nov_DJF_L1", 11, "DJF", 1),
        ("May_DJF_L3", 5, "DJF", 3),
        ("May_JJA_L1", 5, "JJA", 1),
    ]:
        fcst_map = load_e3sm_seasonal_ensmean(e3sm_csv, im, t_seas, l_seas, "qrunoff_mm_day")
        obs_map = vss.compute_seasonal_map(usgs_monthly["r_3gauge_mean_mm_day"], t_seas, 1980, 2024)
        common_yrs = sorted(set(fcst_map.keys()) & set(obs_map.keys()))
        yrs = np.array(common_yrs, dtype=np.int64)
        xf = np.array([[fcst_map[y][0]] for y in common_yrs], dtype=np.float64)
        yo = np.array([obs_map[y] for y in common_yrs], dtype=np.float64)

        corr_raw = vss.bootstrap_corr_ci(xf[:, 0], yo, block_len=2, n_boot=5000)
        frz = vss.evaluate_blocked_cv(yrs, xf, yo, regime="frozen", n_folds=5, purge_years=1, block_len=2, n_boot=5000, emos_mode=True)
        det = vss.evaluate_blocked_cv(yrs, xf, yo, regime="detrended", n_folds=5, purge_years=1, block_len=2, n_boot=5000, emos_mode=True)
        e3sm_vs_usgs[label] = {
            "n": int(len(yrs)),
            "year_range": [int(yrs[0]), int(yrs[-1])],
            "corr_raw": corr_raw,
            "frozen_emos": vss.strip_oof(frz),
            "detrended_emos": vss.strip_oof(det),
        }

    payload = {
        "sites": SITES,
        "seasonal_cv": seasonal_cv,
        "e3sm_vs_usgs_3gauge": e3sm_vs_usgs,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_JSON} ({OUT_JSON.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
