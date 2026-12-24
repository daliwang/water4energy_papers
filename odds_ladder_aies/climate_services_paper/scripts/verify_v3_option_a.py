#!/usr/bin/env python3
"""Option A (v3) Comprehensive Verification Engine: Zero-Embargo Published Datasets.

Replaces unreleased E3SMv3 S2S2D completely with:
1. Full 7-model operational NOAA NMME multi-model suite (1982-2024, IRI Data Library):
   - COLA-CCSM4 (1982-2024, M=10, L=12): prec, tref, nino34, gulf_sst, runoff, soilw
   - COLA-CESM1 (1982-2024, M=10, L=12): prec, tref, nino34, gulf_sst, runoff, soilw
   - NCEP-CFSv2 (1982-2024, M=24, L=10): prec, tref, nino34, gulf_sst
   - CanSIPS-IC3 (1982-2024, M=20, L=12): prec, tref, nino34, gulf_sst
   - NASA-GEOSS2S (1982-2024, M=4->10, L=9): prec, tref, nino34, gulf_sst, runoff
   - GFDL-FLOR-A06 (1982-2020, M=12, L=12): prec, tref, nino34, gulf_sst
   - GFDL-SPEAR (1991-2024, M=15->30, L=12): prec, tref, nino34, gulf_sst
   - Plus equal-model-weighted NMME-MME (5-model full-record 1982-2024 & all-available 7-model)
     and NMME-Hydro3 (3-model coupled runoff ensemble: CCSM4 + CESM1 + GEOSS2S).
2. Independent gauge-forced NOAA CPC Land-Surface Water Balance (1980-2025):
   - CPC Global Monthly Soil Moisture V2 (0.5 deg, Fan & van den Dool 2004, JGR)
   - CPC US Climate Division Leaky-Bucket Water Balance (Huang et al. 1996, J. Climate: soilw + runoff)

Retains 100% of Pass 1 Co-Scientist C1-C10 statistical rigor (ordinal proportional-odds logistic,
purged 5-fold blocked CV, symmetric (X,y)-detrending, exact (1/3,1/3,1/3) reference, BH-FDR,
gap-respecting moving-block bootstrap, M_i/spread-aware EMOS, Weigel RPSS_D, Ferro Fair RPSS,
partial-r land-init vs dynamical attribution, bootstrapped dry/wet/3-cat REV, purged 2x2 NAO
factorial, and causal expanding linear-trend normals).

Auto-detects exact calendar-month / HUC-06 Lux CSV if merged later (`era5_tva_exact_monthly_hydro_1980_2025.csv`).

Writes:
- results_v3/v3_option_a_summary.json
- results_v3/v3_usgs_multilsm.json
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import pathlib
import sys
import time
from collections import defaultdict
from typing import Any

import numpy as np
from scipy.stats import norm

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import verify_v2_mac_revision as v2

OUT_DIR = ROOT / "results_v3"
OUT_DIR.mkdir(parents=True, exist_ok=True)

DATA_DIR = ROOT / "data_staged"
V2_SUMMARY_PATH = ROOT / "results_v2" / "v2_verification_summary.json"
V2_USGS_PATH = ROOT / "results_v2" / "v2_usgs_validation.json"

CORE5_MODELS = ["COLA-CCSM4", "COLA-CESM1", "NCEP-CFSv2", "CanSIPS-IC3", "NASA-GEOSS2S"]
ALL7_MODELS = [*CORE5_MODELS, "GFDL-FLOR-A06", "GFDL-SPEAR"]
HYDRO3_MODELS = ["COLA-CCSM4", "COLA-CESM1", "NASA-GEOSS2S"]
SOIL2_MODELS = ["COLA-CCSM4", "COLA-CESM1"]

SEASONS = {
    "DJF": (12, 1, 2),
    "MAM": (3, 4, 5),
    "JJA": (6, 7, 8),
    "SON": (9, 10, 11),
}


def load_monthly_flexible(path: pathlib.Path) -> dict[str, dict[tuple[int, int], float]]:
    cols: dict[str, dict[tuple[int, int], float]] = defaultdict(dict)
    with path.open() as f:
        for r in csv.DictReader(f):
            if "ym" in r and "-" in r["ym"]:
                yr, mo = map(int, r["ym"].split("-")[:2])
            elif "month" in r and "-" in str(r["month"]):
                yr, mo = map(int, r["month"].split("-")[:2])
            else:
                yr, mo = int(r["year"]), int(r["month"])
            for k, val in r.items():
                if k in ("ym", "year", "month"):
                    continue
                if val not in ("", "nan", "NaN", None):
                    try:
                        fv = float(val)
                        if math.isfinite(fv):
                            cols[k][(yr, mo)] = fv
                    except ValueError:
                        pass
    return dict(cols)


def load_nmme_members(gz_path: pathlib.Path) -> dict[tuple[str, int, int, int], dict[int, dict[str, float]]]:
    """Return nested dict[(model, init_year, init_month, lead_idx)][member][var] = val."""
    out: dict[tuple[str, int, int, int], dict[int, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    vcols = ["prec", "tref", "nino34", "gulf_sst", "runoff", "soilw"]
    with gzip.open(gz_path, "rt") as f:
        for r in csv.DictReader(f):
            key = (r["model"], int(r["init_year"]), int(r["init_month"]), int(r["lead_idx"]))
            mem = int(r["member"])
            d = out[key][mem]
            for c in vcols:
                s = r.get(c, "")
                if s:
                    fv = float(s)
                    if math.isfinite(fv):
                        d[c] = fv
    return out


def nmme_seasonal_members(
    mem_store: dict,
    model: str,
    init_month: int,
    leads: tuple[int, ...],
    var: str,
    target_year_offset: int,
) -> dict[int, np.ndarray]:
    """Return dict[target_year] -> 1D array of per-member seasonal means (requiring all len(leads) months)."""
    res: dict[int, np.ndarray] = {}
    for iy in range(1982, 2025):
        # Find common members present across all leads for this (model, iy, init_month)
        mem_sets = []
        ok = True
        for lidx in leads:
            bucket = mem_store.get((model, iy, init_month, lidx))
            if not bucket:
                ok = False
                break
            ms = {m for m, vd in bucket.items() if var in vd and math.isfinite(vd[var])}
            if not ms:
                ok = False
                break
            mem_sets.append(ms)
        if not ok:
            continue
        common = sorted(set.intersection(*mem_sets))
        if len(common) < 2:
            continue
        vals = []
        for m in common:
            vals.append(float(np.mean([mem_store[(model, iy, init_month, lidx)][m][var] for lidx in leads])))
        ty = iy + target_year_offset
        res[ty] = np.array(vals, dtype=np.float64)
    return res


def nmme_mme_seasonal(
    per_model_members: dict[str, dict[int, np.ndarray]],
    models: list[str],
    *,
    min_models: int = 3,
    standardize_per_model_in_fold: bool = False,
) -> dict[int, dict[str, Any]]:
    """Build equal-model-weighted MME mean, pooled member anomalies (per-model debiased on full/fold),
    total member count M_i, and between+within variance S2_i per target year.
    """
    all_years = sorted({y for m in models for y in per_model_members.get(m, {})})
    out: dict[int, dict[str, Any]] = {}
    for y in all_years:
        avail = [m for m in models if y in per_model_members.get(m, {})]
        if len(avail) < min_models:
            continue
        out[y] = {
            "models": avail,
            "n_models": len(avail),
            "per_model_arrays": {m: per_model_members[m][y] for m in avail},
            "M_total": int(sum(len(per_model_members[m][y]) for m in avail)),
        }
    return out


def eval_dynamical_blocked_cv(
    years: np.ndarray,
    mem_rows_by_year: dict[int, list[tuple[str, np.ndarray]]],  # list of (model_id, member_vals)
    y_obs_map: dict[int, float],
    *,
    detrend_xy: bool = False,
    n_folds: int = 5,
    purge_years: int = 1,
    n_boot: int = 5000,
    seed: int = 3001,
    equal_model_weight: bool = True,
) -> dict[str, Any]:
    """Blocked 5-fold purged CV for single-model or multi-model dynamical ensemble.

    Strictly inside each training fold:
      - Removes each contributing model's training-fold mean bias (and optional linear trend)
        before forming equal-model-weighted ensemble mean & pooled debiased member array.
      - Computes:
        (1) Equal-year-weighted empirical tercile counts -> Laplace RPSS, Weigel RPSS_D, Ferro Fair RPSS
        (2) Homoscedastic Normal-Quantile EMOS (exact (1/3,1/3,1/3) ref, b >= 0)
        (3) M_i / spread-aware heteroscedastic EMOS (exact (1/3,1/3,1/3) ref, b >= 0)
        (4) Deterministic r, single-member r, ANOVA RPC/SNR
    """
    yrs = np.array([y for y in sorted(years) if y in mem_rows_by_year and y in y_obs_map], dtype=np.int64)
    n = len(yrs)
    if n < 15:
        return {"n": int(n), "error": "too_few_years"}

    y_raw = np.array([y_obs_map[int(y)] for y in yrs], dtype=np.float64)
    folds = np.array_split(np.arange(n), n_folds)

    y_true_all = np.zeros(n, dtype=np.int64)
    p_emos_homo = np.zeros((n, 3), dtype=np.float64)
    p_emos_mi = np.zeros((n, 3), dtype=np.float64)
    counts_emp = np.zeros((n, 3), dtype=np.float64)
    M_arr = np.zeros(n, dtype=np.float64)
    fcst_anom_oof = np.zeros(n, dtype=np.float64)
    obs_anom_oof = np.zeros(n, dtype=np.float64)
    fold_rpss_mi: list[float] = []
    fold_rpss_homo: list[float] = []
    pooled_mems_oof: list[np.ndarray] = []

    for fi, te_idx in enumerate(folds):
        te_min, te_max = int(yrs[te_idx[0]]), int(yrs[te_idx[-1]])
        tr_mask = (yrs < te_min - purge_years) | (yrs > te_max + purge_years)
        tr_idx = np.where(tr_mask)[0]
        yrs_tr, yrs_te = yrs[tr_idx], yrs[te_idx]

        # Target anomaly & terciles strictly from training fold
        y_tr_raw = y_raw[tr_idx]
        y_te_raw = y_raw[te_idx]
        if detrend_xy:
            t_tr = yrs_tr.astype(np.float64) - float(np.mean(yrs_tr))
            t_te = yrs_te.astype(np.float64) - float(np.mean(yrs_tr))
            slope_y, int_y = np.polyfit(t_tr, y_tr_raw, 1)
            y_tr_a = y_tr_raw - (int_y + slope_y * t_tr)
            y_te_a = y_te_raw - (int_y + slope_y * t_te)
        else:
            mu_y = float(np.mean(y_tr_raw))
            y_tr_a = y_tr_raw - mu_y
            y_te_a = y_te_raw - mu_y

        q1, q2 = np.percentile(y_tr_a, [100.0 / 3.0, 200.0 / 3.0])
        y_te_lab = np.ones(len(te_idx), dtype=np.int64)
        y_te_lab[y_te_a < q1] = 0
        y_te_lab[y_te_a > q2] = 2
        y_true_all[te_idx] = y_te_lab
        obs_anom_oof[te_idx] = y_te_a

        # Per-model training-fold bias/trend removal (strictly causal to fold!)
        model_ids = sorted({mid for idx in tr_idx for mid, _ in mem_rows_by_year[int(yrs[idx])]})
        mod_params: dict[str, tuple[float, float, float]] = {}
        t_mean = float(np.mean(yrs_tr))
        for mid in model_ids:
            mt_y, mt_v = [], []
            for idx in tr_idx:
                for m_id, arr in mem_rows_by_year[int(yrs[idx])]:
                    if m_id == mid:
                        mt_y.append(float(yrs[idx]) - t_mean)
                        mt_v.append(float(np.mean(arr)))
            if len(mt_v) >= 6 and detrend_xy:
                sl, ic = np.polyfit(np.array(mt_y), np.array(mt_v), 1)
                mod_params[mid] = (float(ic), float(sl), t_mean)
            elif len(mt_v) >= 1:
                mod_params[mid] = (float(np.mean(mt_v)), 0.0, t_mean)

        def _build_fold_fcst(indices: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[np.ndarray]]:
            f_means, m_cnts, s2_vals, mem_lists = [], [], [], []
            for idx in indices:
                yr_val = int(yrs[idx])
                entries = mem_rows_by_year[yr_val]
                per_mod_means, per_mod_vars, pooled = [], [], []
                for m_id, arr in entries:
                    if m_id not in mod_params:
                        continue
                    ic, sl, tm = mod_params[m_id]
                    a_deb = arr - (ic + sl * (float(yr_val) - tm))
                    per_mod_means.append(float(np.mean(a_deb)))
                    per_mod_vars.append(float(np.var(a_deb, ddof=1)) if len(a_deb) > 1 else 0.0)
                    pooled.append(a_deb)
                if not pooled:
                    # Fallback to first available model mean
                    arr0 = entries[0][1]
                    pooled = [arr0 - float(np.mean(arr0))]
                    per_mod_means = [0.0]
                    per_mod_vars = [float(np.var(arr0, ddof=1)) if len(arr0) > 1 else 1.0]
                pool_arr = np.concatenate(pooled)
                if equal_model_weight:
                    f_mu = float(np.mean(per_mod_means))
                else:
                    f_mu = float(np.mean(pool_arr))
                # Total effective within-year variance across members
                s2 = float(np.var(pool_arr, ddof=1)) if len(pool_arr) > 1 else 1.0
                f_means.append(f_mu)
                m_cnts.append(float(len(pool_arr)))
                s2_vals.append(max(s2, 1e-8))
                mem_lists.append(pool_arr)
            return np.array(f_means), np.array(m_cnts), np.array(s2_vals), mem_lists

        f_tr, M_tr, S2_tr, mems_tr = _build_fold_fcst(tr_idx)
        f_te, M_te, S2_te, mems_te = _build_fold_fcst(te_idx)
        fcst_anom_oof[te_idx] = f_te
        M_arr[te_idx] = M_te
        pooled_mems_oof.extend(mems_te)

        # Equal-year-weighted empirical member quantiles (C6)
        mq1, mq2 = v2.equal_year_weighted_quantiles(mems_tr, [1.0 / 3.0, 2.0 / 3.0])
        for loc_i, mv in enumerate(mems_te):
            c0 = float(np.sum(mv < mq1))
            c2 = float(np.sum(mv > mq2))
            c1 = float(len(mv)) - c0 - c2
            counts_emp[te_idx[loc_i]] = [c0, c1, c2]

        # Homoscedastic EMOS
        ph = v2.fit_predict_nq_emos(yrs_tr, f_tr, y_tr_a, f_te, non_negative=True, purge_years=purge_years)
        p_emos_homo[te_idx] = ph
        # M_i / spread-aware EMOS
        pm = v2.fit_predict_nq_emos(
            yrs_tr, f_tr, y_tr_a, f_te,
            non_negative=True, purge_years=purge_years,
            M_tr=M_tr, M_te=M_te, S2_tr=S2_tr, S2_te=S2_te,
        )
        p_emos_mi[te_idx] = pm

        ref_te = v2.rps_score(y_te_lab, np.full((len(te_idx), 3), 1.0 / 3.0))
        fold_rpss_homo.append(round(1.0 - float(np.mean(v2.rps_score(y_te_lab, ph))) / float(np.mean(ref_te)), 4))
        fold_rpss_mi.append(round(1.0 - float(np.mean(v2.rps_score(y_te_lab, pm))) / float(np.mean(ref_te)), 4))

    # Score full OOF predictions
    p_ref = np.full((n, 3), 1.0 / 3.0)
    ci_homo = v2.bootstrap_skill_ci(yrs, y_true_all, p_emos_homo, p_ref, n_boot=n_boot, seed=seed)
    ci_mi = v2.bootstrap_skill_ci(yrs, y_true_all, p_emos_mi, p_ref, n_boot=n_boot, seed=seed + 1)
    fair_emp = v2.fair_and_debiased_rpss_ci(yrs, y_true_all, counts_emp, M_arr, n_boot=n_boot, seed=seed + 2)
    r_det = v2.bootstrap_corr_ci(yrs, fcst_anom_oof, obs_anom_oof, n_boot=n_boot, seed=seed + 3)

    # Equal-year single-member r & physical slope
    sm_rs, sm_slopes = [], []
    # Reorder pooled_mems_oof to align with yrs (folds are sequential, so already in order!)
    # Sample single-member correlation by averaging across member draws (equal year weight)
    max_m = int(np.min(M_arr))
    rng_sm = np.random.default_rng(seed + 11)
    for _ in range(200):
        draw = np.array([rng_sm.choice(mv) for mv in pooled_mems_oof], dtype=np.float64)
        if np.std(draw) > 1e-12 and np.std(obs_anom_oof) > 1e-12:
            sm_rs.append(float(np.corrcoef(draw, obs_anom_oof)[0, 1]))
            sm_slopes.append(float(np.cov(draw, obs_anom_oof, ddof=1)[0, 1] / np.var(draw, ddof=1)))
    rpc_info = v2.anova_rpc_and_snr(pooled_mems_oof, obs_anom_oof)

    return {
        "n": int(n),
        "years_range": f"{int(yrs[0])}-{int(yrs[-1])}",
        "M_min": int(np.min(M_arr)),
        "M_max": int(np.max(M_arr)),
        "M_mean": round(float(np.mean(M_arr)), 1),
        "detrend_xy": detrend_xy,
        "r_ensmean": r_det,
        "r_single_member_mean": round(float(np.mean(sm_rs)), 4) if sm_rs else None,
        "slope_single_member": round(float(np.mean(sm_slopes)), 4) if sm_slopes else None,
        "anova": rpc_info,
        "emos_homo": ci_homo,
        "emos_mi": ci_mi,
        "empirical_fair": fair_emp,
        "fold_rpss_homo": fold_rpss_homo,
        "fold_rpss_mi": fold_rpss_mi,
        "_oof_years": yrs,
        "_oof_y_true": y_true_all,
        "_oof_proba_mi": p_emos_mi,
        "_oof_proba_homo": p_emos_homo,
        "_oof_fcst_anom": fcst_anom_oof,
        "_oof_obs_anom": obs_anom_oof,
    }


def strip_private(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: strip_private(val) for k, val in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [strip_private(x) for x in obj]
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


def trend_shift_diagnostic(
    series_map: dict[int, float],
    yrs_early: range = range(1983, 2008),
    yrs_late: range = range(2009, 2024),
    yrs_full: range = range(1983, 2025),
    seed: int = 3100,
) -> dict[str, Any]:
    e_vals = np.array([series_map[y] for y in yrs_early if y in series_map and math.isfinite(series_map[y])], float)
    l_vals = np.array([series_map[y] for y in yrs_late if y in series_map and math.isfinite(series_map[y])], float)
    f_yrs = np.array([y for y in yrs_full if y in series_map and math.isfinite(series_map[y])], int)
    f_vals = np.array([series_map[int(y)] for y in f_yrs], float)
    q1, q2 = np.percentile(e_vals, [100.0 / 3.0, 200.0 / 3.0])
    c_lo = int(np.sum(l_vals < q1))
    c_hi = int(np.sum(l_vals > q2))
    c_md = int(len(l_vals) - c_lo - c_hi)

    t_dec = (f_yrs - f_yrs[0]).astype(float) / 10.0
    slope = float(np.polyfit(t_dec, f_vals, 1)[0])
    rng = np.random.default_rng(seed)
    idx = v2.gap_respecting_block_indices(f_yrs, 2, 5000, rng)
    sb = np.array([np.polyfit(t_dec[row], f_vals[row], 1)[0] for row in idx], float)
    slo, shi = np.percentile(sb, [2.5, 97.5])
    mu_e, mu_l = float(np.mean(e_vals)), float(np.mean(l_vals))
    return {
        "n_early": int(len(e_vals)),
        "n_late": int(len(l_vals)),
        "mean_early": round(mu_e, 5),
        "mean_late": round(mu_l, 5),
        "diff": round(mu_l - mu_e, 5),
        "pct_change": round(100.0 * (mu_l - mu_e) / abs(mu_e), 2) if abs(mu_e) > 1e-12 else None,
        "slope_per_dec": round(slope, 5),
        "slope_ci_lo": round(float(slo), 5),
        "slope_ci_hi": round(float(shi), 5),
        "slope_sig_95": bool(slo > 0.0 or shi < 0.0),
        "frozen_2009_2023_counts": [c_lo, c_md, c_hi],
    }


def main() -> int:
    t0 = time.time()
    print("=== v3 OPTION A VERIFICATION ENGINE (NOAA NMME 7-MODEL + NOAA CPC + 8 USGS) ===")

    # 1. Load observational & reanalysis datasets
    era5_exact_ref = load_monthly_flexible(DATA_DIR / "tva_monthly_means_1980_2024.csv")
    daymet = load_monthly_flexible(DATA_DIR / "tva_monthly_means_daymet_1980_2024.csv")
    era5_hydro_7day = load_monthly_flexible(DATA_DIR / "era5_tva_monthly_hydro_1980_2025.csv")
    lux_era5_path = DATA_DIR / "era5_tva_exact_monthly_hydro_1980_2025.csv"
    has_lux_exact = lux_era5_path.exists()
    # Use exact calendar-month ERA5 hydro (1980-2025) as PRIMARY when present (C3 + C4 HUC-06!)
    era5_hydro = load_monthly_flexible(lux_era5_path) if has_lux_exact else era5_hydro_7day
    era5_exact = era5_exact_ref
    cpc_hydro = load_monthly_flexible(DATA_DIR / "cpc_tva_monthly_hydro_1980_2025.csv")
    usgs_raw = load_monthly_flexible(DATA_DIR / "usgs_tva_expanded_monthly_1980_2024.csv")
    usgs = v2.build_additional_usgs_composites(usgs_raw)
    oni_map, _ = v2.parse_oni_cpc(DATA_DIR / "oni.ascii.txt")
    nao_monthly = v2.parse_psl_matrix(DATA_DIR / "nao.data")

    print(f"Loaded obs/reanalyses | Lux exact calendar-month HUC-06 ERA5 active: {has_lux_exact}")

    # Load existing v2 JSONs to preserve exact C1/C3/C5 unchanged baseline sections
    v2_sum = json.loads(V2_SUMMARY_PATH.read_text()) if V2_SUMMARY_PATH.exists() else {}

    # Seasonal helper maps
    def smap(col_dict: dict[tuple[int, int], float], season: str) -> dict[int, float]:
        return v2.compute_seasonal_map(col_dict, season)

    def wmap(col_dict: dict[tuple[int, int], float], months: tuple[int, ...]) -> dict[int, float]:
        return v2.compute_window_map(col_dict, [(0, m) for m in months])

    # Core seasonal observational series
    obs_djf_p_era5 = smap(era5_exact["tp_mm_day"], "DJF")
    obs_djf_p_day = smap(daymet["tp_mm_day"], "DJF")
    obs_djf_t_era5 = smap(era5_exact["t2m_C"], "DJF")
    obs_djf_t_day = smap(daymet["t2m_C"], "DJF")
    obs_mam_p_era5 = smap(era5_exact["tp_mm_day"], "MAM")
    obs_mam_p_day = smap(daymet["tp_mm_day"], "MAM")
    obs_mam_t_era5 = smap(era5_exact["t2m_C"], "MAM")
    obs_jja_p_era5 = smap(era5_exact["tp_mm_day"], "JJA")
    obs_jja_p_day = smap(daymet["tp_mm_day"], "JJA")
    obs_jja_t_era5 = smap(era5_exact["t2m_C"], "JJA")
    obs_jja_t_day = smap(daymet["t2m_C"], "JJA")
    obs_son_p_era5 = smap(era5_exact["tp_mm_day"], "SON")
    obs_son_t_era5 = smap(era5_exact["t2m_C"], "SON")

    obs_djf_era5_ro = smap(era5_hydro["ro_tot_mm_day"], "DJF")
    obs_djf_era5_ssro = smap(era5_hydro["ssro_mm_day"], "DJF")
    obs_jja_era5_ro = smap(era5_hydro["ro_tot_mm_day"], "JJA")
    obs_jja_era5_ssro = smap(era5_hydro["ssro_mm_day"], "JJA")
    obs_djf_cpc_ro = smap(cpc_hydro["cpc_div_runoff_mm_day"], "DJF")
    obs_jja_cpc_ro = smap(cpc_hydro["cpc_div_runoff_mm_day"], "JJA")
    obs_mam_cpc_ro = smap(cpc_hydro["cpc_div_runoff_mm_day"], "MAM")

    # Predictor maps (for target winter y, SON is y-1; for JJA y, MAM is y)
    son_oni = {y: oni_map[(y - 1, "SON")] for y in range(1983, 2025) if (y - 1, "SON") in oni_map}
    aso_oni = {y: oni_map[(y - 1, "ASO")] for y in range(1983, 2025) if (y - 1, "ASO") in oni_map}
    jas_oni = {y: oni_map[(y - 1, "JAS")] for y in range(1983, 2025) if (y - 1, "JAS") in oni_map}
    fma_oni = {y: oni_map[(y - 1, "FMA")] for y in range(1983, 2025) if (y - 1, "FMA") in oni_map}
    mam_oni_for_djf = {y: oni_map[(y - 1, "MAM")] for y in range(1983, 2025) if (y - 1, "MAM") in oni_map}
    mam_oni_for_jja = {y: oni_map[(y, "MAM")] for y in range(1983, 2025) if (y, "MAM") in oni_map}
    fma_oni_for_jja = {y: oni_map[(y, "FMA")] for y in range(1983, 2025) if (y, "FMA") in oni_map}

    # Lagged soil moisture maps
    son_era5_soil = {y: smap(era5_hydro["soil_root"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    aso_era5_soil = {y: wmap(era5_hydro["soil_root"], (8, 9, 10)).get(y - 1, np.nan) for y in range(1983, 2025)}
    fma_era5_soil_djf = {y: wmap(era5_hydro["soil_root"], (2, 3, 4)).get(y - 1, np.nan) for y in range(1983, 2025)}
    mam_era5_soil_jja = smap(era5_hydro["soil_root"], "MAM")

    son_cpc_gmsm = {y: smap(cpc_hydro["cpc_gmsm_soilw_mm"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    son_cpc_div = {y: smap(cpc_hydro["cpc_div_soilw_mm"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    aso_cpc_gmsm = {y: wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (8, 9, 10)).get(y - 1, np.nan) for y in range(1983, 2025)}
    fma_cpc_gmsm_djf = {y: wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (2, 3, 4)).get(y - 1, np.nan) for y in range(1983, 2025)}
    mam_cpc_gmsm_jja = smap(cpc_hydro["cpc_gmsm_soilw_mm"], "MAM")
    mam_cpc_div_jja = smap(cpc_hydro["cpc_div_soilw_mm"], "MAM")
    fma_cpc_gmsm_jja = wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (2, 3, 4))
    sepoct_cpc_gmsm = {y: wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (9, 10)).get(y - 1, np.nan) for y in range(1983, 2025)}
    marapr_cpc_gmsm_jja = wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (3, 4))

    # =========================================================================
    # PART A: MULTI-LSM SECULAR DRIFT & 4-REGIME USGS HYDROLOGICAL AUDIT (C2/C4)
    # =========================================================================
    print("\n--- PART A: Multi-LSM (ERA5 HTESSEL vs NOAA CPC Leaky Bucket vs 8 USGS) ---")
    usgs_targets = {
        "hcdn6_aw": "r_hcdn6_avail_aw_mm_day",
        "all8_aw": "r_all8_avail_aw_mm_day",
        "3gauge_aw": "r_3gauge_avail_aw_mm_day",
        "3gauge_eq": "r_3gauge_eq_mm_day",
        "east_aw": "r_east_aw_mm_day",
        "central_west_aw": "r_central_west_aw_mm_day",
        "clinch_03528000": "r_03528000_mm_day",
        "french_broad_03455000": "r_03455000_mm_day",
        "little_river_03497300": "r_03497300_mm_day",
        "powell_03531500": "r_03531500_mm_day",
        "emory_03540500": "r_03540500_mm_day",
        "sequatchie_03571000": "r_03571000_mm_day",
        "paint_rock_03574500": "r_03574500_mm_day",
        "buffalo_03604000": "r_03604000_mm_day",
    }

    # Exact calendar-month HUC-06 & sub-basin ERA5 hydrology (C3 & C4 closed!)
    obs_djf_era5_huc06_ro = smap(era5_hydro["huc06_ro_tot_mm_day"], "DJF") if has_lux_exact else obs_djf_era5_ro
    obs_djf_era5_huc06_ssro = smap(era5_hydro["huc06_ssro_mm_day"], "DJF") if has_lux_exact else obs_djf_era5_ssro
    obs_jja_era5_huc06_ro = smap(era5_hydro["huc06_ro_tot_mm_day"], "JJA") if has_lux_exact else obs_jja_era5_ro
    obs_jja_era5_huc06_ssro = smap(era5_hydro["huc06_ssro_mm_day"], "JJA") if has_lux_exact else obs_jja_era5_ssro
    obs_djf_era5_huc06_p = smap(era5_hydro["huc06_tp_mm_day"], "DJF") if has_lux_exact else obs_djf_p_era5

    son_era5_huc06_soil = {y: smap(era5_hydro["huc06_sw23"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)} if has_lux_exact else son_era5_soil
    son_era5_east_soil = {y: smap(era5_hydro["east_sw23"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)} if has_lux_exact else son_era5_soil
    son_era5_cw_soil = {y: smap(era5_hydro["cw_sw23"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)} if has_lux_exact else son_era5_soil
    mam_era5_huc06_soil_jja = smap(era5_hydro["huc06_sw23"], "MAM") if has_lux_exact else mam_era5_soil_jja

    # Legacy 7-day ERA5 maps strictly for C3 exact-vs-7day quantitative delta audit
    son_era5_7day_soil = {y: smap(era5_hydro_7day["soil_root"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    mam_era5_7day_soil_jja = smap(era5_hydro_7day["soil_root"], "MAM")
    obs_djf_era5_7day_ro = smap(era5_hydro_7day["ro_tot_mm_day"], "DJF")
    obs_jja_era5_7day_ssro = smap(era5_hydro_7day["ssro_mm_day"], "JJA")

    # 1. Three-way secular drift table (1983-2007 vs 2009-2023) — Exact Calendar-Month Box & HUC-06 vs CPC vs USGS
    drift_audit = {
        "SON_ERA5_exact_box_soil_root": trend_shift_diagnostic(son_era5_soil, seed=3101),
        "SON_ERA5_exact_huc06_sw23": trend_shift_diagnostic(son_era5_huc06_soil, seed=3113),
        "SON_ERA5_7day_soil_root": trend_shift_diagnostic(son_era5_7day_soil, seed=3114),
        "SON_CPC_GMSM_soilw": trend_shift_diagnostic(son_cpc_gmsm, seed=3102),
        "SON_CPC_Div_soilw": trend_shift_diagnostic(son_cpc_div, seed=3103),
        "DJF_ERA5_exact_box_ro_tot": trend_shift_diagnostic(obs_djf_era5_ro, seed=3104),
        "DJF_ERA5_exact_box_ssro": trend_shift_diagnostic(obs_djf_era5_ssro, seed=3105),
        "DJF_ERA5_exact_huc06_ro_tot": trend_shift_diagnostic(obs_djf_era5_huc06_ro, seed=3115),
        "DJF_ERA5_exact_huc06_ssro": trend_shift_diagnostic(obs_djf_era5_huc06_ssro, seed=3116),
        "DJF_CPC_Div_runoff": trend_shift_diagnostic(obs_djf_cpc_ro, seed=3106),
        "DJF_USGS_HCDN6_AW": trend_shift_diagnostic(smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF"), seed=3107),
        "DJF_USGS_All8_AW": trend_shift_diagnostic(smap(usgs["r_all8_avail_aw_mm_day"], "DJF"), seed=3108),
        "DJF_USGS_East_AW": trend_shift_diagnostic(smap(usgs["r_east_aw_mm_day"], "DJF"), seed=3109),
        "DJF_USGS_CW_AW": trend_shift_diagnostic(smap(usgs["r_central_west_aw_mm_day"], "DJF"), seed=3110),
        "DJF_ERA5_P": trend_shift_diagnostic(obs_djf_p_era5, seed=3111),
        "DJF_ERA5_HUC06_P": trend_shift_diagnostic(obs_djf_era5_huc06_p, seed=3117),
        "DJF_Daymet_P": trend_shift_diagnostic(obs_djf_p_day, seed=3112),
    }

    # C3 & C4 Direct Quantitative Audit: Legacy 7-Day vs Exact Box vs Exact HUC-06 Polygon!
    yrs_42 = np.arange(1983, 2025, dtype=np.int64)
    def _quick_cv(xm_list, ym, det=True):
        X = np.column_stack([[xm[int(y)] for y in yrs_42] for xm in xm_list]).astype(float)
        yv = np.array([ym[int(y)] for y in yrs_42], float)
        return v2.strip_oof(v2.evaluate_blocked_cv_v2(yrs_42, X, yv, regime="detrended_xy" if det else "frozen", n_boot=5000, include_rev=False))

    def _tercile_flip_rate(m1, m2):
        a = np.array([m1[int(y)] for y in yrs_42], float)
        b = np.array([m2[int(y)] for y in yrs_42], float)
        la = np.digitize(a, np.percentile(a, [100.0/3.0, 200.0/3.0]))
        lb = np.digitize(b, np.percentile(b, [100.0/3.0, 200.0/3.0]))
        return {"r": round(float(np.corrcoef(a, b)[0, 1]), 5), "tercile_flip_pct": round(100.0 * float(np.mean(la != lb)), 2)}

    c3_c4_lux_audit = {
        "lux_qc_receipt": json.loads((DATA_DIR / "lux_exact_era5_huc06_qc.json").read_text()) if (DATA_DIR / "lux_exact_era5_huc06_qc.json").exists() else {},
        "parity_7day_vs_exact_box_DJF_ro": _tercile_flip_rate(obs_djf_era5_7day_ro, obs_djf_era5_ro),
        "parity_7day_vs_exact_box_JJA_ssro": _tercile_flip_rate(obs_jja_era5_7day_ssro, obs_jja_era5_ssro),
        "parity_exact_box_vs_huc06_DJF_ro": _tercile_flip_rate(obs_djf_era5_ro, obs_djf_era5_huc06_ro),
        "parity_exact_box_vs_huc06_JJA_ssro": _tercile_flip_rate(obs_jja_era5_ssro, obs_jja_era5_huc06_ssro),
        "r_DJF_HCDN6_vs_ERA5_7day_box": round(float(np.corrcoef([obs_djf_era5_7day_ro[y] for y in yrs_42], [smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")[y] for y in yrs_42])[0, 1]), 4),
        "r_DJF_HCDN6_vs_ERA5_exact_box": round(float(np.corrcoef([obs_djf_era5_ro[y] for y in yrs_42], [smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")[y] for y in yrs_42])[0, 1]), 4),
        "r_DJF_HCDN6_vs_ERA5_exact_huc06": round(float(np.corrcoef([obs_djf_era5_huc06_ro[y] for y in yrs_42], [smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")[y] for y in yrs_42])[0, 1]), 4),
        "r_DJF_HCDN6_vs_CPC_Div_ro": round(float(np.corrcoef([obs_djf_cpc_ro[y] for y in yrs_42], [smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")[y] for y in yrs_42])[0, 1]), 4),
        "DJF_ERA5_ro_7day_box_ONI_Soil": _quick_cv([son_oni, son_era5_7day_soil], obs_djf_era5_7day_ro, True)["rpss"],
        "DJF_ERA5_ro_exact_box_ONI_Soil": _quick_cv([son_oni, son_era5_soil], obs_djf_era5_ro, True)["rpss"],
        "DJF_ERA5_ro_exact_huc06_ONI_Soil": _quick_cv([son_oni, son_era5_huc06_soil], obs_djf_era5_huc06_ro, True)["rpss"],
        "JJA_ERA5_ssro_7day_box_Soil": _quick_cv([mam_era5_7day_soil_jja], obs_jja_era5_7day_ssro, True)["rpss"],
        "JJA_ERA5_ssro_exact_box_Soil": _quick_cv([mam_era5_soil_jja], obs_jja_era5_ssro, True)["rpss"],
        "JJA_ERA5_ssro_exact_huc06_Soil": _quick_cv([mam_era5_huc06_soil_jja], obs_jja_era5_huc06_ssro, True)["rpss"],
        "DJF_HCDN6_exact_huc06_ONI_Soil_det": _quick_cv([son_oni, son_era5_huc06_soil], smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF"), True)["rpss"],
        "DJF_HCDN6_exact_huc06_ONI_Soil_frz": _quick_cv([son_oni, son_era5_huc06_soil], smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF"), False)["rpss"],
        "DJF_EastAW_exact_east_ONI_Soil_det": _quick_cv([son_oni, son_era5_east_soil], smap(usgs["r_east_aw_mm_day"], "DJF"), True)["rpss"],
        "DJF_CWAW_exact_cw_ONI_Soil_det": _quick_cv([son_oni, son_era5_cw_soil], smap(usgs["r_central_west_aw_mm_day"], "DJF"), True)["rpss"],
        "JJA_HCDN6_exact_huc06_Soil_det": _quick_cv([mam_era5_huc06_soil_jja], smap(usgs["r_hcdn6_avail_aw_mm_day"], "JJA"), True)["rpss"],
    }
    print(f"  C3/C4 Lux Audit: r(HCDN6, ERA5 DJF): 7-day={c3_c4_lux_audit['r_DJF_HCDN6_vs_ERA5_7day_box']:.3f} -> "
          f"exact_box={c3_c4_lux_audit['r_DJF_HCDN6_vs_ERA5_exact_box']:.3f} -> "
          f"exact_HUC06={c3_c4_lux_audit['r_DJF_HCDN6_vs_ERA5_exact_huc06']:.3f} | "
          f"JJA ssro RPSS: 7-day={c3_c4_lux_audit['JJA_ERA5_ssro_7day_box_Soil']['point']:+.3f} -> "
          f"exact_box={c3_c4_lux_audit['JJA_ERA5_ssro_exact_box_Soil']['point']:+.3f} -> "
          f"exact_HUC06={c3_c4_lux_audit['JJA_ERA5_ssro_exact_huc06_Soil']['point']:+.3f}")

    # Interannual correlation matrix (DJF, MAM, JJA, SON, monthly)
    interannual_r = {}
    for seas_name in ["DJF", "MAM", "JJA", "SON"]:
        u_s = smap(usgs["r_hcdn6_avail_aw_mm_day"], seas_name)
        e_s = smap(era5_hydro["ro_tot_mm_day"], seas_name)
        c_s = smap(cpc_hydro["cpc_div_runoff_mm_day"], seas_name)
        yrs_c = np.array([y for y in range(1983, 2025) if y in u_s and y in e_s and y in c_s], int)
        interannual_r[seas_name] = {
            "era5_vs_hcdn6": v2.bootstrap_corr_ci(yrs_c, np.array([e_s[y] for y in yrs_c]), np.array([u_s[y] for y in yrs_c]), n_boot=2000, seed=3120),
            "cpc_vs_hcdn6": v2.bootstrap_corr_ci(yrs_c, np.array([c_s[y] for y in yrs_c]), np.array([u_s[y] for y in yrs_c]), n_boot=2000, seed=3121),
            "cpc_vs_era5": v2.bootstrap_corr_ci(yrs_c, np.array([c_s[y] for y in yrs_c]), np.array([e_s[y] for y in yrs_c]), n_boot=2000, seed=3122),
        }

    # 2. 4-Regime Winter (DJF) & Summer (JJA) Verification comparing ERA5 Soil vs CPC Soil vs Lagged Q
    def run_4regime(
        y_map: dict[int, float],
        x_maps: list[dict[int, float]],
        seed_base: int,
    ) -> dict[str, Any]:
        yrs = np.array([
            y for y in range(1983, 2025)
            if y in y_map and math.isfinite(y_map[y])
            and all(y in xm and math.isfinite(xm[y]) for xm in x_maps)
        ], dtype=np.int64)
        y_vec = np.array([y_map[int(y)] for y in yrs], dtype=np.float64)
        X_mat = np.column_stack([[xm[int(y)] for y in yrs] for xm in x_maps]).astype(np.float64)

        res_frz = v2.evaluate_blocked_cv_v2(yrs, X_mat, y_vec, regime="frozen", n_boot=5000, include_rev=False)
        res_det = v2.evaluate_blocked_cv_v2(yrs, X_mat, y_vec, regime="detrended_xy", n_boot=5000, include_rev=True)
        res_exp = v2.evaluate_causal_expanding_cv(yrs, X_mat, y_vec, start_test_year=1998, regime="frozen", n_boot=5000)
        res_pro_frz = v2.evaluate_prospective_normal_regime(
            yrs, X_mat, y_vec, normal_mode="frozen", model_mode="frozen", model_kind="ordinal", n_boot=5000,
        )
        res_pro_r25 = v2.evaluate_prospective_normal_regime(
            yrs, X_mat, y_vec, normal_mode="rolling", window_years=25, model_mode="rolling", model_kind="ordinal", n_boot=5000,
        )
        res_pro_lin = v2.evaluate_prospective_normal_regime(
            yrs, X_mat, y_vec, normal_mode="expanding_linear", model_mode="rolling", model_kind="ordinal", n_boot=5000,
        )
        return {
            "n": int(len(yrs)),
            "frozen_cv": res_frz,
            "detrended_xy_cv": res_det,
            "causal_expanding_cv": res_exp,
            "prospective_frozen": res_pro_frz,
            "prospective_rolling25": res_pro_r25,
            "prospective_exp_linear": res_pro_lin,
        }

    djf_multilsm: dict[str, Any] = {}
    jja_multilsm: dict[str, Any] = {}
    rev_store: dict[str, Any] = {}

    # Evaluate on key composites + CPC runoff + ERA5 runoff + all 8 individual gauges
    djf_eval_targets = {
        **{k: smap(usgs[col], "DJF") for k, col in usgs_targets.items()},
        "cpc_div_runoff": obs_djf_cpc_ro,
        "era5_ro_tot": obs_djf_era5_ro,
        "era5_ssro": obs_djf_era5_ssro,
    }
    jja_eval_targets = {
        **{k: smap(usgs[col], "JJA") for k, col in usgs_targets.items()},
        "cpc_div_runoff": obs_jja_cpc_ro,
        "era5_ro_tot": obs_jja_era5_ro,
        "era5_ssro": obs_jja_era5_ssro,
    }

    s_i = 3200
    for tname, y_djf in djf_eval_targets.items():
        # Lagged SON target discharge/runoff
        if tname in usgs_targets:
            son_q_raw = smap(usgs[usgs_targets[tname]], "SON")
        elif tname == "cpc_div_runoff":
            son_q_raw = smap(cpc_hydro["cpc_div_runoff_mm_day"], "SON")
        elif tname == "era5_ro_tot":
            son_q_raw = smap(era5_hydro["ro_tot_mm_day"], "SON")
        else:
            son_q_raw = smap(era5_hydro["ssro_mm_day"], "SON")
        son_q = {y: son_q_raw.get(y - 1, np.nan) for y in range(1983, 2025)}

        djf_multilsm[tname] = {
            "ONI": run_4regime(y_djf, [son_oni], s_i),
            "ONI_ERA5_Soil": run_4regime(y_djf, [son_oni, son_era5_soil], s_i + 10),
            "ONI_CPC_GMSM": run_4regime(y_djf, [son_oni, son_cpc_gmsm], s_i + 20),
            "ONI_CPC_Div": run_4regime(y_djf, [son_oni, son_cpc_div], s_i + 30),
            "ONI_Q": run_4regime(y_djf, [son_oni, son_q], s_i + 40),
            "ONI_Q_CPC_GMSM": run_4regime(y_djf, [son_oni, son_q, son_cpc_gmsm], s_i + 50),
        }
        s_i += 70

    # Summer JJA audit (key discovery: CPC GMSM Soil vs ERA5 Soil vs Local Q Persistence!)
    for tname, y_jja in jja_eval_targets.items():
        if tname in usgs_targets:
            mam_q = smap(usgs[usgs_targets[tname]], "MAM")
        elif tname == "cpc_div_runoff":
            mam_q = obs_mam_cpc_ro
        elif tname == "era5_ro_tot":
            mam_q = smap(era5_hydro["ro_tot_mm_day"], "MAM")
        else:
            mam_q = smap(era5_hydro["ssro_mm_day"], "MAM")

        jja_multilsm[tname] = {
            "ERA5_Soil": run_4regime(y_jja, [mam_era5_soil_jja], s_i),
            "CPC_GMSM_Soil": run_4regime(y_jja, [mam_cpc_gmsm_jja], s_i + 10),
            "CPC_Div_Soil": run_4regime(y_jja, [mam_cpc_div_jja], s_i + 20),
            "Lagged_Q": run_4regime(y_jja, [mam_q], s_i + 30),
            "ONI_CPC_GMSM": run_4regime(y_jja, [mam_oni_for_jja, mam_cpc_gmsm_jja], s_i + 40),
            "Q_CPC_GMSM": run_4regime(y_jja, [mam_q, mam_cpc_gmsm_jja], s_i + 50),
            "CPC_GMSM_MarApr_bf": v2.evaluate_blocked_cv_v2(
                np.array([y for y in range(1983, 2025) if y in y_jja and y in marapr_cpc_gmsm_jja], int),
                np.array([[marapr_cpc_gmsm_jja[y]] for y in range(1983, 2025) if y in y_jja and y in marapr_cpc_gmsm_jja], float),
                np.array([y_jja[y] for y in range(1983, 2025) if y in y_jja and y in marapr_cpc_gmsm_jja], float),
                regime="detrended_xy", n_boot=5000, include_rev=False,
            ),
        }
        s_i += 70

    # Paired bootstrap tests on HCDN-6 AW: ONI+CPC_GMSM vs ONI+ERA5_Soil (blocked CV) + JJA CPC vs ERA5 & Q
    def paired_from_res(r_a: dict, r_b: dict, seed: int) -> dict[str, Any]:
        ya, yb = r_a["oof_years"], r_b["oof_years"]
        common = sorted(set(ya) & set(yb))
        ia = [list(ya).index(y) for y in common]
        ib = [list(yb).index(y) for y in common]
        y_t = np.array(r_a["oof_y"], int)[ia]
        pa = np.array(r_a["oof_proba"], float)[ia]
        pb = np.array(r_b["oof_proba"], float)[ib]
        ref = np.full((len(common), 3), 1.0 / 3.0)
        return v2.paired_bootstrap_diff(np.array(common, int), y_t, pa, pb, ref, n_boot=5000, seed=seed)

    multilsm_paired = {
        "DJF_HCDN6_frz_CPC_vs_ERA5": paired_from_res(
            djf_multilsm["hcdn6_aw"]["ONI_CPC_GMSM"]["frozen_cv"],
            djf_multilsm["hcdn6_aw"]["ONI_ERA5_Soil"]["frozen_cv"],
            3501,
        ),
        "DJF_HCDN6_exp_CPC_vs_ERA5": paired_from_res(
            djf_multilsm["hcdn6_aw"]["ONI_CPC_GMSM"]["causal_expanding_cv"],
            djf_multilsm["hcdn6_aw"]["ONI_ERA5_Soil"]["causal_expanding_cv"],
            3502,
        ),
        "DJF_HCDN6_exp_Q_vs_ERA5": paired_from_res(
            djf_multilsm["hcdn6_aw"]["ONI_Q"]["causal_expanding_cv"],
            djf_multilsm["hcdn6_aw"]["ONI_ERA5_Soil"]["causal_expanding_cv"],
            3503,
        ),
        "JJA_HCDN6_det_CPC_vs_ERA5": paired_from_res(
            jja_multilsm["hcdn6_aw"]["CPC_GMSM_Soil"]["detrended_xy_cv"],
            jja_multilsm["hcdn6_aw"]["ERA5_Soil"]["detrended_xy_cv"],
            3504,
        ),
        "JJA_HCDN6_frz_CPC_vs_ERA5": paired_from_res(
            jja_multilsm["hcdn6_aw"]["CPC_GMSM_Soil"]["frozen_cv"],
            jja_multilsm["hcdn6_aw"]["ERA5_Soil"]["frozen_cv"],
            3505,
        ),
        "JJA_HCDN6_det_CPC_vs_Q": paired_from_res(
            jja_multilsm["hcdn6_aw"]["CPC_GMSM_Soil"]["detrended_xy_cv"],
            jja_multilsm["hcdn6_aw"]["Lagged_Q"]["detrended_xy_cv"],
            3506,
        ),
    }

    print(f"  Done Part A ({time.time()-t0:.1f}s)")
    print(f"  HCDN-6 DJF Prospective Frozen RPSS: ERA5={djf_multilsm['hcdn6_aw']['ONI_ERA5_Soil']['prospective_frozen']['rpss']['point']:+.3f} | "
          f"CPC_GMSM={djf_multilsm['hcdn6_aw']['ONI_CPC_GMSM']['prospective_frozen']['rpss']['point']:+.3f} | "
          f"ONI+Q={djf_multilsm['hcdn6_aw']['ONI_Q']['prospective_frozen']['rpss']['point']:+.3f}")
    print(f"  HCDN-6 JJA Detrended CV RPSS:       ERA5={jja_multilsm['hcdn6_aw']['ERA5_Soil']['detrended_xy_cv']['rpss']['point']:+.3f} | "
          f"CPC_GMSM={jja_multilsm['hcdn6_aw']['CPC_GMSM_Soil']['detrended_xy_cv']['rpss']['point']:+.3f} | "
          f"Lagged_Q={jja_multilsm['hcdn6_aw']['Lagged_Q']['detrended_xy_cv']['rpss']['point']:+.3f}")

    # =========================================================================
    # PART B: FULL 7-MODEL OPERATIONAL NOAA NMME VERIFICATION (C6, C7, C8)
    # =========================================================================
    print("\n--- PART B: 7-Model Operational NOAA NMME Multi-Model Suite ---")
    nmme_path = DATA_DIR / "nmme_tva_multimodel_members_1982_2024.csv.gz"
    mem_store = load_nmme_members(nmme_path)
    print(f"  Loaded NMME member store: {len(mem_store):,} (model, iy, im, lead) keys ({time.time()-t0:.1f}s)")

    # Helper: extract per-model seasonal member dicts for a given (init_month, leads, var, ty_offset)
    def get_all_models_seas(init_month: int, leads: tuple[int, ...], var: str, ty_off: int, models: list[str]) -> dict[str, dict[int, np.ndarray]]:
        return {m: nmme_seasonal_members(mem_store, m, init_month, leads, var, ty_off) for m in models}

    def pack_single(m: str, m_dict: dict[int, np.ndarray]) -> dict[int, list[tuple[str, np.ndarray]]]:
        return {y: [(m, arr)] for y, arr in m_dict.items()}

    def pack_mme(per_mod: dict[str, dict[int, np.ndarray]], models: list[str], min_models: int = 3) -> dict[int, list[tuple[str, np.ndarray]]]:
        yrs = sorted({y for m in models for y in per_mod.get(m, {})})
        out = {}
        for y in yrs:
            entries = [(m, per_mod[m][y]) for m in models if y in per_mod.get(m, {})]
            if len(entries) >= min_models:
                out[y] = entries
        return out

    # B1. Planetary Niño-3.4 Skill across Leads 1-4 (Nov-1 & May-1 starts)
    obs_n34_seas = {
        s: {y: oni_map[(y - 1 if s == "DJF" and False else y, s)] for y in range(1982, 2025) if (y, s) in oni_map}
        for s in ["DJF", "MAM", "JJA", "SON"]
    }
    # Careful with DJF ONI year convention in oni.ascii.txt: DJF row for year Y is Dec(Y-1)-Jan(Y)-Feb(Y)!
    # Verify: in verify_v2, oni_map[(yr, "DJF")] corresponds to target winter yr!
    obs_n34_era5 = {s: smap(era5_hydro["nino34_C"], s) for s in ["DJF", "MAM", "JJA", "SON"]}
    obs_gulf_era5 = {s: smap(era5_hydro["gulf_sst_C"], s) for s in ["DJF", "MAM", "JJA", "SON"]}

    nino34_skill: dict[str, Any] = {}
    lead_specs_n34 = [
        ("Nov_L1_DJF", 11, (1, 2, 3), 1, "DJF"),
        ("Nov_L2_MAM", 11, (4, 5, 6), 1, "MAM"),
        ("Nov_L3_JJA", 11, (7, 8, 9), 1, "JJA"),
        ("May_L1_JJA",  5, (1, 2, 3), 0, "JJA"),
        ("May_L2_SON",  5, (4, 5, 6), 0, "SON"),
        ("May_L3_DJF",  5, (7, 8, 9), 1, "DJF"),
        ("Oct_L1_DJF", 10, (2, 3, 4), 1, "DJF"),
        ("Aug_L2_DJF",  8, (4, 5, 6), 1, "DJF"),
    ]
    for tag, im, lds, ty_off, seas in lead_specs_n34:
        pm = get_all_models_seas(im, lds, "nino34", ty_off, ALL7_MODELS)
        obs_s = obs_n34_era5[seas]
        nino34_skill[tag] = {}
        for m in ALL7_MODELS:
            md = pm[m]
            yrs_c = np.array([y for y in sorted(md) if y in obs_s], int)
            if len(yrs_c) < 10:
                continue
            f_mu = np.array([float(np.mean(md[y])) for y in yrs_c])
            o_v = np.array([obs_s[y] for y in yrs_c])
            r_ci = v2.bootstrap_corr_ci(yrs_c, f_mu, o_v, n_boot=3000, seed=3601)
            bias = float(np.mean(f_mu - o_v))
            rmse = float(np.sqrt(np.mean(((f_mu - np.mean(f_mu)) - (o_v - np.mean(o_v))) ** 2)))
            nino34_skill[tag][m] = {**r_ci, "bias_C": round(bias, 3), "anom_rmse_C": round(rmse, 3)}
        # MME (Core 5 full-record + All available)
        for mme_tag, mlist in [("NMME_MME5", CORE5_MODELS), ("NMME_MME_ALL", ALL7_MODELS)]:
            yrs_c = np.array([
                y for y in range(1983, 2025)
                if y in obs_s and sum(1 for m in mlist if y in pm[m]) >= 3
            ], int)
            if len(yrs_c) < 10:
                continue
            # Per-model anomaly mean
            f_anom = []
            for y in yrs_c:
                ms = [m for m in mlist if y in pm[m]]
                vals = [float(np.mean(pm[m][y])) - float(np.mean([np.mean(pm[m][yy]) for yy in yrs_c if yy in pm[m]])) for m in ms]
                f_anom.append(float(np.mean(vals)))
            f_anom = np.array(f_anom)
            o_v = np.array([obs_s[y] - np.mean([obs_s[yy] for yy in yrs_c]) for y in yrs_c])
            r_ci = v2.bootstrap_corr_ci(yrs_c, f_anom, o_v, n_boot=3000, seed=3605)
            rmse = float(np.sqrt(np.mean((f_anom - o_v) ** 2)))
            nino34_skill[tag][mme_tag] = {**r_ci, "anom_rmse_C": round(rmse, 3)}

    # B2. Direct Basin P, T2m, and Coupled Runoff Verification across ALL 7 Models + MMEs
    obs_hcdn6_djf = smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")
    obs_all8_djf = smap(usgs["r_all8_avail_aw_mm_day"], "DJF")
    obs_3g_djf = smap(usgs["r_3gauge_avail_aw_mm_day"], "DJF")
    obs_east_djf = smap(usgs["r_east_aw_mm_day"], "DJF")
    obs_cw_djf = smap(usgs["r_central_west_aw_mm_day"], "DJF")
    obs_hcdn6_jja = smap(usgs["r_hcdn6_avail_aw_mm_day"], "JJA")
    obs_hcdn6_mam = smap(usgs["r_hcdn6_avail_aw_mm_day"], "MAM")

    # (case_id, init_month, leads, ty_off, nmme_var, obs_target_name, obs_map, models_list, detrend_xy)
    nmme_eval_specs = [
        # Winter DJF Precipitation (Oct-1, Nov-1, Aug-1, May-1)
        ("Oct_L1_DJF_P_Daymet", 10, (2, 3, 4), 1, "prec", "Daymet_DJF_P", obs_djf_p_day, ALL7_MODELS, False),
        ("Oct_L1_DJF_P_ERA5",   10, (2, 3, 4), 1, "prec", "ERA5_DJF_P",   obs_djf_p_era5, ALL7_MODELS, False),
        ("Nov_L1_DJF_P_Daymet", 11, (1, 2, 3), 1, "prec", "Daymet_DJF_P", obs_djf_p_day, ALL7_MODELS, False),
        ("Nov_L1_DJF_P_ERA5",   11, (1, 2, 3), 1, "prec", "ERA5_DJF_P",   obs_djf_p_era5, ALL7_MODELS, False),
        ("Aug_L2_DJF_P_Daymet",  8, (4, 5, 6), 1, "prec", "Daymet_DJF_P", obs_djf_p_day, ALL7_MODELS, False),
        ("May_L3_DJF_P_Daymet",  5, (7, 8, 9), 1, "prec", "Daymet_DJF_P", obs_djf_p_day, ALL7_MODELS, False),
        ("May_L3_DJF_P_ERA5",    5, (7, 8, 9), 1, "prec", "ERA5_DJF_P",   obs_djf_p_era5, ALL7_MODELS, False),
        # Spring & Summer P
        ("Nov_L2_MAM_P_Daymet", 11, (4, 5, 6), 1, "prec", "Daymet_MAM_P", obs_mam_p_day, ALL7_MODELS, False),
        ("Feb_L1_MAM_P_Daymet",  2, (1, 2, 3), 0, "prec", "Daymet_MAM_P", obs_mam_p_day, ALL7_MODELS, False),
        ("May_L1_JJA_P_Daymet",  5, (1, 2, 3), 0, "prec", "Daymet_JJA_P", obs_jja_p_day, ALL7_MODELS, False),
        ("Aug_L1_SON_P_ERA5",    8, (1, 2, 3), 0, "prec", "ERA5_SON_P",   obs_son_p_era5, ALL7_MODELS, False),
        # Temperature T2m (Frozen & Detrended!)
        ("Nov_L1_DJF_T_ERA5_frz", 11, (1, 2, 3), 1, "tref", "ERA5_DJF_T", obs_djf_t_era5, ALL7_MODELS, False),
        ("Nov_L1_DJF_T_ERA5_det", 11, (1, 2, 3), 1, "tref", "ERA5_DJF_T", obs_djf_t_era5, ALL7_MODELS, True),
        ("Nov_L1_DJF_T_Day_frz",  11, (1, 2, 3), 1, "tref", "Daymet_DJF_T", obs_djf_t_day, ALL7_MODELS, False),
        ("May_L1_JJA_T_ERA5_frz",  5, (1, 2, 3), 0, "tref", "ERA5_JJA_T", obs_jja_t_era5, ALL7_MODELS, False),
        ("May_L1_JJA_T_ERA5_det",  5, (1, 2, 3), 0, "tref", "ERA5_JJA_T", obs_jja_t_era5, ALL7_MODELS, True),
        ("Feb_L1_MAM_T_ERA5_frz",  2, (1, 2, 3), 0, "tref", "ERA5_MAM_T", obs_mam_t_era5, ALL7_MODELS, False),
        ("Aug_L1_SON_T_ERA5_frz",  8, (1, 2, 3), 0, "tref", "ERA5_SON_T", obs_son_t_era5, ALL7_MODELS, False),
        # Direct Coupled NMME Runoff -> USGS HCDN-6 AW, All-8 AW, 3-Gauge AW, ERA5, CPC!
        ("Nov_L1_DJF_RO_HCDN6_frz", 11, (1, 2, 3), 1, "runoff", "USGS_HCDN6_DJF", obs_hcdn6_djf, HYDRO3_MODELS, False),
        ("Nov_L1_DJF_RO_HCDN6_det", 11, (1, 2, 3), 1, "runoff", "USGS_HCDN6_DJF", obs_hcdn6_djf, HYDRO3_MODELS, True),
        ("Nov_L1_DJF_RO_All8_det",  11, (1, 2, 3), 1, "runoff", "USGS_All8_DJF",  obs_all8_djf, HYDRO3_MODELS, True),
        ("Nov_L1_DJF_RO_3G_det",    11, (1, 2, 3), 1, "runoff", "USGS_3G_DJF",    obs_3g_djf, HYDRO3_MODELS, True),
        ("Nov_L1_DJF_RO_East_det",  11, (1, 2, 3), 1, "runoff", "USGS_East_DJF",  obs_east_djf, HYDRO3_MODELS, True),
        ("Nov_L1_DJF_RO_CW_det",    11, (1, 2, 3), 1, "runoff", "USGS_CW_DJF",    obs_cw_djf, HYDRO3_MODELS, True),
        ("Nov_L1_DJF_RO_CPC_det",   11, (1, 2, 3), 1, "runoff", "CPC_Div_DJF_RO", obs_djf_cpc_ro, HYDRO3_MODELS, True),
        ("Nov_L1_DJF_RO_ERA5_det",  11, (1, 2, 3), 1, "runoff", "ERA5_DJF_RO",    obs_djf_era5_ro, HYDRO3_MODELS, True),
        # Also test NMME Precip -> USGS HCDN-6 DJF Q (operational precipitation-to-flow EMOS!)
        ("Nov_L1_DJF_P2Q_HCDN6_frz", 11, (1, 2, 3), 1, "prec", "USGS_HCDN6_DJF", obs_hcdn6_djf, ALL7_MODELS, False),
        ("Nov_L1_DJF_P2Q_HCDN6_det", 11, (1, 2, 3), 1, "prec", "USGS_HCDN6_DJF", obs_hcdn6_djf, ALL7_MODELS, True),
        ("May_L3_DJF_P2Q_HCDN6_frz",  5, (7, 8, 9), 1, "prec", "USGS_HCDN6_DJF", obs_hcdn6_djf, ALL7_MODELS, False),
        ("May_L3_DJF_P2Q_HCDN6_det",  5, (7, 8, 9), 1, "prec", "USGS_HCDN6_DJF", obs_hcdn6_djf, ALL7_MODELS, True),
        # Direct Coupled NMME Runoff May-1 Lead-3 (9-month early winter watch! CCSM4 + CESM1)
        ("May_L3_DJF_RO_HCDN6_frz",   5, (7, 8, 9), 1, "runoff", "USGS_HCDN6_DJF", obs_hcdn6_djf, SOIL2_MODELS, False),
        ("May_L3_DJF_RO_HCDN6_det",   5, (7, 8, 9), 1, "runoff", "USGS_HCDN6_DJF", obs_hcdn6_djf, SOIL2_MODELS, True),
        ("Aug_L2_DJF_RO_HCDN6_det",   8, (4, 5, 6), 1, "runoff", "USGS_HCDN6_DJF", obs_hcdn6_djf, HYDRO3_MODELS, True),
        # Direct Coupled NMME Runoff Summer JJA & Spring MAM
        ("May_L1_JJA_RO_HCDN6_det",   5, (1, 2, 3), 0, "runoff", "USGS_HCDN6_JJA", obs_hcdn6_jja, HYDRO3_MODELS, True),
        ("Feb_L1_MAM_RO_HCDN6_det",   2, (1, 2, 3), 0, "runoff", "USGS_HCDN6_MAM", obs_hcdn6_mam, HYDRO3_MODELS, True),
    ]

    nmme_results: dict[str, Any] = {}
    nmme_oof_cache: dict[tuple[str, str], dict[str, Any]] = {}
    seed_cur = 4000
    yrs_full = np.arange(1983, 2025, dtype=np.int64)

    for cid, im, lds, ty_off, nvar, tlabel, omap, mlist, det_xy in nmme_eval_specs:
        pm = get_all_models_seas(im, lds, nvar, ty_off, mlist)
        nmme_results[cid] = {"meta": {"init_month": im, "leads": list(lds), "var": nvar, "target": tlabel, "detrend_xy": det_xy}}
        for m in mlist:
            if len(pm[m]) < 15:
                continue
            r = eval_dynamical_blocked_cv(yrs_full, pack_single(m, pm[m]), omap, detrend_xy=det_xy, n_boot=4000, seed=seed_cur)
            seed_cur += 17
            nmme_results[cid][m] = strip_private(r)
            nmme_oof_cache[(cid, m)] = r

        # Multi-model ensembles
        if nvar == "runoff":
            mme_groups = [("NMME_Hydro3", HYDRO3_MODELS, 2)] if len(mlist) >= 3 else [("NMME_Hydro2", SOIL2_MODELS, 2)]
        else:
            mme_groups = [("NMME_MME5", CORE5_MODELS, 3), ("NMME_MME_ALL", ALL7_MODELS, 3)]
        for gname, glist, min_m in mme_groups:
            packed = pack_mme(pm, glist, min_models=min_m)
            if len(packed) < 15:
                continue
            r = eval_dynamical_blocked_cv(yrs_full, packed, omap, detrend_xy=det_xy, n_boot=4000, seed=seed_cur)
            seed_cur += 17
            nmme_results[cid][gname] = strip_private(r)
            nmme_oof_cache[(cid, gname)] = r

    # Apply BH-FDR across primary NMME-MME verification families
    fdr_keys_mme = [
        ("Oct_L1_DJF_P_Daymet", "NMME_MME_ALL"), ("Nov_L1_DJF_P_Daymet", "NMME_MME_ALL"),
        ("Aug_L2_DJF_P_Daymet", "NMME_MME_ALL"), ("May_L3_DJF_P_Daymet", "NMME_MME_ALL"),
        ("Nov_L2_MAM_P_Daymet", "NMME_MME_ALL"), ("Feb_L1_MAM_P_Daymet", "NMME_MME_ALL"),
        ("May_L1_JJA_P_Daymet", "NMME_MME_ALL"), ("Aug_L1_SON_P_ERA5", "NMME_MME_ALL"),
        ("Nov_L1_DJF_T_ERA5_frz", "NMME_MME_ALL"), ("Nov_L1_DJF_T_ERA5_det", "NMME_MME_ALL"),
        ("May_L1_JJA_T_ERA5_frz", "NMME_MME_ALL"), ("May_L1_JJA_T_ERA5_det", "NMME_MME_ALL"),
        ("Feb_L1_MAM_T_ERA5_frz", "NMME_MME_ALL"), ("Aug_L1_SON_T_ERA5_frz", "NMME_MME_ALL"),
        ("Nov_L1_DJF_RO_HCDN6_det", "NMME_Hydro3"), ("Nov_L1_DJF_RO_HCDN6_frz", "NMME_Hydro3"),
        ("Nov_L1_DJF_P2Q_HCDN6_det", "NMME_MME_ALL"), ("May_L3_DJF_P2Q_HCDN6_det", "NMME_MME_ALL"),
        ("May_L3_DJF_RO_HCDN6_det", "NMME_Hydro2"), ("May_L1_JJA_RO_HCDN6_det", "NMME_Hydro3"),
    ]
    pvals_mme = [nmme_results[k][g]["emos_mi"]["rpss"]["p_one_sided"] for k, g in fdr_keys_mme if k in nmme_results and g in nmme_results[k]]
    qvals_mme = v2.bh_fdr(pvals_mme)
    nmme_mme_fdr = {}
    qi = 0
    for k, g in fdr_keys_mme:
        if k in nmme_results and g in nmme_results[k]:
            nmme_mme_fdr[f"{k}__{g}"] = {
                "rpss": nmme_results[k][g]["emos_mi"]["rpss"]["point"],
                "ci": [nmme_results[k][g]["emos_mi"]["rpss"]["ci_lo"], nmme_results[k][g]["emos_mi"]["rpss"]["ci_hi"]],
                "p_one_sided": pvals_mme[qi],
                "q_bh_fdr": round(qvals_mme[qi], 4),
                "survives_05": bool(qvals_mme[qi] < 0.05),
            }
            qi += 1

    print(f"  Done Part B2 ({time.time()-t0:.1f}s)")
    for k, info in nmme_mme_fdr.items():
        if any(tag in k for tag in ["Oct_L1_DJF_P", "Nov_L1_DJF_P_", "May_L3_DJF_P_", "Nov_L1_DJF_RO_HCDN6", "May_L3_DJF_RO_HCDN6", "May_L3_DJF_P2Q", "Nov_L1_DJF_P2Q", "May_L1_JJA_T_ERA5_frz", "May_L1_JJA_RO"]):
            print(f"    {k:40s}: RPSS={info['rpss']:+.3f} {info['ci']} q={info['q_bh_fdr']:.4f}")

    # B3. CFSv2 Pathology Diagnosis vs Multi-Model NMME Cure (C7)
    cfs_diag = {}
    pm_oct_p = get_all_models_seas(10, (2, 3, 4), "prec", 1, ALL7_MODELS)
    pm_oct_n34 = get_all_models_seas(10, (2, 3, 4), "nino34", 1, ALL7_MODELS)
    for m in ALL7_MODELS:
        yrs_c = np.array([y for y in range(1983, 2024) if y in pm_oct_p[m] and y in pm_oct_n34[m] and y in obs_djf_p_day], int)
        if len(yrs_c) < 15:
            continue
        fp = np.array([float(np.mean(pm_oct_p[m][y])) for y in yrs_c])
        fn34 = np.array([float(np.mean(pm_oct_n34[m][y])) for y in yrs_c])
        op = np.array([obs_djf_p_day[y] for y in yrs_c])
        on34 = np.array([obs_n34_era5["DJF"][y] for y in yrs_c])
        # Era split pre-2011 vs post-2011
        m_pre = yrs_c <= 2011
        m_post = yrs_c >= 2012
        cfs_diag[m] = {
            "n": int(len(yrs_c)),
            "r_internal_N34_P": round(float(np.corrcoef(fn34, fp)[0, 1]), 4),
            "r_obs_N34_fcst_P": round(float(np.corrcoef(on34, fp)[0, 1]), 4),
            "r_fcst_P_obs_P": round(float(np.corrcoef(fp, op)[0, 1]), 4),
            "r_pre2011": round(float(np.corrcoef(fp[m_pre], op[m_pre])[0, 1]), 4) if int(np.sum(m_pre)) >= 5 else None,
            "r_post2012": round(float(np.corrcoef(fp[m_post], op[m_post])[0, 1]), 4) if int(np.sum(m_post)) >= 5 else None,
            "mean_shift_post_minus_pre": round(float(np.mean(fp[m_post]) - np.mean(fp[m_pre])), 4) if int(np.sum(m_pre)) >= 5 and int(np.sum(m_post)) >= 5 else None,
        }

    # B4. Strictly Common-Period, Issue-Date-Matched Head-to-Head Tests (C7)
    print("\n--- PART B4: Strictly Common-Period, Issue-Date-Matched Head-to-Head ---")
    def matched_stat_eval(yrs_arr: np.ndarray, x_maps: list[dict[int, float]], y_map: dict[int, float], det_xy: bool, seed: int) -> dict[str, Any]:
        y_v = np.array([y_map[int(y)] for y in yrs_arr], float)
        X_m = np.column_stack([[xm[int(y)] for y in yrs_arr] for xm in x_maps]).astype(float)
        return v2.evaluate_blocked_cv_v2(yrs_arr, X_m, y_v, regime="detrended_xy" if det_xy else "frozen", n_boot=5000, include_rev=True)

    def paired_stat_vs_dyn(stat_r: dict, dyn_r: dict, seed: int) -> dict[str, Any]:
        ys = np.array(stat_r["oof_years"], int)
        yd = dyn_r["_oof_years"]
        common = sorted(set(ys) & set(yd))
        is_ = [list(ys).index(y) for y in common]
        id_ = [list(yd).index(y) for y in common]
        ref = np.full((len(common), 3), 1.0 / 3.0)
        return v2.paired_bootstrap_diff(
            np.array(common, int),
            np.array(stat_r["oof_y"], int)[is_],
            dyn_r["_oof_proba_mi"][id_],
            np.array(stat_r["oof_proba"], float)[is_],
            ref,
            n_boot=5000,
            seed=seed,
        )

    # Common 1983-2023 (N=41) for Oct-1, Nov-1, May-1!
    yrs_41 = np.arange(1983, 2024, dtype=np.int64)
    hcdn6_son_q = {y: smap(usgs["r_hcdn6_avail_aw_mm_day"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    hcdn6_aso_q = {y: wmap(usgs["r_hcdn6_avail_aw_mm_day"], (8, 9, 10)).get(y - 1, np.nan) for y in range(1983, 2025)}
    hcdn6_fma_q = {y: wmap(usgs["r_hcdn6_avail_aw_mm_day"], (2, 3, 4)).get(y - 1, np.nan) for y in range(1983, 2025)}
    hcdn6_fma_q_jja = wmap(usgs["r_hcdn6_avail_aw_mm_day"], (2, 3, 4))

    # Build strictly matched 1983-2023 evaluations
    stat_oct_jas_p = matched_stat_eval(yrs_41, [jas_oni], obs_djf_p_day, False, 5001)
    stat_nov_aso_p = matched_stat_eval(yrs_41, [aso_oni], obs_djf_p_day, False, 5002)
    stat_dec_son_p = matched_stat_eval(yrs_41, [son_oni], obs_djf_p_day, False, 5003)
    stat_may_fma_p = matched_stat_eval(yrs_41, [fma_oni], obs_djf_p_day, False, 5004)

    stat_nov_aso_q_oniq = matched_stat_eval(yrs_41, [aso_oni, hcdn6_aso_q], obs_hcdn6_djf, True, 5010)
    stat_nov_aso_q_cpc = matched_stat_eval(yrs_41, [aso_oni, aso_cpc_gmsm], obs_hcdn6_djf, True, 5011)
    stat_nov_aso_q_era5 = matched_stat_eval(yrs_41, [aso_oni, aso_era5_soil], obs_hcdn6_djf, True, 5012)
    stat_may_fma_q_oniq = matched_stat_eval(yrs_41, [fma_oni, hcdn6_fma_q], obs_hcdn6_djf, True, 5013)
    stat_may_fma_q_cpc = matched_stat_eval(yrs_41, [fma_oni, fma_cpc_gmsm_djf], obs_hcdn6_djf, True, 5014)
    stat_may_fma_q_era5 = matched_stat_eval(yrs_41, [fma_oni, fma_era5_soil_djf], obs_hcdn6_djf, True, 5015)

    # May-1 Summer JJA matched (1983-2023)
    stat_may_jja_q_cpc = matched_stat_eval(yrs_41, [fma_cpc_gmsm_jja], obs_hcdn6_jja, True, 5016)
    stat_may_jja_q_q = matched_stat_eval(yrs_41, [hcdn6_fma_q_jja], obs_hcdn6_jja, True, 5017)

    # Matched dynamical runs on exact yrs_41
    dyn_oct_cfsv2_p = eval_dynamical_blocked_cv(yrs_41, pack_single("NCEP-CFSv2", pm_oct_p["NCEP-CFSv2"]), obs_djf_p_day, detrend_xy=False, n_boot=5000, seed=5020)
    dyn_oct_mme_p = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_oct_p, ALL7_MODELS, 3), obs_djf_p_day, detrend_xy=False, n_boot=5000, seed=5021)

    pm_nov_p = get_all_models_seas(11, (1, 2, 3), "prec", 1, ALL7_MODELS)
    pm_may_p = get_all_models_seas(5, (7, 8, 9), "prec", 1, ALL7_MODELS)
    pm_nov_ro = get_all_models_seas(11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS)
    pm_may_ro = get_all_models_seas(5, (7, 8, 9), "runoff", 1, SOIL2_MODELS)
    pm_may_jja_ro = get_all_models_seas(5, (1, 2, 3), "runoff", 0, HYDRO3_MODELS)

    dyn_nov_mme_p = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_nov_p, ALL7_MODELS, 3), obs_djf_p_day, detrend_xy=False, n_boot=5000, seed=5022)
    dyn_may_mme_p = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_may_p, ALL7_MODELS, 3), obs_djf_p_day, detrend_xy=False, n_boot=5000, seed=5023)
    dyn_nov_hydro3_q = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_nov_ro, HYDRO3_MODELS, 2), obs_hcdn6_djf, detrend_xy=True, n_boot=5000, seed=5024)
    dyn_nov_mme_p2q = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_nov_p, ALL7_MODELS, 3), obs_hcdn6_djf, detrend_xy=True, n_boot=5000, seed=5025)
    dyn_may_hydro2_q = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_may_ro, SOIL2_MODELS, 2), obs_hcdn6_djf, detrend_xy=True, n_boot=5000, seed=5026)
    dyn_may_mme_p2q = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_may_p, ALL7_MODELS, 3), obs_hcdn6_djf, detrend_xy=True, n_boot=5000, seed=5027)
    dyn_may_jja_hydro3_q = eval_dynamical_blocked_cv(yrs_41, pack_mme(pm_may_jja_ro, HYDRO3_MODELS, 2), obs_hcdn6_jja, detrend_xy=True, n_boot=5000, seed=5028)

    matched_h2h = {
        "common_period": "1983-2023 (N=41)",
        "DJF_P_Daymet": {
            "Oct1_JAS_ONI": v2.strip_oof(stat_oct_jas_p),
            "Oct1_CFSv2_EMOS": strip_private(dyn_oct_cfsv2_p),
            "Oct1_NMME_MME_EMOS": strip_private(dyn_oct_mme_p),
            "Nov1_ASO_ONI": v2.strip_oof(stat_nov_aso_p),
            "Nov1_NMME_MME_EMOS": strip_private(dyn_nov_mme_p),
            "Dec1_SON_ONI": v2.strip_oof(stat_dec_son_p),
            "May1_FMA_ONI": v2.strip_oof(stat_may_fma_p),
            "May1_NMME_MME_EMOS": strip_private(dyn_may_mme_p),
            "paired_Oct1_MME_minus_CFSv2": v2.paired_bootstrap_diff(yrs_41, dyn_oct_mme_p["_oof_y_true"], dyn_oct_mme_p["_oof_proba_mi"], dyn_oct_cfsv2_p["_oof_proba_mi"], np.full((len(yrs_41), 3), 1.0 / 3.0), n_boot=5000, seed=5040),
            "paired_Oct1_MME_minus_JAS_ONI": paired_stat_vs_dyn(stat_oct_jas_p, dyn_oct_mme_p, 5041),
            "paired_Nov1_MME_minus_ASO_ONI": paired_stat_vs_dyn(stat_nov_aso_p, dyn_nov_mme_p, 5042),
            "paired_May1_MME_minus_FMA_ONI": paired_stat_vs_dyn(stat_may_fma_p, dyn_may_mme_p, 5043),
        },
        "DJF_Q_HCDN6_det": {
            "Nov1_ASO_ONI_Q": v2.strip_oof(stat_nov_aso_q_oniq),
            "Nov1_ASO_ONI_CPC_Soil": v2.strip_oof(stat_nov_aso_q_cpc),
            "Nov1_ASO_ONI_ERA5_Soil": v2.strip_oof(stat_nov_aso_q_era5),
            "Nov1_NMME_Hydro3_RO": strip_private(dyn_nov_hydro3_q),
            "Nov1_NMME_MME_P2Q": strip_private(dyn_nov_mme_p2q),
            "May1_FMA_ONI_Q": v2.strip_oof(stat_may_fma_q_oniq),
            "May1_FMA_ONI_CPC_Soil": v2.strip_oof(stat_may_fma_q_cpc),
            "May1_FMA_ONI_ERA5_Soil": v2.strip_oof(stat_may_fma_q_era5),
            "May1_NMME_Hydro2_RO": strip_private(dyn_may_hydro2_q),
            "May1_NMME_MME_P2Q": strip_private(dyn_may_mme_p2q),
            "paired_May1_P2Q_minus_FMA_ONIQ": paired_stat_vs_dyn(stat_may_fma_q_oniq, dyn_may_mme_p2q, 5044),
            "paired_May1_P2Q_minus_FMA_CPC": paired_stat_vs_dyn(stat_may_fma_q_cpc, dyn_may_mme_p2q, 5045),
            "paired_May1_RO_minus_FMA_ONIQ": paired_stat_vs_dyn(stat_may_fma_q_oniq, dyn_may_hydro2_q, 5046),
            "paired_Nov1_P2Q_minus_ASO_CPC": paired_stat_vs_dyn(stat_nov_aso_q_cpc, dyn_nov_mme_p2q, 5047),
            "paired_Nov1_RO_minus_ASO_ONIQ": paired_stat_vs_dyn(stat_nov_aso_q_oniq, dyn_nov_hydro3_q, 5048),
        },
        "JJA_Q_HCDN6_det": {
            "May1_FMA_CPC_Soil": v2.strip_oof(stat_may_jja_q_cpc),
            "May1_FMA_Q": v2.strip_oof(stat_may_jja_q_q),
            "May1_NMME_Hydro3_RO": strip_private(dyn_may_jja_hydro3_q),
        },
    }
    print(f"  Matched 1983-2023 DJF P: Oct-1 CFSv2={dyn_oct_cfsv2_p['emos_mi']['rpss']['point']:+.3f} -> Oct-1 NMME-MME={dyn_oct_mme_p['emos_mi']['rpss']['point']:+.3f} | "
          f"Nov-1 NMME-MME={dyn_nov_mme_p['emos_mi']['rpss']['point']:+.3f} | May-1 NMME-MME={dyn_may_mme_p['emos_mi']['rpss']['point']:+.3f}")
    print(f"  Matched 1983-2023 DJF Q (HCDN6): May-1 FMA ONI+Q={stat_may_fma_q_oniq['rpss']['point']:+.3f} | "
          f"May-1 NMME-P2Q={dyn_may_mme_p2q['emos_mi']['rpss']['point']:+.3f} (p={matched_h2h['DJF_Q_HCDN6_det']['paired_May1_P2Q_minus_FMA_ONIQ']['p_two_sided']:.4f}) | "
          f"May-1 NMME-RO={dyn_may_hydro2_q['emos_mi']['rpss']['point']:+.3f} | "
          f"Nov-1 NMME-P2Q={dyn_nov_mme_p2q['emos_mi']['rpss']['point']:+.3f} | Nov-1 NMME-RO={dyn_nov_hydro3_q['emos_mi']['rpss']['point']:+.3f}")

    # B5. Physical Mechanism Attribution (C8): Land-Init Partial-r + Gulf SST + Single-Member SNR/RPC
    print("\n--- PART B5: Physical Mechanism Attribution (C8 on Published NMME) ---")
    mech_audit: dict[str, Any] = {"ERA5_obs": {}}
    # Observed ERA5 DJF coupling
    yrs_obs = np.array([y for y in range(1983, 2025) if y in obs_n34_era5["DJF"] and y in obs_gulf_era5["DJF"] and y in obs_djf_p_era5], int)
    o_n34 = np.array([obs_n34_era5["DJF"][y] for y in yrs_obs])
    o_gulf = np.array([obs_gulf_era5["DJF"][y] for y in yrs_obs])
    o_p = np.array([obs_djf_p_era5[y] for y in yrs_obs])
    o_r = np.array([obs_djf_era5_ro[y] for y in yrs_obs])
    o_q = np.array([obs_hcdn6_djf[y] for y in yrs_obs])
    mech_audit["ERA5_obs"] = {
        "n": int(len(yrs_obs)),
        "r_N34_P": round(float(np.corrcoef(o_n34, o_p)[0, 1]), 4),
        "slope_N34_P": round(float(np.cov(o_n34, o_p, ddof=1)[0, 1] / np.var(o_n34, ddof=1)), 4),
        "r_N34_RO": round(float(np.corrcoef(o_n34, o_r)[0, 1]), 4),
        "slope_N34_RO": round(float(np.cov(o_n34, o_r, ddof=1)[0, 1] / np.var(o_n34, ddof=1)), 4),
        "r_N34_HCDN6": round(float(np.corrcoef(o_n34, o_q)[0, 1]), 4),
        "r_N34_Gulf": round(float(np.corrcoef(o_n34, o_gulf)[0, 1]), 4),
        "r_Gulf_P": round(float(np.corrcoef(o_gulf, o_p)[0, 1]), 4),
    }

    for lead_tag, im, lds, init_lead in [("Nov_L1_DJF", 11, (1, 2, 3), (0,)), ("May_L3_DJF", 5, (7, 8, 9), (0,))]:
        mech_audit[lead_tag] = {}
        pm_p = get_all_models_seas(im, lds, "prec", 1, ALL7_MODELS)
        pm_n34 = get_all_models_seas(im, lds, "nino34", 1, ALL7_MODELS)
        pm_gulf = get_all_models_seas(im, lds, "gulf_sst", 1, ALL7_MODELS)
        pm_ro = get_all_models_seas(im, lds, "runoff", 1, HYDRO3_MODELS)
        pm_sw0 = get_all_models_seas(im, init_lead, "soilw", 1, SOIL2_MODELS)

        for m in ALL7_MODELS:
            yrs_m = np.array([y for y in range(1983, 2025) if y in pm_p[m] and y in pm_n34[m] and y in pm_gulf[m]], int)
            if len(yrs_m) < 15:
                continue
            em_n34 = np.array([float(np.mean(pm_n34[m][y])) for y in yrs_m])
            em_gulf = np.array([float(np.mean(pm_gulf[m][y])) for y in yrs_m])
            em_p = np.array([float(np.mean(pm_p[m][y])) for y in yrs_m])

            # Single-member internal r(N34, P) & slope
            rng_m = np.random.default_rng(5200 + im)
            sm_r_p, sm_sl_p = [], []
            for _ in range(150):
                # Pair member k with member k!
                xs, ys = [], []
                for y in yrs_m:
                    kmax = min(len(pm_n34[m][y]), len(pm_p[m][y]))
                    k = int(rng_m.integers(0, kmax))
                    xs.append(pm_n34[m][y][k])
                    ys.append(pm_p[m][y][k])
                xs, ys = np.array(xs), np.array(ys)
                sm_r_p.append(float(np.corrcoef(xs, ys)[0, 1]))
                sm_sl_p.append(float(np.cov(xs, ys, ddof=1)[0, 1] / np.var(xs, ddof=1)))

            info: dict[str, Any] = {
                "n": int(len(yrs_m)),
                "r_ensmean_N34_P": round(float(np.corrcoef(em_n34, em_p)[0, 1]), 4),
                "r_single_mem_N34_P": round(float(np.mean(sm_r_p)), 4),
                "slope_N34_P": round(float(np.mean(sm_sl_p)), 4),
                "r_ensmean_N34_Gulf": round(float(np.corrcoef(em_n34, em_gulf)[0, 1]), 4),
                "r_ensmean_Gulf_P": round(float(np.corrcoef(em_gulf, em_p)[0, 1]), 4),
            }

            if m in pm_ro and len(pm_ro[m]) >= 15:
                yrs_r = np.array([y for y in yrs_m if y in pm_ro[m]], int)
                em_ro = np.array([float(np.mean(pm_ro[m][y])) for y in yrs_r])
                em_n34_r = np.array([float(np.mean(pm_n34[m][y])) for y in yrs_r])
                em_p_r = np.array([float(np.mean(pm_p[m][y])) for y in yrs_r])
                info["r_ensmean_N34_RO"] = round(float(np.corrcoef(em_n34_r, em_ro)[0, 1]), 4)
                info["partial_r_N34_RO_given_P"] = v2.partial_corr_ci(yrs_r, em_n34_r, em_ro, em_p_r, n_boot=3000, seed=5301)

                if m in pm_sw0 and len(pm_sw0[m]) >= 15:
                    yrs_s = np.array([y for y in yrs_r if y in pm_sw0[m]], int)
                    em_sw0 = np.array([float(np.mean(pm_sw0[m][y])) for y in yrs_s])
                    em_ro_s = np.array([float(np.mean(pm_ro[m][y])) for y in yrs_s])
                    em_n34_s = np.array([float(np.mean(pm_n34[m][y])) for y in yrs_s])
                    info["r_sw0_N34"] = round(float(np.corrcoef(em_sw0, em_n34_s)[0, 1]), 4)
                    info["r_sw0_RO"] = round(float(np.corrcoef(em_sw0, em_ro_s)[0, 1]), 4)
                    info["partial_r_N34_RO_given_sw0"] = v2.partial_corr_ci(yrs_s, em_n34_s, em_ro_s, em_sw0, n_boot=4000, seed=5302)
            mech_audit[lead_tag][m] = info
            if m in ("COLA-CCSM4", "COLA-CESM1", "NCEP-CFSv2", "GFDL-SPEAR"):
                p_sw = info.get("partial_r_N34_RO_given_sw0", {}).get("r", None)
                print(f"  {lead_tag} {m:12s}: r(N34,P)={info['r_ensmean_N34_P']:+.3f} (sm={info['r_single_mem_N34_P']:+.3f}) | "
                      f"r(N34,Gulf)={info['r_ensmean_N34_Gulf']:+.3f} | r(N34,RO)={info.get('r_ensmean_N34_RO', float('nan')):+.3f} | "
                      f"partial_r|sw0={p_sw}")

    # =========================================================================
    # PART C: LIVE PROSPECTIVE 2009-2023 MULTI-SYSTEM WINTER SHOOTOUT (C2)
    # =========================================================================
    print("\n--- PART C: Live Prospective 2009-2023 Winter Shootout (Statistical + Multi-LSM + NMME) ---")
    def eval_nmme_prospective(
        mem_rows_by_year: dict[int, list[tuple[str, np.ndarray]]],
        y_map: dict[int, float],
        *,
        norm_mode: str = "frozen",  # frozen (1983-2007) or rolling25
        seed: int = 5600,
    ) -> dict[str, Any]:
        yrs_te = np.arange(2009, 2024, dtype=np.int64)
        p_out = np.zeros((len(yrs_te), 3), float)
        y_lab = np.zeros(len(yrs_te), int)
        for ti, yt in enumerate(yrs_te):
            if norm_mode == "frozen":
                tr_yrs = np.array([y for y in range(1983, 2008) if y in mem_rows_by_year and y in y_map], int)
            else:
                tr_yrs = np.array([y for y in range(int(yt) - 26, int(yt) - 1) if y in mem_rows_by_year and y in y_map], int)
            y_tr_raw = np.array([y_map[int(y)] for y in tr_yrs], float)
            mu_y = float(np.mean(y_tr_raw))
            y_tr_a = y_tr_raw - mu_y
            y_te_a = float(y_map[int(yt)]) - mu_y
            q1, q2 = np.percentile(y_tr_a, [100.0 / 3.0, 200.0 / 3.0])
            y_lab[ti] = 0 if y_te_a < q1 else (2 if y_te_a > q2 else 1)

            # Debias each model on tr_yrs
            mids = sorted({mid for y in tr_yrs for mid, _ in mem_rows_by_year[int(y)]})
            mbias = {}
            for mid in mids:
                vs = [float(np.mean(arr)) for y in tr_yrs for m_id, arr in mem_rows_by_year[int(y)] if m_id == mid]
                if vs:
                    mbias[mid] = float(np.mean(vs))

            def _agg(yl: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
                fm, mc, sv = [], [], []
                for y in yl:
                    pms, pooled = [], []
                    for mid, arr in mem_rows_by_year[int(y)]:
                        if mid in mbias:
                            a = arr - mbias[mid]
                            pms.append(float(np.mean(a)))
                            pooled.append(a)
                    pa = np.concatenate(pooled)
                    fm.append(float(np.mean(pms)))
                    mc.append(float(len(pa)))
                    sv.append(max(float(np.var(pa, ddof=1)), 1e-8))
                return np.array(fm), np.array(mc), np.array(sv)

            f_tr, M_tr, S2_tr = _agg(tr_yrs)
            f_te, M_te, S2_te = _agg(np.array([yt]))
            p_out[ti] = v2.fit_predict_nq_emos(
                tr_yrs, f_tr, y_tr_a, f_te,
                non_negative=True, M_tr=M_tr, M_te=M_te, S2_tr=S2_tr, S2_te=S2_te,
            )[0]
        return v2.bootstrap_skill_ci(yrs_te, y_lab, p_out, np.full((len(yrs_te), 3), 1.0 / 3.0), n_boot=5000, seed=seed)

    prospective_shootout = {}
    for gkey, gmap in [("hcdn6_aw", obs_hcdn6_djf), ("all8_aw", obs_all8_djf), ("3gauge_aw", obs_3g_djf), ("clinch_03528000", smap(usgs["r_03528000_mm_day"], "DJF"))]:
        prospective_shootout[gkey] = {
            "ONI_ERA5_Soil_frozen": djf_multilsm[gkey]["ONI_ERA5_Soil"]["prospective_frozen"]["rpss"],
            "ONI_ERA5_Soil_roll25": djf_multilsm[gkey]["ONI_ERA5_Soil"]["prospective_rolling25"]["rpss"],
            "ONI_CPC_GMSM_frozen": djf_multilsm[gkey]["ONI_CPC_GMSM"]["prospective_frozen"]["rpss"],
            "ONI_CPC_GMSM_roll25": djf_multilsm[gkey]["ONI_CPC_GMSM"]["prospective_rolling25"]["rpss"],
            "ONI_Q_frozen": djf_multilsm[gkey]["ONI_Q"]["prospective_frozen"]["rpss"],
            "ONI_Q_roll25": djf_multilsm[gkey]["ONI_Q"]["prospective_rolling25"]["rpss"],
            "ONI_Q_CPC_frozen": djf_multilsm[gkey]["ONI_Q_CPC_GMSM"]["prospective_frozen"]["rpss"],
            "ONI_Q_CPC_roll25": djf_multilsm[gkey]["ONI_Q_CPC_GMSM"]["prospective_rolling25"]["rpss"],
            "Nov1_NMME_MME_P2Q_frozen": eval_nmme_prospective(pack_mme(pm_nov_p, ALL7_MODELS, 3), gmap, norm_mode="frozen", seed=5610)["rpss"],
            "Nov1_NMME_MME_P2Q_roll25": eval_nmme_prospective(pack_mme(pm_nov_p, ALL7_MODELS, 3), gmap, norm_mode="rolling25", seed=5611)["rpss"],
            "Nov1_NMME_Hydro3_RO_frozen": eval_nmme_prospective(pack_mme(pm_nov_ro, HYDRO3_MODELS, 2), gmap, norm_mode="frozen", seed=5612)["rpss"],
            "Nov1_NMME_Hydro3_RO_roll25": eval_nmme_prospective(pack_mme(pm_nov_ro, HYDRO3_MODELS, 2), gmap, norm_mode="rolling25", seed=5613)["rpss"],
            "May1_NMME_MME_P2Q_frozen": eval_nmme_prospective(pack_mme(pm_may_p, ALL7_MODELS, 3), gmap, norm_mode="frozen", seed=5614)["rpss"],
        }
    print("  Prospective 2009-2023 Frozen RPSS on HCDN-6 AW:")
    for k, val in prospective_shootout["hcdn6_aw"].items():
        if "frozen" in k:
            print(f"    {k:30s}: {val['point']:+.3f} [{val['ci_lo']:+.3f}, {val['ci_hi']:+.3f}]")

    # =========================================================================
    # PART D: BOOTSTRAPPED DRY vs WET REV, 3-CAT RESERVOIR UTILITY, & RELIABILITY (C9)
    # =========================================================================
    print("\n--- PART D: Bootstrapped Dry/Wet REV & 3-Category Reservoir Utility (C9) ---")
    rev_targets = [
        ("HCDN6_ONI_CPC_Soil_det", djf_multilsm["hcdn6_aw"]["ONI_CPC_GMSM"]["detrended_xy_cv"], False),
        ("HCDN6_ONI_ERA5_Soil_det", djf_multilsm["hcdn6_aw"]["ONI_ERA5_Soil"]["detrended_xy_cv"], False),
        ("HCDN6_ONI_Q_det", djf_multilsm["hcdn6_aw"]["ONI_Q"]["detrended_xy_cv"], False),
        ("3G_AW_ONI_Q_det", djf_multilsm["3gauge_aw"]["ONI_Q"]["detrended_xy_cv"], False),
        ("HCDN6_Nov1_NMME_P2Q_det", dyn_nov_mme_p2q, True),
        ("HCDN6_May1_NMME_P2Q_det", dyn_may_mme_p2q, True),
        ("HCDN6_Nov1_NMME_Hydro3_det", dyn_nov_hydro3_q, True),
        ("Daymet_DJF_P_Nov1_NMME_MME", dyn_nov_mme_p, True),
        ("Daymet_DJF_P_Oct1_CFSv2", dyn_oct_cfsv2_p, True),
        ("Daymet_DJF_P_SON_ONI", stat_dec_son_p, False),
        ("HCDN6_JJA_CPC_Soil_det", jja_multilsm["hcdn6_aw"]["CPC_GMSM_Soil"]["detrended_xy_cv"], False),
    ]
    rev_summary = {}
    for idx_r, (rname, rdict, is_dyn) in enumerate(rev_targets):
        yrs_r = rdict["_oof_years"] if is_dyn else np.array(rdict["oof_years"], int)
        yt_r = rdict["_oof_y_true"] if is_dyn else np.array(rdict["oof_y"], int)
        pr_r = rdict["_oof_proba_mi"] if is_dyn else np.array(rdict["oof_proba"], float)
        ref_r = np.full((len(yrs_r), 3), 1.0 / 3.0)
        rng_r = np.random.default_rng(6000 + idx_r * 10)
        b_idx = v2.gap_respecting_block_indices(yrs_r, 2, 5000, rng_r)
        dry_rev = v2.cost_loss_rev_bootstrapped((yt_r == 0).astype(float), pr_r[:, 0], b_idx)
        wet_rev = v2.cost_loss_rev_bootstrapped((yt_r == 2).astype(float), pr_r[:, 2], b_idx)
        res3 = v2.reservoir_3cat_utility(yt_r, pr_r, ref_r, b_idx)
        murphy_dry = v2.murphy_decomposition((yt_r == 0).astype(float), pr_r[:, 0])
        murphy_wet = v2.murphy_decomposition((yt_r == 2).astype(float), pr_r[:, 2])
        rev_summary[rname] = {
            "dry_rev": dry_rev,
            "wet_rev": wet_rev,
            "reservoir_3cat": res3,
            "murphy_dry": murphy_dry,
            "murphy_wet": murphy_wet,
        }

    # Compound summer (low-Q, high-T) test using upgraded CPC Soil + May-1 NMME T2m!
    jja_cpc_r = jja_multilsm["hcdn6_aw"]["CPC_GMSM_Soil"]["detrended_xy_cv"]
    jja_nmme_t = nmme_oof_cache[("May_L1_JJA_T_ERA5_frz", "NMME_MME_ALL")]
    common_jja = sorted(set(jja_cpc_r["oof_years"]) & set(jja_nmme_t["_oof_years"]))
    iq = [list(jja_cpc_r["oof_years"]).index(y) for y in common_jja]
    it = [list(jja_nmme_t["_oof_years"]).index(y) for y in common_jja]
    y_comp = ((np.array(jja_cpc_r["oof_y"], int)[iq] == 0) & (jja_nmme_t["_oof_y_true"][it] == 2)).astype(int)
    p_comp = np.array(jja_cpc_r["oof_proba"])[iq, 0] * jja_nmme_t["_oof_proba_mi"][it, 2]
    bs_comp = (p_comp - y_comp) ** 2
    br_comp = (float(np.mean(y_comp)) - y_comp) ** 2
    rng_c = np.random.default_rng(6500)
    idx_c = v2.gap_respecting_block_indices(np.array(common_jja, int), 2, 5000, rng_c)
    bss_c_pt = 1.0 - float(np.mean(bs_comp)) / max(float(np.mean(br_comp)), 1e-12)
    bss_c_b = 1.0 - np.mean(bs_comp[idx_c], axis=1) / np.maximum(np.mean(br_comp[idx_c], axis=1), 1e-12)
    compound_jja = {
        "n": int(len(common_jja)),
        "n_events": int(np.sum(y_comp)),
        "event_rate": round(float(np.mean(y_comp)), 4),
        "bss_point": round(bss_c_pt, 4),
        "bss_ci_lo": round(float(np.percentile(bss_c_b, 2.5)), 4),
        "bss_ci_hi": round(float(np.percentile(bss_c_b, 97.5)), 4),
        "sig_pos_95": bool(np.percentile(bss_c_b, 2.5) > 0.0),
    }
    print(f"  Compound JJA (low HCDN6-Q via CPC Soil & hot T via May-1 NMME): n_ev={compound_jja['n_events']}/{compound_jja['n']}, "
          f"BSS={compound_jja['bss_point']:+.3f} [{compound_jja['bss_ci_lo']:+.3f}, {compound_jja['bss_ci_hi']:+.3f}]")

    # Save complete v3 JSON outputs
    summary_out = {
        "metadata": {
            "version": "v3_option_a_zero_embargo",
            "dynamical_suite": "NOAA NMME 7-model operational ensemble (IRI Data Library, 1982-2024)",
            "land_reanalyses": ["ERA5 HTESSEL", "NOAA CPC Global Soil Moisture V2 (0.5 deg)", "NOAA CPC US Climate Division Water Balance"],
            "usgs_network": "8 unregulated/minimally regulated TVA gauges (7 strict HCDN-2009 + French Broad, 5,690 sq mi)",
            "lux_exact_era5_merged": has_lux_exact,
            "elapsed_sec": round(time.time() - t0, 1),
        },
        "v2_preserved_baselines": {
            "atmospheric_teleconnections": v2_sum.get("atmospheric_teleconnections"),
            "c1_nao_2x2_factorial": v2_sum.get("c1_nao_2x2_factorial"),
            "c1_adaptive_normal_sweep": v2_sum.get("c1_adaptive_normal_sweep"),
            "c3_boundary_audit": v2_sum.get("c3_boundary_audit"),
        },
        "c2_three_way_secular_drift": drift_audit,
        "c3_c4_lux_exact_huc06_audit": c3_c4_lux_audit,
        "c2_interannual_correlations": interannual_r,
        "c2_multilsm_paired_tests": multilsm_paired,
        "c2_prospective_2009_2023_shootout": prospective_shootout,
        "nmme_nino34_skill": nino34_skill,
        "nmme_direct_verification": nmme_results,
        "nmme_mme_bh_fdr": nmme_mme_fdr,
        "nmme_cfsv2_vs_mme_diagnosis": cfs_diag,
        "c7_matched_head_to_head": matched_h2h,
        "c8_physical_mechanism_attribution": mech_audit,
        "c9_bootstrapped_rev_and_3cat": rev_summary,
        "c9_compound_jja_cpc_nmme": compound_jja,
    }
    usgs_out = {
        "djf_multilsm_4regime": {k: {m: {rk: v2.strip_oof(rv) if isinstance(rv, dict) and "oof_years" in rv else rv for rk, rv in mv.items()} for m, mv in v.items()} for k, v in djf_multilsm.items()},
        "jja_multilsm_4regime": {k: {m: {rk: v2.strip_oof(rv) if isinstance(rv, dict) and "oof_years" in rv else rv for rk, rv in mv.items()} for m, mv in v.items()} for k, v in jja_multilsm.items()},
    }

    (OUT_DIR / "v3_option_a_summary.json").write_text(json.dumps(strip_private(summary_out), indent=2))
    (OUT_DIR / "v3_usgs_multilsm.json").write_text(json.dumps(strip_private(usgs_out), indent=2))
    print(f"\nDONE! Wrote {OUT_DIR / 'v3_option_a_summary.json'} & {OUT_DIR / 'v3_usgs_multilsm.json'} in {time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
