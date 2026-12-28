#!/usr/bin/env python3
"""Lightweight local-CPU verification addendum for v7 (R1 Major Revision).

Runs exclusively on already-staged CSV/JSON archives in `data_staged/` and `results_v3/`.
Zero new data downloads, zero modification of v1-v6 files.
Outputs `results_v7/v7_r1_addendum.json` covering all Associate Editor binding priorities (P1-P7):
  - P1: Small-M Fair RPSS mathematical audit + explicit 20-cell NMME FDR + Table 3 hydrological BH-FDR
  - P2: Oct-1 NMME ex-CFSv2, matched 1991-2024 GFDL-SPEAR vs all 7 NMME (ERA5 & Daymet T2m),
        causal expanding-window NMME CV (1998-2024), Feb->MAM 5-vs-7 model diagnosis,
        fair hybrid Rain-to-Flow (CPC soil + NMME P), ENSO-partialed & lagged Gulf SST audit,
        equal-member vs equal-model EMOS pooling check
  - P3: Leave-French-Broad-out unimpaired East-3 & All-7 HCDN summer checks,
        exact HUC-06 & Box ERA5 JJA Total Runoff vs Subsurface RO,
        optional French Broad + GFDL-SPEAR compound summer check,
        standardized-anomaly vs available-area gauge compositing check
  - P4: ERA5 vs CPC seasonal water-budget closure (P, ET, R, Delta-S, LDAS residual) & post-2007 ASCAT shift,
        symmetric prospective 2009-2023 winter shootout (Frozen / Roll-25 / Causal Linear + 95% CIs),
        Table 5 Lead-0 RPS/RPS_ref/REL/RES decomposition + paired CIs,
        causal adaptive-normal benchmark on May->JJA GFDL-SPEAR & 7-Model NMME T2m + winter USGS Q
  - P6/P7: Synchronized v3/v6 HCDN-6 L/K sensitivity for Supplement Text S2,
           lag-1..5 ACF of RPS differences + stationary/circular block-bootstrap sensitivity,
           exact C/L strictly-positive REV ranges & Fig. 3a reliability bin counts.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import verify_v2_mac_revision as v2
import verify_v3_option_a as v3

DATA_DIR = ROOT / "data_staged"
OUT_DIR = ROOT / "results_v7"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL7_MODELS = ["COLA-CCSM4", "COLA-CESM1", "NCEP-CFSv2", "CanSIPS-IC3", "NASA-GEOSS2S", "GFDL-FLOR-A06", "GFDL-SPEAR"]
CORE5_MODELS = ["COLA-CCSM4", "COLA-CESM1", "NCEP-CFSv2", "CanSIPS-IC3", "NASA-GEOSS2S"]
EX_CFSV2_6 = ["COLA-CCSM4", "COLA-CESM1", "CanSIPS-IC3", "NASA-GEOSS2S", "GFDL-FLOR-A06", "GFDL-SPEAR"]
EX_CFSV2_4 = ["COLA-CCSM4", "COLA-CESM1", "CanSIPS-IC3", "NASA-GEOSS2S"]
HYDRO3_MODELS = ["COLA-CCSM4", "COLA-CESM1", "NASA-GEOSS2S"]
SOIL2_MODELS = ["COLA-CCSM4", "COLA-CESM1"]


def smap(col_dict: dict[tuple[int, int], float], season: str) -> dict[int, float]:
    return v2.compute_seasonal_map(col_dict, season)


def wmap(col_dict: dict[tuple[int, int], float], months: tuple[int, ...]) -> dict[int, float]:
    return v2.compute_window_map(col_dict, [(0, m) for m in months])


def load_nmme_members() -> dict[tuple[str, int, int, str, int], list[tuple[int, float]]]:
    """Load nmme_tva_multimodel_members_1982_2024.csv.gz once into memory."""
    store: dict[tuple[str, int, int, str, int], list[tuple[int, float]]] = defaultdict(list)
    with gzip.open(DATA_DIR / "nmme_tva_multimodel_members_1982_2024.csv.gz", "rt", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            mod = row["model"]
            im = int(row["init_month"])
            iy = int(row["init_year"])
            li = int(row["lead_idx"])
            mem = int(row["member"])
            for var in ("prec", "tref", "nino34", "gulf_sst", "runoff", "soilw"):
                val_s = row.get(var, "")
                if val_s:
                    store[(mod, im, li, var, iy)].append((mem, float(val_s)))
    return store


def get_model_seas(
    store: dict[tuple[str, int, int, str, int], list[tuple[int, float]]],
    model: str,
    init_month: int,
    leads: tuple[int, ...],
    var: str,
    target_year_offset: int,
) -> dict[int, np.ndarray]:
    out: dict[int, np.ndarray] = {}
    for iy in range(1982, 2025):
        mvals: dict[int, list[float]] = defaultdict(list)
        for li in leads:
            for mem, val in store.get((model, init_month, li, var, iy), ()):
                mvals[mem].append(val)
        arr = np.array([float(np.mean(vs)) for _, vs in sorted(mvals.items()) if len(vs) == len(leads)], dtype=np.float64)
        if len(arr) > 0:
            out[iy + target_year_offset] = arr
    return out


def pack_models(
    store: dict[tuple[str, int, int, str, int], list[tuple[int, float]]],
    models: list[str],
    init_month: int,
    leads: tuple[int, ...],
    var: str,
    target_year_offset: int,
    min_models: int = 1,
) -> dict[int, list[tuple[str, np.ndarray]]]:
    per_m = {m: get_model_seas(store, m, init_month, leads, var, target_year_offset) for m in models}
    packed: dict[int, list[tuple[str, np.ndarray]]] = {}
    for y in range(1983, 2025):
        entries = [(m, per_m[m][y]) for m in models if y in per_m[m]]
        if len(entries) >= min_models:
            packed[y] = entries
    return packed


def eval_nmme_causal_normal_regime(
    mem_rows_by_year: dict[int, list[tuple[str, np.ndarray]]],
    y_map: dict[int, float],
    *,
    normal_mode: str = "frozen",  # frozen | rolling25 | expanding_linear | expanding_const
    test_start: int = 2009,
    test_end: int = 2023,
    train_start: int = 1983,
    train_end_frozen: int = 2007,
    purge_years: int = 1,
    equal_model_weight: bool = True,
    n_boot: int = 5000,
    seed: int = 7100,
) -> dict[str, Any]:
    """Strictly causal prospective/expanding evaluator for dynamical NMME EMOS under Frozen,
    Rolling-25, Expanding-Constant, or Causal Expanding Linear-Trend normals."""
    yrs_te = np.array([y for y in range(test_start, test_end + 1) if y in mem_rows_by_year and y in y_map], dtype=np.int64)
    p_out = np.zeros((len(yrs_te), 3), dtype=np.float64)
    y_lab = np.zeros(len(yrs_te), dtype=np.int64)
    kept_yrs = []
    kept_p = []
    kept_y = []

    for yt in yrs_te:
        if normal_mode == "frozen":
            tr_yrs = np.array([y for y in range(train_start, train_end_frozen + 1) if y in mem_rows_by_year and y in y_map], dtype=np.int64)
        elif normal_mode == "rolling25":
            tr_yrs = np.array([y for y in range(int(yt) - 25 - purge_years, int(yt) - purge_years) if y >= train_start and y in mem_rows_by_year and y in y_map], dtype=np.int64)
        elif normal_mode in ("expanding_linear", "expanding_const"):
            tr_yrs = np.array([y for y in range(train_start, int(yt) - purge_years) if y in mem_rows_by_year and y in y_map], dtype=np.int64)
        else:
            raise ValueError(normal_mode)

        if len(tr_yrs) < 8:
            continue

        y_tr_raw = np.array([y_map[int(y)] for y in tr_yrs], dtype=np.float64)
        y_te_raw = float(y_map[int(yt)])
        t_mean = float(np.mean(tr_yrs))

        if normal_mode == "expanding_linear":
            t_tr = tr_yrs.astype(np.float64) - t_mean
            t_te = float(yt) - t_mean
            sy, iy = np.polyfit(t_tr, y_tr_raw, 1)
            y_tr_a = y_tr_raw - (iy + sy * t_tr)
            y_te_a = y_te_raw - (iy + sy * t_te)
        else:
            mu_y = float(np.mean(y_tr_raw))
            y_tr_a = y_tr_raw - mu_y
            y_te_a = y_te_raw - mu_y

        q1, q2 = np.percentile(y_tr_a, [100.0 / 3.0, 200.0 / 3.0])
        yl = 0 if y_te_a < q1 else (2 if y_te_a > q2 else 1)

        # Causal per-model bias / linear-trend removal strictly from tr_yrs
        mids = sorted({mid for y in tr_yrs for mid, _ in mem_rows_by_year[int(y)]})
        mparams: dict[str, tuple[float, float, float]] = {}
        for mid in mids:
            mt_y, mt_v = [], []
            for y in tr_yrs:
                for m_id, arr in mem_rows_by_year[int(y)]:
                    if m_id == mid:
                        mt_y.append(float(y) - t_mean)
                        mt_v.append(float(np.mean(arr)))
            if len(mt_v) >= 6 and normal_mode == "expanding_linear":
                sl, ic = np.polyfit(np.array(mt_y), np.array(mt_v), 1)
                mparams[mid] = (float(ic), float(sl), t_mean)
            elif len(mt_v) >= 1:
                mparams[mid] = (float(np.mean(mt_v)), 0.0, t_mean)

        def _agg(yl_arr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
            fm, mc, sv = [], [], []
            for y in yl_arr:
                pms, pooled = [], []
                for mid, arr in mem_rows_by_year[int(y)]:
                    if mid in mparams:
                        ic, sl, tm = mparams[mid]
                        a = arr - (ic + sl * (float(y) - tm))
                        pms.append(float(np.mean(a)))
                        pooled.append(a)
                if not pooled:
                    arr0 = mem_rows_by_year[int(y)][0][1]
                    pooled = [arr0 - float(np.mean(arr0))]
                    pms = [0.0]
                pa = np.concatenate(pooled)
                fm.append(float(np.mean(pms)) if equal_model_weight else float(np.mean(pa)))
                mc.append(float(len(pa)))
                sv.append(max(float(np.var(pa, ddof=1)) if len(pa) > 1 else 1.0, 1e-8))
            return np.array(fm), np.array(mc), np.array(sv)

        f_tr, M_tr, S2_tr = _agg(tr_yrs)
        f_te, M_te, S2_te = _agg(np.array([yt]))
        p_i = v2.fit_predict_nq_emos(
            tr_yrs, f_tr, y_tr_a, f_te,
            non_negative=True, purge_years=purge_years,
            M_tr=M_tr, M_te=M_te, S2_tr=S2_tr, S2_te=S2_te,
        )[0]
        kept_yrs.append(int(yt))
        kept_y.append(yl)
        kept_p.append(p_i)

    ya_yrs = np.asarray(kept_yrs, dtype=np.int64)
    ya = np.asarray(kept_y, dtype=np.int64)
    pa = np.asarray(kept_p, dtype=np.float64)
    ra = np.full((len(ya), 3), 1.0 / 3.0, dtype=np.float64)
    res = v2.bootstrap_skill_ci(ya_yrs, ya, pa, ra, block_len=2, n_boot=n_boot, seed=seed, include_rev=False)
    res["years_range"] = f"{int(ya_yrs[0])}-{int(ya_yrs[-1])}" if len(ya_yrs) else ""
    res["test_class_counts"] = np.bincount(ya, minlength=3).tolist()
    res["mean_issued_proba"] = [round(float(x), 4) for x in np.mean(pa, axis=0)]
    res["proba_std_outer"] = [round(float(np.std(pa[:, 0])), 4), round(float(np.std(pa[:, 2])), 4)]
    res["_oof_years"] = ya_yrs
    res["_oof_y"] = ya
    res["_oof_p"] = pa
    return res


def rps_acf_and_stationary_boot(
    years: np.ndarray,
    y_true: np.ndarray,
    proba: np.ndarray,
    *,
    n_boot: int = 5000,
    seed: int = 7500,
) -> dict[str, Any]:
    """Compute lag-1..5 ACF of RPS difference series d_t = rps_ref - rps_fcst, plus
    Politis & Romano (1994) stationary bootstrap and circular block bootstrap at L=2,3,5."""
    n = len(y_true)
    p_ref = np.full((n, 3), 1.0 / 3.0, dtype=np.float64)
    lf = v2.rps_score(y_true, proba)
    lr = v2.rps_score(y_true, p_ref)
    pt = 1.0 - float(np.mean(lf)) / float(np.mean(lr))
    d = lr - lf
    dc = d - np.mean(d)
    denom = float(np.dot(dc, dc))
    acfs = {}
    for lag in range(1, 6):
        if lag < n - 2 and denom > 1e-12:
            acfs[f"lag{lag}"] = round(float(np.dot(dc[:-lag], dc[lag:]) / denom), 4)
        else:
            acfs[f"lag{lag}"] = None

    rng = np.random.default_rng(seed)

    def _stationary_ci(mean_L: float) -> dict[str, Any]:
        p_new = 1.0 / mean_L
        idx = np.empty((n_boot, n), dtype=np.int64)
        for b in range(n_boot):
            cur = int(rng.integers(0, n))
            for j in range(n):
                idx[b, j] = cur
                if rng.random() < p_new:
                    cur = int(rng.integers(0, n))
                else:
                    cur = (cur + 1) % n
        ss = 1.0 - np.mean(lf[idx], axis=1) / np.mean(lr[idx], axis=1)
        lo, hi = np.percentile(ss, [2.5, 97.5])
        return {"ci_lo": round(float(lo), 4), "ci_hi": round(float(hi), 4), "sig_pos_95": bool(lo > 0.0)}

    def _circular_ci(L: int) -> dict[str, Any]:
        n_blk = int(math.ceil(n / L))
        starts = rng.integers(0, n, size=(n_boot, n_blk))
        offs = np.arange(L)[None, None, :]
        idx = ((starts[:, :, None] + offs) % n).reshape(n_boot, n_blk * L)[:, :n]
        ss = 1.0 - np.mean(lf[idx], axis=1) / np.mean(lr[idx], axis=1)
        lo, hi = np.percentile(ss, [2.5, 97.5])
        return {"ci_lo": round(float(lo), 4), "ci_hi": round(float(hi), 4), "sig_pos_95": bool(lo > 0.0)}

    def _nonwrap_ci(L: int) -> dict[str, Any]:
        idx = v2.gap_respecting_block_indices(years, L, n_boot, rng)
        ss = 1.0 - np.mean(lf[idx], axis=1) / np.mean(lr[idx], axis=1)
        lo, hi = np.percentile(ss, [2.5, 97.5])
        return {"ci_lo": round(float(lo), 4), "ci_hi": round(float(hi), 4), "sig_pos_95": bool(lo > 0.0)}

    return {
        "n": int(n),
        "rpss_point": round(pt, 4),
        "rps_diff_acf": acfs,
        "nonwrap_mbb": {f"L{L}": _nonwrap_ci(L) for L in (1, 2, 3, 5)},
        "circular_bb": {f"L{L}": _circular_ci(L) for L in (2, 3, 5)},
        "stationary_bb": {f"L{L}": _stationary_ci(float(L)) for L in (2, 3, 5)},
    }


def strip_priv(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: strip_priv(v) for k, v in obj.items() if not str(k).startswith("_") and k not in ("oof_years", "oof_y", "oof_proba")}
    if isinstance(obj, list):
        return [strip_priv(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    return obj


def main() -> int:
    t0 = time.time()
    print("=== v7 R1 LIGHTWEIGHT LOCAL-CPU VERIFICATION ADDENDUM ===")

    # Load all staged datasets (identical paths & helpers as verify_v3_option_a.py)
    era5_exact = v3.load_monthly_flexible(DATA_DIR / "tva_monthly_means_1980_2024.csv")
    daymet = v3.load_monthly_flexible(DATA_DIR / "tva_monthly_means_daymet_1980_2024.csv")
    era5_hydro = v3.load_monthly_flexible(DATA_DIR / "era5_tva_exact_monthly_hydro_1980_2025.csv")
    cpc_hydro = v3.load_monthly_flexible(DATA_DIR / "cpc_tva_monthly_hydro_1980_2025.csv")
    usgs_raw = v3.load_monthly_flexible(DATA_DIR / "usgs_tva_expanded_monthly_1980_2024.csv")
    usgs = v2.build_additional_usgs_composites(usgs_raw)
    oni_map, _ = v2.parse_oni_cpc(DATA_DIR / "oni.ascii.txt")
    nao_monthly = v2.parse_psl_matrix(DATA_DIR / "nao.data")
    nmme_store = load_nmme_members()

    v3_sum = json.loads((ROOT / "results_v3" / "v3_option_a_summary.json").read_text())
    v3_usgs = json.loads((ROOT / "results_v3" / "v3_usgs_multilsm.json").read_text())

    # Build leave-French-Broad-out composites (East-3 unimpaired & All-7 HCDN available-area weighted)
    east3_ids = ["03528000", "03497300", "03531500"]  # Clinch + Little + Powell (all HCDN-2009)
    all7_hcdn_ids = ["03528000", "03497300", "03531500", "03540500", "03571000", "03574500", "03604000"]
    hcdn6_ids = ["03528000", "03497300", "03531500", "03540500", "03574500", "03604000"]
    all8_ids = ["03528000", "03455000", "03497300", "03531500", "03540500", "03571000", "03574500", "03604000"]

    def make_aw_monthly(ids: list[str]) -> dict[tuple[int, int], float]:
        out: dict[tuple[int, int], float] = {}
        all_ym = sorted(set().union(*(usgs[f"r_{sid}_mm_day"].keys() for sid in ids)))
        for ym in all_ym:
            avail = [(sid, usgs[f"r_{sid}_mm_day"][ym]) for sid in ids if ym in usgs[f"r_{sid}_mm_day"]]
            if avail:
                tot_a = sum(v2.AREA_BY_ID[sid] for sid, _ in avail)
                out[ym] = sum(val * v2.AREA_BY_ID[sid] for sid, val in avail) / tot_a
        return out

    def make_std_anom_seasonal(ids: list[str], season: str) -> dict[int, float]:
        """Standardized-anomaly area-weighted seasonal composite (tests raw-depth vs anomaly compositing)."""
        per_g = {sid: smap(usgs[f"r_{sid}_mm_day"], season) for sid in ids}
        stats = {}
        for sid, mp in per_g.items():
            vals = np.array([mp[y] for y in range(1983, 2025) if y in mp], float)
            stats[sid] = (float(np.mean(vals)), float(np.std(vals, ddof=1)))
        out = {}
        for y in range(1983, 2025):
            avail = [(sid, (per_g[sid][y] - stats[sid][0]) / stats[sid][1]) for sid in ids if y in per_g[sid]]
            if avail:
                tot_a = sum(v2.AREA_BY_ID[sid] for sid, _ in avail)
                out[y] = sum(z * v2.AREA_BY_ID[sid] for sid, z in avail) / tot_a
        return out

    usgs["r_east3_hcdn_aw_mm_day"] = make_aw_monthly(east3_ids)
    usgs["r_all7_hcdn_avail_aw_mm_day"] = make_aw_monthly(all7_hcdn_ids)

    # Core seasonal series
    yrs_42 = np.arange(1983, 2025, dtype=np.int64)
    obs_djf_p_day = smap(daymet["tp_mm_day"], "DJF")
    obs_djf_p_era5 = smap(era5_exact["tp_mm_day"], "DJF")
    obs_mam_p_day = smap(daymet["tp_mm_day"], "MAM")
    obs_jja_t_era5 = smap(era5_exact["t2m_C"], "JJA")
    obs_jja_t_day = smap(daymet["t2m_C"], "JJA")
    obs_djf_t_era5 = smap(era5_exact["t2m_C"], "DJF")
    obs_djf_t_day = smap(daymet["t2m_C"], "DJF")
    obs_mam_t_era5 = smap(era5_exact["t2m_C"], "MAM")
    obs_son_t_era5 = smap(era5_exact["t2m_C"], "SON")
    obs_hcdn6_djf = smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")
    obs_all8_djf = smap(usgs["r_all8_avail_aw_mm_day"], "DJF")
    obs_east_djf = smap(usgs["r_east_aw_mm_day"], "DJF")
    obs_cw_djf = smap(usgs["r_central_west_aw_mm_day"], "DJF")
    obs_hcdn6_jja = smap(usgs["r_hcdn6_avail_aw_mm_day"], "JJA")
    obs_all8_jja = smap(usgs["r_all8_avail_aw_mm_day"], "JJA")
    obs_east_jja = smap(usgs["r_east_aw_mm_day"], "JJA")
    obs_east3_jja = smap(usgs["r_east3_hcdn_aw_mm_day"], "JJA")
    obs_all7_jja = smap(usgs["r_all7_hcdn_avail_aw_mm_day"], "JJA")
    obs_fb_jja = smap(usgs["r_03455000_mm_day"], "JJA")

    son_oni = {y: oni_map[(y - 1, "SON")] for y in range(1983, 2025) if (y - 1, "SON") in oni_map}
    son_era5_soil = {y: smap(era5_hydro["soil_root"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    son_cpc_gmsm = {y: smap(cpc_hydro["cpc_gmsm_soilw_mm"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    son_hcdn6_q = {y: smap(usgs["r_hcdn6_avail_aw_mm_day"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    mam_cpc_gmsm_jja = smap(cpc_hydro["cpc_gmsm_soilw_mm"], "MAM")
    mam_cpc_div_jja = smap(cpc_hydro["cpc_div_soilw_mm"], "MAM")
    mam_era5_soil_jja = smap(era5_hydro["soil_root"], "MAM")
    mam_era5_huc06_soil_jja = smap(era5_hydro["huc06_sw23"], "MAM")
    marapr_cpc_gmsm_jja = wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (3, 4))
    djf_nao = smap(nao_monthly, "DJF")

    results: dict[str, Any] = {"metadata": {"script": "verify_v7_r1_fixes.py", "data_source": "already-staged CSVs only"}}

    # =========================================================================
    # P1: FAIR RPSS MATHEMATICAL AUDIT + TABLE 3 & TABLE 4 BH-FDR
    # =========================================================================
    print("\n--- P1: Fair RPSS Audit & Multiplicity (Table 3 + Table 4 BH-FDR) ---")
    ndv = v3_sum["nmme_direct_verification"]
    fair_audit = {}
    audit_cases = [
        ("Nov_L1_DJF_P_Daymet", "COLA-CCSM4"),
        ("Nov_L1_DJF_P_Daymet", "COLA-CESM1"),
        ("Nov_L1_DJF_P_Daymet", "NASA-GEOSS2S"),
        ("Nov_L1_DJF_P_Daymet", "NMME_MME5"),
        ("Nov_L1_DJF_P_Daymet", "NMME_MME_ALL"),
        ("Feb_L1_MAM_P_Daymet", "NMME_MME5"),
        ("Feb_L1_MAM_P_Daymet", "NMME_MME_ALL"),
        ("May_L1_JJA_T_ERA5_det", "GFDL-SPEAR"),
        ("May_L1_JJA_T_ERA5_det", "NMME_MME_ALL"),
        ("May_L1_JJA_RO_HCDN6_det", "NASA-GEOSS2S"),
        ("May_L1_JJA_RO_HCDN6_det", "NMME_Hydro3"),
        ("Nov_L1_DJF_RO_HCDN6_det", "COLA-CCSM4"),
        ("Nov_L1_DJF_RO_HCDN6_det", "NMME_Hydro3"),
        ("Nov_L1_DJF_RO_East_det", "NMME_Hydro3"),
        ("Aug_L2_DJF_RO_HCDN6_det", "NMME_Hydro3"),
    ]
    for exp, mod in audit_cases:
        if exp in ndv and mod in ndv[exp]:
            d = ndv[exp][mod]
            r = d["r_ensmean"]["r"]
            M = d["M_mean"]
            v_sig = d["anova"]["var_signal"]
            v_noi = d["anova"]["var_noise"]
            # Implied infinite-ensemble correlation r_inf = r_M * sqrt((v_sig + v_noi/M) / v_sig) if v_sig > 0
            r_inf = min(0.99, abs(r) * math.sqrt((v_sig + v_noi / M) / max(v_sig, 1e-6))) if v_sig > 0 else None
            fair_audit[f"{exp}__{mod}"] = {
                "n": d["n"], "M_mean": M, "r_ens": r,
                "gauss_bound_finiteM_064r2": round((2.0 / math.pi) * r * r, 4),
                "implied_r_inf": round(r_inf, 4) if r_inf is not None else None,
                "gauss_bound_infM": round((2.0 / math.pi) * r_inf * r_inf, 4) if r_inf is not None else None,
                "raw_rpss": d["empirical_fair"]["raw_rpss"]["point"],
                "laplace_rpss": d["empirical_fair"]["laplace_rpss"]["point"],
                "weigel_rpss_D": d["empirical_fair"]["weigel_rpss_D"]["point"],
                "ferro_fair_rpss": d["empirical_fair"]["ferro_fair_rpss"]["point"],
                "emos_homo": d["emos_homo"]["rpss"]["point"],
                "emos_mi": d["emos_mi"]["rpss"]["point"],
                "rpc": d["anova"]["rpc"],
                "snr_ratio": d["anova"]["snr_ratio"],
            }
    results["p1_fair_rpss_audit"] = fair_audit

    # P1b: Explicit 20-cell NMME BH-FDR (1-sided & 2-sided) + expanded family including East & MME5
    fdr_20 = v3_sum["nmme_mme_bh_fdr"]
    p2_20 = []
    keys_20 = list(fdr_20.keys())
    for k in keys_20:
        exp, grp = k.split("__")
        p2_20.append(ndv[exp][grp]["emos_mi"]["rpss"]["p_two_sided"])
    q2_20 = v2.bh_fdr(p2_20)
    fdr_20_full = {}
    for i, k in enumerate(keys_20):
        fdr_20_full[k] = {**fdr_20[k], "p_two_sided": p2_20[i], "q_bh_two_sided": round(q2_20[i], 4)}

    # Expanded 24-cell family adding East/All8 Coupled-3 and MME5 Feb->MAM & Nov->DJF
    extra_keys = [
        ("Nov_L1_DJF_RO_East_det", "NMME_Hydro3"),
        ("Nov_L1_DJF_RO_All8_det", "NMME_Hydro3"),
        ("Aug_L2_DJF_RO_HCDN6_det", "NMME_Hydro3"),
        ("Feb_L1_MAM_P_Daymet", "NMME_MME5"),
    ]
    exp_list = [(k.split("__")[0], k.split("__")[1]) for k in keys_20] + extra_keys
    p1_exp = [ndv[e][g]["emos_mi"]["rpss"]["p_one_sided"] for e, g in exp_list]
    p2_exp = [ndv[e][g]["emos_mi"]["rpss"]["p_two_sided"] for e, g in exp_list]
    q1_exp = v2.bh_fdr(p1_exp)
    q2_exp = v2.bh_fdr(p2_exp)
    fdr_24_sens = {}
    for i, (e, g) in enumerate(exp_list):
        fdr_24_sens[f"{e}__{g}"] = {
            "rpss": ndv[e][g]["emos_mi"]["rpss"]["point"],
            "p_one_sided": p1_exp[i], "q_one_sided": round(q1_exp[i], 4),
            "p_two_sided": p2_exp[i], "q_two_sided": round(q2_exp[i], 4),
        }

    # P1c: Pre-specified primary Table 3 hydrological BH-FDR family (USGS gauge targets x 3 primary predictors)
    # Winter DJF: 6 USGS targets (HCDN-6, All-8, East, Central-West, 3-Gauge AW, Clinch) x 3 predictors (ERA5 Soil, CPC GMSM Soil, Lagged Q) = 18 cells
    # Summer JJA: 5 USGS targets (HCDN-6, All-8, East, Central-West, French Broad) x 3 predictors (ERA5 Soil, CPC GMSM Soil, Lagged Q) = 15 cells
    djf_t3_specs = [
        ("hcdn6_aw", ["ONI_ERA5_Soil", "ONI_CPC_GMSM", "ONI_Q"]),
        ("all8_aw", ["ONI_ERA5_Soil", "ONI_CPC_GMSM", "ONI_Q"]),
        ("east_aw", ["ONI_ERA5_Soil", "ONI_CPC_GMSM", "ONI_Q"]),
        ("central_west_aw", ["ONI_ERA5_Soil", "ONI_CPC_GMSM", "ONI_Q"]),
        ("3gauge_aw", ["ONI_ERA5_Soil", "ONI_CPC_GMSM", "ONI_Q"]),
        ("clinch_03528000", ["ONI_ERA5_Soil", "ONI_CPC_GMSM", "ONI_Q"]),
    ]
    jja_t3_specs = [
        ("hcdn6_aw", ["ERA5_Soil", "CPC_GMSM_Soil", "Lagged_Q"]),
        ("all8_aw", ["ERA5_Soil", "CPC_GMSM_Soil", "Lagged_Q"]),
        ("east_aw", ["ERA5_Soil", "CPC_GMSM_Soil", "Lagged_Q"]),
        ("central_west_aw", ["ERA5_Soil", "CPC_GMSM_Soil", "Lagged_Q"]),
        ("french_broad_03455000", ["ERA5_Soil", "CPC_GMSM_Soil", "Lagged_Q"]),
    ]
    t3_fdr = {}
    for reg_key in ("detrended_xy_cv", "frozen_cv", "causal_expanding_cv"):
        rows_f = []
        for gkey, preds in djf_t3_specs:
            for pr in preds:
                rdict = v3_usgs["djf_multilsm_4regime"][gkey][pr][reg_key]["rpss"]
                rows_f.append((f"DJF__{gkey}__{pr}", rdict["point"], rdict["ci_lo"], rdict["ci_hi"], rdict["p_one_sided"], rdict["p_two_sided"]))
        for gkey, preds in jja_t3_specs:
            for pr in preds:
                rdict = v3_usgs["jja_multilsm_4regime"][gkey][pr][reg_key]["rpss"]
                rows_f.append((f"JJA__{gkey}__{pr}", rdict["point"], rdict["ci_lo"], rdict["ci_hi"], rdict["p_one_sided"], rdict["p_two_sided"]))
        q1s = v2.bh_fdr([r[4] for r in rows_f])
        q2s = v2.bh_fdr([r[5] for r in rows_f])
        fam = {}
        n_s1, n_s2 = 0, 0
        for i, (lbl, pt, lo, hi, p1, p2) in enumerate(rows_f):
            s1, s2 = bool(q1s[i] < 0.05), bool(q2s[i] < 0.05)
            n_s1 += int(s1); n_s2 += int(s2)
            fam[lbl] = {"rpss": pt, "ci": [lo, hi], "p1": p1, "q1": round(q1s[i], 4), "sig_q1": s1, "p2": p2, "q2": round(q2s[i], 4), "sig_q2": s2}
        t3_fdr[reg_key] = {"m": len(rows_f), "n_survive_q1_05": n_s1, "n_survive_q2_05": n_s2, "cells": fam}
        print(f"  Table 3 BH-FDR ({reg_key}, m={len(rows_f)}): {n_s1} survive 1-sided q<0.05 | {n_s2} survive 2-sided q<0.05")
    results["p1_fdr_nmme_20"] = fdr_20_full
    results["p1_fdr_nmme_24_sensitivity"] = fdr_24_sens
    results["p1_fdr_table3_hydrology"] = t3_fdr

    # =========================================================================
    # P2: NMME RIGOR (Oct ex-CFSv2, 1991-2024 SPEAR, Causal Expanding CV,
    #     Feb->MAM 5-vs-7, Hybrid Rain-to-Flow, Gulf SST Partial & Lagged, Pooling)
    # =========================================================================
    print("\n--- P2: NMME Rigor Diagnostics ---")
    p2: dict[str, Any] = {}

    # P2a: Oct-1 DJF P excluding CFSv2 (6-model & 4-model core) + CFSv2 at Aug/Nov/Oct starts
    oct_ex6 = v3.eval_dynamical_blocked_cv(yrs_42, pack_models(nmme_store, EX_CFSV2_6, 10, (2, 3, 4), "prec", 1, 3), obs_djf_p_day, detrend_xy=False, n_boot=4000, seed=7201)
    oct_ex4 = v3.eval_dynamical_blocked_cv(yrs_42, pack_models(nmme_store, EX_CFSV2_4, 10, (2, 3, 4), "prec", 1, 2), obs_djf_p_day, detrend_xy=False, n_boot=4000, seed=7202)
    oct_ex6_era5 = v3.eval_dynamical_blocked_cv(yrs_42, pack_models(nmme_store, EX_CFSV2_6, 10, (2, 3, 4), "prec", 1, 3), obs_djf_p_era5, detrend_xy=False, n_boot=4000, seed=7203)
    # CFSv2 behavior across Oct, Nov, Aug starts (pre vs post 2011)
    cfsv2_leads = {}
    for ltag, im, lds in [("Oct_L1", 10, (2, 3, 4)), ("Nov_L1", 11, (1, 2, 3)), ("Aug_L2", 8, (4, 5, 6)), ("Feb_MAM", 2, (1, 2, 3))]:
        tmap = obs_mam_p_day if im == 2 else obs_djf_p_day
        tyo = 0 if im == 2 else 1
        pm_c = get_model_seas(nmme_store, "NCEP-CFSv2", im, lds, "prec", tyo)
        pm_n = get_model_seas(nmme_store, "NCEP-CFSv2", im, lds, "nino34", tyo)
        ys = np.array([y for y in range(1983, 2024) if y in pm_c and y in pm_n and y in tmap], int)
        fp = np.array([float(np.mean(pm_c[y])) for y in ys])
        fn = np.array([float(np.mean(pm_n[y])) for y in ys])
        op = np.array([tmap[y] for y in ys])
        m_pre, m_post = ys <= 2011, ys >= 2012
        cfsv2_leads[ltag] = {
            "n": int(len(ys)),
            "r_int_N34_P": round(float(np.corrcoef(fn, fp)[0, 1]), 4),
            "r_fcst_obs": round(float(np.corrcoef(fp, op)[0, 1]), 4),
            "r_pre2011": round(float(np.corrcoef(fp[m_pre], op[m_pre])[0, 1]), 4),
            "r_post2012": round(float(np.corrcoef(fp[m_post], op[m_post])[0, 1]), 4),
        }
    p2["oct_djf_p_ex_cfsv2"] = {
        "6model_exCFSv2_Daymet": strip_priv(oct_ex6),
        "4model_core_exCFSv2_Daymet": strip_priv(oct_ex4),
        "6model_exCFSv2_ERA5": strip_priv(oct_ex6_era5),
        "cfsv2_across_starts": cfsv2_leads,
    }
    print(f"  Oct-1 DJF P Daymet ex-CFSv2: 6-Model EMOS={oct_ex6['emos_mi']['rpss']['point']:+.3f} [{oct_ex6['emos_mi']['rpss']['ci_lo']:+.3f}, {oct_ex6['emos_mi']['rpss']['ci_hi']:+.3f}] (r={oct_ex6['r_ensmean']['r']:+.3f}) | 4-Model={oct_ex4['emos_mi']['rpss']['point']:+.3f}")

    # P2b: Strictly matched 1991-2024 (N=34) May->JJA T2m across ALL 7 models + MME5 + MME7 on ERA5 & Daymet!
    yrs_34 = np.arange(1991, 2025, dtype=np.int64)
    matched_jja_t: dict[str, Any] = {}
    for tname, tmap in [("ERA5_T2m_det", obs_jja_t_era5), ("Daymet_T2m_det", obs_jja_t_day), ("ERA5_T2m_frz", obs_jja_t_era5), ("Daymet_T2m_frz", obs_jja_t_day)]:
        det = tname.endswith("_det")
        sub = {}
        for m in ALL7_MODELS:
            pk = pack_models(nmme_store, [m], 5, (1, 2, 3), "tref", 0, 1)
            r = v3.eval_dynamical_blocked_cv(yrs_34, pk, tmap, detrend_xy=det, n_boot=4000, seed=7220)
            sub[m] = {"n": r["n"], "years": r["years_range"], "r": r["r_ensmean"]["r"],
                      "emos_mi": r["emos_mi"]["rpss"], "emos_homo": r["emos_homo"]["rpss"], "fair": r["empirical_fair"]["ferro_fair_rpss"]}
        for gname, glist in [("MME5_Core", CORE5_MODELS), ("MME7_All", ALL7_MODELS)]:
            pk = pack_models(nmme_store, glist, 5, (1, 2, 3), "tref", 0, 3)
            r = v3.eval_dynamical_blocked_cv(yrs_34, pk, tmap, detrend_xy=det, n_boot=4000, seed=7225)
            sub[gname] = {"n": r["n"], "years": r["years_range"], "r": r["r_ensmean"]["r"],
                          "emos_mi": r["emos_mi"]["rpss"], "emos_homo": r["emos_homo"]["rpss"], "fair": r["empirical_fair"]["ferro_fair_rpss"]}
        matched_jja_t[tname] = sub
    p2["matched_1991_2024_jja_t2m"] = matched_jja_t
    print("  Matched 1991-2024 May->JJA T2m (Detrended EMOS):")
    for m in ALL7_MODELS + ["MME5_Core", "MME7_All"]:
        e_pt = matched_jja_t["ERA5_T2m_det"][m]["emos_mi"]["point"]
        e_sig = "*" if matched_jja_t["ERA5_T2m_det"][m]["emos_mi"]["sig_pos_95"] else ""
        d_pt = matched_jja_t["Daymet_T2m_det"][m]["emos_mi"]["point"]
        d_sig = "*" if matched_jja_t["Daymet_T2m_det"][m]["emos_mi"]["sig_pos_95"] else ""
        print(f"    {m:13s}: ERA5={e_pt:+.3f}{e_sig:1s} (r={matched_jja_t['ERA5_T2m_det'][m]['r']:+.3f}) | Daymet={d_pt:+.3f}{d_sig:1s} (r={matched_jja_t['Daymet_T2m_det'][m]['r']:+.3f})")

    # P2c: Feb->MAM Daymet P single-model breakdown (why GFDL drops 5-model +0.213 to 7-model +0.126) + equal-member pooling
    feb_mam_diag = {}
    for m in ALL7_MODELS:
        d = ndv["Feb_L1_MAM_P_Daymet"].get(m)
        if d:
            feb_mam_diag[m] = {"n": d["n"], "M": d["M_mean"], "r": d["r_ensmean"]["r"], "emos_mi": d["emos_mi"]["rpss"], "fair": d["empirical_fair"]["ferro_fair_rpss"]}
    # Equal-member vs equal-model pooling check for key MME rows
    pooling_sens = {}
    for tag, im, lds, var, tyo, glist, min_m, omap, det in [
        ("Feb_MAM_P_MME5", 2, (1, 2, 3), "prec", 0, CORE5_MODELS, 3, obs_mam_p_day, False),
        ("Feb_MAM_P_MME7", 2, (1, 2, 3), "prec", 0, ALL7_MODELS, 3, obs_mam_p_day, False),
        ("Nov_DJF_P_MME5", 11, (1, 2, 3), "prec", 1, CORE5_MODELS, 3, obs_djf_p_day, False),
        ("Nov_DJF_RO_Hydro3_HCDN6", 11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS, 2, obs_hcdn6_djf, True),
        ("Nov_DJF_RO_Hydro3_East", 11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS, 2, obs_east_djf, True),
    ]:
        pk = pack_models(nmme_store, glist, im, lds, var, tyo, min_m)
        r_eqmod = v3.eval_dynamical_blocked_cv(yrs_42, pk, omap, detrend_xy=det, equal_model_weight=True, n_boot=3000, seed=7240)
        r_eqmem = v3.eval_dynamical_blocked_cv(yrs_42, pk, omap, detrend_xy=det, equal_model_weight=False, n_boot=3000, seed=7241)
        pooling_sens[tag] = {
            "equal_model_emos": r_eqmod["emos_mi"]["rpss"],
            "equal_member_emos": r_eqmem["emos_mi"]["rpss"],
        }
    p2["feb_mam_single_models"] = feb_mam_diag
    p2["equal_model_vs_equal_member_pooling"] = pooling_sens

    # P2d: Strictly causal expanding-window CV (1998-2024) for primary NMME Table 4 rows!
    nmme_causal_exp = {}
    causal_specs = [
        ("Oct_L1_DJF_P_MME6_exCFSv2", 10, (2, 3, 4), "prec", 1, EX_CFSV2_6, 3, obs_djf_p_day, "expanding_const", 1983, 1998),
        ("Nov_L1_DJF_P_MME5", 11, (1, 2, 3), "prec", 1, CORE5_MODELS, 3, obs_djf_p_day, "expanding_const", 1983, 1998),
        ("Nov_L1_DJF_P_MME7", 11, (1, 2, 3), "prec", 1, ALL7_MODELS, 3, obs_djf_p_day, "expanding_const", 1983, 1998),
        ("Feb_L1_MAM_P_MME5", 2, (1, 2, 3), "prec", 0, CORE5_MODELS, 3, obs_mam_p_day, "expanding_const", 1983, 1998),
        ("Feb_L1_MAM_P_MME7", 2, (1, 2, 3), "prec", 0, ALL7_MODELS, 3, obs_mam_p_day, "expanding_const", 1983, 1998),
        ("May_L1_JJA_T_MME7_ERA5_const", 5, (1, 2, 3), "tref", 0, ALL7_MODELS, 3, obs_jja_t_era5, "expanding_const", 1983, 1998),
        ("May_L1_JJA_T_MME7_ERA5_lin", 5, (1, 2, 3), "tref", 0, ALL7_MODELS, 3, obs_jja_t_era5, "expanding_linear", 1983, 1998),
        ("May_L1_JJA_T_SPEAR_ERA5_lin", 5, (1, 2, 3), "tref", 0, ["GFDL-SPEAR"], 1, obs_jja_t_era5, "expanding_linear", 1991, 2001),
        ("May_L1_JJA_T_SPEAR_Daymet_lin", 5, (1, 2, 3), "tref", 0, ["GFDL-SPEAR"], 1, obs_jja_t_day, "expanding_linear", 1991, 2001),
        ("Feb_L1_MAM_T_MME7_ERA5_const", 2, (1, 2, 3), "tref", 0, ALL7_MODELS, 3, obs_mam_t_era5, "expanding_const", 1983, 1998),
        ("Aug_L1_SON_T_MME7_ERA5_const", 8, (1, 2, 3), "tref", 0, ALL7_MODELS, 3, obs_son_t_era5, "expanding_const", 1983, 1998),
        ("Nov_L1_DJF_RO_Hydro3_HCDN6_const", 11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS, 2, obs_hcdn6_djf, "expanding_const", 1983, 1998),
        ("Nov_L1_DJF_RO_Hydro3_HCDN6_lin", 11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS, 2, obs_hcdn6_djf, "expanding_linear", 1983, 1998),
        ("Nov_L1_DJF_RO_Hydro3_East_const", 11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS, 2, obs_east_djf, "expanding_const", 1983, 1998),
        ("Nov_L1_DJF_RO_Hydro3_East_lin", 11, (1, 2, 3), "runoff", 1, HYDRO3_MODELS, 2, obs_east_djf, "expanding_linear", 1983, 1998),
        ("Aug_L2_DJF_RO_Hydro3_HCDN6_const", 8, (4, 5, 6), "runoff", 1, HYDRO3_MODELS, 2, obs_hcdn6_djf, "expanding_const", 1983, 1998),
        ("May_L3_DJF_RO_Hydro2_HCDN6_const", 5, (7, 8, 9), "runoff", 1, SOIL2_MODELS, 2, obs_hcdn6_djf, "expanding_const", 1983, 1998),
        ("Nov_L1_DJF_P2Q_MME7_HCDN6_const", 11, (1, 2, 3), "prec", 1, ALL7_MODELS, 3, obs_hcdn6_djf, "expanding_const", 1983, 1998),
    ]
    print("  Strictly Causal Expanding-Window NMME CV (1998-2024 / SPEAR 2001-2024):")
    for idx_c, (tag, im, lds, var, tyo, glist, min_m, omap, nmode, tstart, test_s) in enumerate(causal_specs):
        pk = pack_models(nmme_store, glist, im, lds, var, tyo, min_m)
        r = eval_nmme_causal_normal_regime(pk, omap, normal_mode=nmode, train_start=tstart, test_start=test_s, test_end=2024, n_boot=4000, seed=7300 + idx_c)
        nmme_causal_exp[tag] = strip_priv(r)
        sig = "*" if r["rpss"]["sig_pos_95"] else ""
        print(f"    {tag:34s}: n={r['n']:2d} RPSS={r['rpss']['point']:+.3f}{sig:1s} [{r['rpss']['ci_lo']:+.3f}, {r['rpss']['ci_hi']:+.3f}]")
    p2["nmme_causal_expanding_cv"] = nmme_causal_exp

    # P2e: Fair Hybrid Rain-to-Flow Benchmark (ASO CPC GMSM Soil + Nov-1 NMME P -> DJF HCDN-6 & East Q)
    aso_cpc_gmsm = {y: wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (8, 9, 10)).get(y - 1, np.nan) for y in range(1983, 2025)}
    hybrid_p2q = {}
    for gname, glist, min_m in [("MME5_NovP", CORE5_MODELS, 3), ("MME7_NovP", ALL7_MODELS, 3), ("Hydro3_NovP", HYDRO3_MODELS, 2)]:
        pk_p = pack_models(nmme_store, glist, 11, (1, 2, 3), "prec", 1, min_m)
        # Equal-model ensemble mean precipitation anomaly series (simple raw equal-model mean; ordinal CV standardizes inside fold!)
        p_mean_map = {y: float(np.mean([float(np.mean(arr)) for _, arr in entries])) for y, entries in pk_p.items()}
        for tname, tmap in [("HCDN6_DJF", obs_hcdn6_djf), ("East_DJF", obs_east_djf)]:
            ys = np.array([y for y in yrs_42 if y in p_mean_map and y in aso_cpc_gmsm and np.isfinite(aso_cpc_gmsm[y]) and y in tmap], int)
            X_hyb = np.column_stack([[aso_cpc_gmsm[y] for y in ys], [p_mean_map[y] for y in ys]])
            X_p = np.column_stack([[p_mean_map[y] for y in ys]])
            yv = np.array([tmap[y] for y in ys], float)
            r_det = v2.evaluate_blocked_cv_v2(ys, X_hyb, yv, regime="detrended_xy", n_boot=4000)
            r_frz = v2.evaluate_blocked_cv_v2(ys, X_hyb, yv, regime="frozen", n_boot=4000)
            r_exp = v2.evaluate_causal_expanding_cv(ys, X_hyb, yv, n_boot=4000)
            r_ponly = v2.evaluate_blocked_cv_v2(ys, X_p, yv, regime="detrended_xy", n_boot=4000)
            hybrid_p2q[f"{gname}__{tname}"] = {
                "p_only_det": r_ponly["rpss"],
                "hybrid_soil_plus_p_det": r_det["rpss"],
                "hybrid_soil_plus_p_frz": r_frz["rpss"],
                "hybrid_soil_plus_p_exp": r_exp["rpss"],
            }
            print(f"  Hybrid ASO CPC Soil + {gname} -> {tname}: P-only={r_ponly['rpss']['point']:+.3f} | Hybrid det={r_det['rpss']['point']:+.3f} [{r_det['rpss']['ci_lo']:+.3f}, {r_det['rpss']['ci_hi']:+.3f}] | exp={r_exp['rpss']['point']:+.3f}")
    p2["fair_hybrid_rain_to_flow"] = hybrid_p2q

    # P2f: Gulf SST Attribution Audit (ENSO-partialed & lagged SON Gulf -> DJF P vs contemporaneous DJF)
    obs_n34_djf = smap(era5_hydro["nino34_C"], "DJF")
    obs_gulf_djf = smap(era5_hydro["gulf_sst_C"], "DJF")
    obs_gulf_son = {y: smap(era5_hydro["gulf_sst_C"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    obs_n34_son = {y: smap(era5_hydro["nino34_C"], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
    ys_g = np.array([y for y in yrs_42 if y in obs_gulf_djf and y in obs_n34_djf and np.isfinite(obs_gulf_son[y])], int)
    gulf_audit: dict[str, Any] = {
        "coordinates": {"ERA5_box": "18-30N, 98-80W (ocean-masked)", "NMME_box": "20-30N, 97-81W (1-deg IRI grid)"},
        "ERA5_obs": {
            "r_DJF_Gulf_DJF_P": v2.bootstrap_corr_ci(ys_g, np.array([obs_gulf_djf[y] for y in ys_g]), np.array([obs_djf_p_era5[y] for y in ys_g]), n_boot=3000, seed=7401),
            "partial_r_DJF_Gulf_DJF_P_given_DJF_N34": v2.partial_corr_ci(ys_g, np.array([obs_gulf_djf[y] for y in ys_g]), np.array([obs_djf_p_era5[y] for y in ys_g]), np.array([obs_n34_djf[y] for y in ys_g]), n_boot=3000, seed=7402),
            "r_SON_Gulf_DJF_P_lagged": v2.bootstrap_corr_ci(ys_g, np.array([obs_gulf_son[y] for y in ys_g]), np.array([obs_djf_p_era5[y] for y in ys_g]), n_boot=3000, seed=7403),
            "partial_r_SON_Gulf_DJF_P_given_SON_N34": v2.partial_corr_ci(ys_g, np.array([obs_gulf_son[y] for y in ys_g]), np.array([obs_djf_p_era5[y] for y in ys_g]), np.array([obs_n34_son[y] for y in ys_g]), n_boot=3000, seed=7404),
            "r_SON_Gulf_DJF_DaymetP_lagged": v2.bootstrap_corr_ci(ys_g, np.array([obs_gulf_son[y] for y in ys_g]), np.array([obs_djf_p_day[y] for y in ys_g]), n_boot=3000, seed=7405),
            "r_DJF_N34_DJF_P": v2.bootstrap_corr_ci(ys_g, np.array([obs_n34_djf[y] for y in ys_g]), np.array([obs_djf_p_era5[y] for y in ys_g]), n_boot=3000, seed=7406),
        },
        "NMME_May_L3_partial": {},
    }
    for m in ALL7_MODELS:
        pm_p = get_model_seas(nmme_store, m, 5, (7, 8, 9), "prec", 1)
        pm_g = get_model_seas(nmme_store, m, 5, (7, 8, 9), "gulf_sst", 1)
        pm_n = get_model_seas(nmme_store, m, 5, (7, 8, 9), "nino34", 1)
        ym = np.array([y for y in yrs_42 if y in pm_p and y in pm_g and y in pm_n], int)
        if len(ym) >= 15:
            fp = np.array([float(np.mean(pm_p[y])) for y in ym])
            fg = np.array([float(np.mean(pm_g[y])) for y in ym])
            fn = np.array([float(np.mean(pm_n[y])) for y in ym])
            gulf_audit["NMME_May_L3_partial"][m] = {
                "r_Gulf_P": round(float(np.corrcoef(fg, fp)[0, 1]), 4),
                "partial_r_Gulf_P_given_N34": v2.partial_corr_ci(ym, fg, fp, fn, n_boot=3000, seed=7410),
            }
    p2["gulf_sst_attribution"] = gulf_audit
    print(f"  Gulf SST ERA5: DJF r={gulf_audit['ERA5_obs']['r_DJF_Gulf_DJF_P']['r']:+.3f} (partial|N34={gulf_audit['ERA5_obs']['partial_r_DJF_Gulf_DJF_P_given_DJF_N34']['r']:+.3f}) | Lagged SON->DJF P r={gulf_audit['ERA5_obs']['r_SON_Gulf_DJF_P_lagged']['r']:+.3f} (partial|N34={gulf_audit['ERA5_obs']['partial_r_SON_Gulf_DJF_P_given_SON_N34']['r']:+.3f})")
    results["p2_nmme_rigor"] = p2

    # =========================================================================
    # P3: SUMMER LEAVE-FRENCH-BROAD-OUT, ERA5 JJA TOTAL RUNOFF, COMPOUND CHECK,
    #     AND ANOMALY-COMPOSITING SENSITIVITY
    # =========================================================================
    print("\n--- P3: Summer French Broad Specificity & ERA5 JJA Total Runoff ---")
    p3: dict[str, Any] = {}

    def eval_jja_target(ymap: dict[int, float]) -> dict[str, Any]:
        out = {}
        for pname, xmap in [
            ("ERA5_Soil", mam_era5_soil_jja),
            ("CPC_GMSM_Soil", mam_cpc_gmsm_jja),
            ("CPC_Div_Soil", mam_cpc_div_jja),
            ("MarApr_CPC_GMSM", marapr_cpc_gmsm_jja),
        ]:
            ys = np.array([y for y in yrs_42 if y in ymap and y in xmap and np.isfinite(xmap[y])], int)
            X = np.column_stack([[xmap[y] for y in ys]])
            yv = np.array([ymap[y] for y in ys], float)
            out[pname] = {
                "n": int(len(ys)),
                "det": v2.evaluate_blocked_cv_v2(ys, X, yv, regime="detrended_xy", n_boot=4000)["rpss"],
                "frz": v2.evaluate_blocked_cv_v2(ys, X, yv, regime="frozen", n_boot=4000)["rpss"],
                "exp": v2.evaluate_causal_expanding_cv(ys, X, yv, n_boot=4000)["rpss"],
            }
        return out

    # Also add Lagged MAM Q for East-3 and All-7
    for tname, col in [("East3_HCDN_noFB", "r_east3_hcdn_aw_mm_day"), ("All7_HCDN_noFB", "r_all7_hcdn_avail_aw_mm_day")]:
        ymap = smap(usgs[col], "JJA")
        lag_q = smap(usgs[col], "MAM")
        res_t = eval_jja_target(ymap)
        ys = np.array([y for y in yrs_42 if y in ymap and y in lag_q], int)
        X = np.column_stack([[lag_q[y] for y in ys]])
        yv = np.array([ymap[y] for y in ys], float)
        res_t["Lagged_MAM_Q"] = {
            "n": int(len(ys)),
            "det": v2.evaluate_blocked_cv_v2(ys, X, yv, regime="detrended_xy", n_boot=4000)["rpss"],
            "frz": v2.evaluate_blocked_cv_v2(ys, X, yv, regime="frozen", n_boot=4000)["rpss"],
            "exp": v2.evaluate_causal_expanding_cv(ys, X, yv, n_boot=4000)["rpss"],
        }
        p3[tname] = res_t
        print(f"  {tname:18s}: CPC GMSM det={res_t['CPC_GMSM_Soil']['det']['point']:+.3f} [{res_t['CPC_GMSM_Soil']['det']['ci_lo']:+.3f}, {res_t['CPC_GMSM_Soil']['det']['ci_hi']:+.3f}] | MarApr={res_t['MarApr_CPC_GMSM']['det']['point']:+.3f} | Exp={res_t['CPC_GMSM_Soil']['exp']['point']:+.3f}")

    # Exact HUC-06 & Box ERA5 JJA Total Runoff vs Subsurface RO (apples-to-apples test!)
    p3["ERA5_Box_JJA_TotalRO"] = eval_jja_target(smap(era5_hydro["ro_tot_mm_day"], "JJA"))
    p3["ERA5_HUC06_JJA_TotalRO"] = eval_jja_target(smap(era5_hydro["huc06_ro_tot_mm_day"], "JJA"))
    # Also exact HUC-06 soil -> HUC-06 JJA Total RO
    ys_h = yrs_42
    X_h = np.column_stack([[mam_era5_huc06_soil_jja[y] for y in ys_h]])
    yv_h = np.array([smap(era5_hydro["huc06_ro_tot_mm_day"], "JJA")[y] for y in ys_h], float)
    p3["ERA5_HUC06_JJA_TotalRO"]["ERA5_HUC06_Soil"] = {
        "det": v2.evaluate_blocked_cv_v2(ys_h, X_h, yv_h, regime="detrended_xy", n_boot=4000)["rpss"],
        "frz": v2.evaluate_blocked_cv_v2(ys_h, X_h, yv_h, regime="frozen", n_boot=4000)["rpss"],
        "exp": v2.evaluate_causal_expanding_cv(ys_h, X_h, yv_h, n_boot=4000)["rpss"],
    }
    print(f"  ERA5 JJA Total RO: Box ERA5-soil={p3['ERA5_Box_JJA_TotalRO']['ERA5_Soil']['det']['point']:+.3f} (CPC={p3['ERA5_Box_JJA_TotalRO']['CPC_GMSM_Soil']['det']['point']:+.3f}) | HUC-06 HUC06-soil={p3['ERA5_HUC06_JJA_TotalRO']['ERA5_HUC06_Soil']['det']['point']:+.3f} (CPC={p3['ERA5_HUC06_JJA_TotalRO']['CPC_GMSM_Soil']['det']['point']:+.3f})")

    # Optional R3-M3 compound summer check: French Broad CPC soil + detrended GFDL-SPEAR T2m (1991-2024)
    fb_ys = np.array([y for y in range(1991, 2025) if y in obs_fb_jja and y in mam_cpc_gmsm_jja], int)
    fb_cv = v2.evaluate_blocked_cv_v2(fb_ys, np.column_stack([[mam_cpc_gmsm_jja[y] for y in fb_ys]]), np.array([obs_fb_jja[y] for y in fb_ys]), regime="detrended_xy", n_boot=4000)
    spear_cv = v3.eval_dynamical_blocked_cv(fb_ys, pack_models(nmme_store, ["GFDL-SPEAR"], 5, (1, 2, 3), "tref", 0, 1), obs_jja_t_era5, detrend_xy=True, n_boot=4000, seed=7450)
    y_comp_fb = ((np.array(fb_cv["oof_y"], int) == 0) & (spear_cv["_oof_y_true"] == 2)).astype(int)
    p_comp_fb = np.array(fb_cv["oof_proba"])[:, 0] * spear_cv["_oof_proba_mi"][:, 2]
    bs_fb = (p_comp_fb - y_comp_fb) ** 2
    br_fb = (float(np.mean(y_comp_fb)) - y_comp_fb) ** 2
    rng_fb = np.random.default_rng(7455)
    idx_fb = v2.gap_respecting_block_indices(fb_ys, 2, 5000, rng_fb)
    bss_fb_pt = 1.0 - float(np.mean(bs_fb)) / max(float(np.mean(br_fb)), 1e-12)
    bss_fb_b = 1.0 - np.mean(bs_fb[idx_fb], axis=1) / np.maximum(np.mean(br_fb[idx_fb], axis=1), 1e-12)
    p3["compound_jja_FrenchBroad_plus_SPEAR_1991_2024"] = {
        "n": int(len(fb_ys)), "n_events": int(np.sum(y_comp_fb)), "event_rate": round(float(np.mean(y_comp_fb)), 4),
        "bss_point": round(bss_fb_pt, 4),
        "bss_ci_lo": round(float(np.percentile(bss_fb_b, 2.5)), 4),
        "bss_ci_hi": round(float(np.percentile(bss_fb_b, 97.5)), 4),
        "sig_pos_95": bool(np.percentile(bss_fb_b, 2.5) > 0.0),
    }
    print(f"  Compound JJA (French Broad CPC Soil + GFDL-SPEAR T2m, 1991-2024): n_ev={int(np.sum(y_comp_fb))}/{len(fb_ys)}, BSS={bss_fb_pt:+.3f} [{np.percentile(bss_fb_b,2.5):+.3f}, {np.percentile(bss_fb_b,97.5):+.3f}]")

    # Raw-depth available-area vs standardized-anomaly compositing sensitivity (R1-M4)
    anom_sens = {}
    for cname, ids, seas, xmaps in [
        ("HCDN6_DJF_ONI_CPC", hcdn6_ids, "DJF", [son_oni, son_cpc_gmsm]),
        ("All8_DJF_ONI_CPC", all8_ids, "DJF", [son_oni, son_cpc_gmsm]),
        ("All8_JJA_CPC", all8_ids, "JJA", [mam_cpc_gmsm_jja]),
    ]:
        amap = make_std_anom_seasonal(ids, seas)
        X = np.column_stack([[xm[y] for y in yrs_42] for xm in xmaps])
        yv = np.array([amap[y] for y in yrs_42], float)
        anom_sens[cname] = v2.evaluate_blocked_cv_v2(yrs_42, X, yv, regime="detrended_xy", n_boot=3000)["rpss"]
    p3["standardized_anomaly_compositing_sensitivity"] = anom_sens
    p3["basin_area_shares"] = {
        "all8_sqmi": 5690.0, "hcdn6_sqmi": 3430.0, "east3_hcdn_sqmi": 1899.0, "french_broad_sqmi": 1858.0,
        "true_tva_watershed_sqmi": 40900.0, "coarse_1deg_huc06_mask_sqmi": 35976.0,
        "all8_pct_true_tva": round(100.0 * 5690.0 / 40900.0, 2),
        "all8_pct_1deg_huc06": round(100.0 * 5690.0 / 35976.0, 2),
        "hcdn6_pct_true_tva": round(100.0 * 3430.0 / 40900.0, 2),
        "hcdn6_pct_1deg_huc06": round(100.0 * 3430.0 / 35976.0, 2),
        "french_broad_pct_all8": round(100.0 * 1858.0 / 5690.0, 2),
        "french_broad_pct_east": round(100.0 * 1858.0 / (1474 + 1858 + 106 + 319), 2),
    }
    results["p3_summer_and_spatial"] = p3

    # =========================================================================
    # P4: ERA5 WATER-BUDGET CLOSURE, SYMMETRIC FIG. 5b, CAUSAL ADAPTIVE NORMALS
    # =========================================================================
    print("\n--- P4: ERA5 Water-Budget Closure, Symmetric Fig. 5b & Causal Adaptive Normals ---")
    p4: dict[str, Any] = {}

    # P4a: ERA5 vs CPC seasonal water-budget closure (1983-2007 vs 2009-2023 + post-2007 ASCAT breakpoint)
    # ERA5 soil depths: swvl2=210 mm (7-28cm), swvl3=720 mm (28-100cm), sw23=mean(swvl2,swvl3) approx 930 mm, swvl4=1890 mm (100-289cm)
    # Storage change across DJF (Nov -> Feb) and SON (Aug -> Nov) in mm/day (90 days):
    def era5_budget(prefix: str, e_end: int = 2007, l_start: int = 2009, l_end: int = 2023) -> dict[str, Any]:
        p_col = "tp_mm_day" if prefix == "box" else "huc06_tp_mm_day"
        r_col = "ro_tot_mm_day" if prefix == "box" else "huc06_ro_tot_mm_day"
        sro_col = "sro_mm_day" if prefix == "box" else "huc06_sro_mm_day"
        ssro_col = "ssro_mm_day" if prefix == "box" else "huc06_ssro_mm_day"
        sw23_col = "sw23_tva" if prefix == "box" else "huc06_sw23"
        sw4_col = "sw4_tva" if prefix == "box" else "huc06_sw4"

        def _era_stats(dmap: dict[int, float]) -> dict[str, float]:
            ev = [dmap[y] for y in range(1983, e_end + 1) if y in dmap]
            lv = [dmap[y] for y in range(l_start, l_end + 1) if y in dmap]
            me, ml = float(np.mean(ev)), float(np.mean(lv))
            return {"early": round(me, 4), "late": round(ml, 4), "diff": round(ml - me, 4),
                    "pct": round(100.0 * (ml - me) / abs(me), 2) if abs(me) > 1e-9 else None}

        djf_p = smap(era5_hydro[p_col], "DJF")
        djf_r = smap(era5_hydro[r_col], "DJF")
        djf_sro = smap(era5_hydro[sro_col], "DJF")
        djf_ssro = smap(era5_hydro[ssro_col], "DJF")
        son_p = {y: smap(era5_hydro[p_col], "SON").get(y - 1) for y in range(1983, 2025) if (y - 1) in smap(era5_hydro[p_col], "SON")}
        son_r = {y: smap(era5_hydro[r_col], "SON").get(y - 1) for y in range(1983, 2025) if (y - 1) in smap(era5_hydro[r_col], "SON")}
        son_sw23 = {y: smap(era5_hydro[sw23_col], "SON").get(y - 1) for y in range(1983, 2025) if (y - 1) in smap(era5_hydro[sw23_col], "SON")}
        djf_sw23 = smap(era5_hydro[sw23_col], "DJF")
        # Approximate total root+deep column storage S_mm = 930*sw23 + 1890*sw4 (7-289 cm; top 0-7cm is only 70 mm)
        # Seasonal dS/dt during DJF = (S_Feb(y) - S_Nov(y-1)) / 90.25 [mm/day]
        djf_ds = {}
        son_ds = {}
        for y in range(1983, 2025):
            if (y, 2) in era5_hydro[sw23_col] and (y - 1, 11) in era5_hydro[sw23_col]:
                s_feb = 930.0 * era5_hydro[sw23_col][(y, 2)] + 1890.0 * era5_hydro[sw4_col][(y, 2)]
                s_nov = 930.0 * era5_hydro[sw23_col][(y - 1, 11)] + 1890.0 * era5_hydro[sw4_col][(y - 1, 11)]
                djf_ds[y] = (s_feb - s_nov) / 90.25
            if (y - 1, 11) in era5_hydro[sw23_col] and (y - 1, 8) in era5_hydro[sw23_col]:
                s_nov = 930.0 * era5_hydro[sw23_col][(y - 1, 11)] + 1890.0 * era5_hydro[sw4_col][(y - 1, 11)]
                s_aug = 930.0 * era5_hydro[sw23_col][(y - 1, 8)] + 1890.0 * era5_hydro[sw4_col][(y - 1, 8)]
                son_ds[y] = (s_nov - s_aug) / 91.0
        djf_resid = {y: djf_p[y] - djf_r[y] - djf_ds[y] for y in djf_p if y in djf_r and y in djf_ds}
        son_resid = {y: son_p[y] - son_r[y] - son_ds[y] for y in son_p if y in son_r and y in son_ds}
        return {
            "DJF_P": _era_stats(djf_p), "DJF_R_tot": _era_stats(djf_r),
            "DJF_R_sro": _era_stats(djf_sro), "DJF_R_ssro": _era_stats(djf_ssro),
            "DJF_dS_7_289cm": _era_stats(djf_ds), "DJF_implied_ET_plus_LDAS_sink": _era_stats(djf_resid),
            "SON_P": _era_stats(son_p), "SON_R_tot": _era_stats(son_r),
            "SON_sw23": _era_stats(son_sw23), "DJF_sw23": _era_stats(djf_sw23),
            "SON_dS_7_289cm": _era_stats(son_ds), "SON_implied_ET_plus_LDAS_sink": _era_stats(son_resid),
        }

    # CPC Climate Division closed water budget for direct side-by-side contrast!
    def cpc_budget(e_end: int = 2007, l_start: int = 2009, l_end: int = 2023) -> dict[str, Any]:
        def _st(dmap):
            ev = [dmap[y] for y in range(1983, e_end + 1) if y in dmap]
            lv = [dmap[y] for y in range(l_start, l_end + 1) if y in dmap]
            me, ml = float(np.mean(ev)), float(np.mean(lv))
            return {"early": round(me, 4), "late": round(ml, 4), "diff": round(ml - me, 4), "pct": round(100.0 * (ml - me) / abs(me), 2)}
        djf_p = smap(cpc_hydro["cpc_div_precip_mm_day"], "DJF")
        djf_et = smap(cpc_hydro["cpc_div_et_mm_day"], "DJF")
        djf_r = smap(cpc_hydro["cpc_div_runoff_mm_day"], "DJF")
        djf_ds = {y: (cpc_hydro["cpc_div_soilw_mm"][(y, 2)] - cpc_hydro["cpc_div_soilw_mm"][(y - 1, 11)]) / 90.25
                  for y in range(1983, 2025) if (y, 2) in cpc_hydro["cpc_div_soilw_mm"] and (y - 1, 11) in cpc_hydro["cpc_div_soilw_mm"]}
        son_p = {y: smap(cpc_hydro["cpc_div_precip_mm_day"], "SON")[y - 1] for y in range(1983, 2025) if (y - 1) in smap(cpc_hydro["cpc_div_precip_mm_day"], "SON")}
        son_et = {y: smap(cpc_hydro["cpc_div_et_mm_day"], "SON")[y - 1] for y in range(1983, 2025) if (y - 1) in smap(cpc_hydro["cpc_div_et_mm_day"], "SON")}
        son_r = {y: smap(cpc_hydro["cpc_div_runoff_mm_day"], "SON")[y - 1] for y in range(1983, 2025) if (y - 1) in smap(cpc_hydro["cpc_div_runoff_mm_day"], "SON")}
        return {"DJF_P": _st(djf_p), "DJF_ET": _st(djf_et), "DJF_R": _st(djf_r), "DJF_dS": _st(djf_ds),
                "SON_P": _st(son_p), "SON_ET": _st(son_et), "SON_R": _st(son_r)}

    p4["water_budget_closure"] = {
        "ERA5_Box_1983_2007_vs_2009_2023": era5_budget("box", 2007, 2009, 2023),
        "ERA5_HUC06_1983_2007_vs_2009_2023": era5_budget("huc06", 2007, 2009, 2023),
        "ERA5_Box_pre_vs_post_2007_ASCAT": era5_budget("box", 2006, 2007, 2023),
        "CPC_Div_1983_2007_vs_2009_2023": cpc_budget(2007, 2009, 2023),
    }
    eb = p4["water_budget_closure"]["ERA5_Box_1983_2007_vs_2009_2023"]
    cb = p4["water_budget_closure"]["CPC_Div_1983_2007_vs_2009_2023"]
    print(f"  Water Budget DJF (Box): ERA5 dP={eb['DJF_P']['diff']:+.3f}, dR={eb['DJF_R_tot']['diff']:+.3f}, d(dS)={eb['DJF_dS_7_289cm']['diff']:+.3f} => implied d(ET+LDAS_sink)={eb['DJF_implied_ET_plus_LDAS_sink']['diff']:+.3f} mm/d")
    print(f"  Water Budget DJF (CPC): CPC  dP={cb['DJF_P']['diff']:+.3f}, dR={cb['DJF_R']['diff']:+.3f}, dET={cb['DJF_ET']['diff']:+.3f}, d(dS)={cb['DJF_dS']['diff']:+.3f} mm/d")

    # P4b: Symmetric Prospective 2009-2023 Shootout (Frozen / Roll-25 / Causal Expanding Linear + 95% CIs)
    sym_prosp: dict[str, Any] = {}
    yv_h6 = np.array([obs_hcdn6_djf[y] for y in yrs_42], float)
    stat_sys = {
        "ONI_ERA5_Soil": np.column_stack([[son_oni[y] for y in yrs_42], [son_era5_soil[y] for y in yrs_42]]),
        "ONI_CPC_Soil": np.column_stack([[son_oni[y] for y in yrs_42], [son_cpc_gmsm[y] for y in yrs_42]]),
        "ONI_Q": np.column_stack([[son_oni[y] for y in yrs_42], [son_hcdn6_q[y] for y in yrs_42]]),
        "ONI_Q_CPC": np.column_stack([[son_oni[y] for y in yrs_42], [son_hcdn6_q[y] for y in yrs_42], [son_cpc_gmsm[y] for y in yrs_42]]),
    }
    for sname, Xm in stat_sys.items():
        sym_prosp[sname] = {}
        for rname, nmode, mmode in [("frozen", "frozen", "frozen"), ("rolling25", "rolling", "rolling"), ("causal_expanding_linear", "expanding_linear", "expanding")]:
            r = v2.evaluate_prospective_normal_regime(yrs_42, Xm, yv_h6, normal_mode=nmode, model_mode=mmode, model_kind="ordinal", window_years=25, n_boot=5000)
            sym_prosp[sname][rname] = {
                "rpss": r["rpss"], "rps_mean": r["rps_mean"], "rps_ref_mean": r["rps_ref_mean"],
                "test_class_counts": r["test_class_counts"], "hit": r["hit"], "heidke": r["heidke"],
            }
    pk_h3_nov = pack_models(nmme_store, HYDRO3_MODELS, 11, (1, 2, 3), "runoff", 1, 2)
    sym_prosp["Nov1_NMME_Coupled3_RO"] = {}
    for rname, nmode in [("frozen", "frozen"), ("rolling25", "rolling25"), ("causal_expanding_linear", "expanding_linear")]:
        r = eval_nmme_causal_normal_regime(pk_h3_nov, obs_hcdn6_djf, normal_mode=nmode, test_start=2009, test_end=2023, n_boot=5000, seed=7510)
        sym_prosp["Nov1_NMME_Coupled3_RO"][rname] = {
            "rpss": r["rpss"], "rps_mean": r["rps_mean"], "rps_ref_mean": r["rps_ref_mean"],
            "test_class_counts": r["test_class_counts"], "hit": r["hit"], "heidke": r["heidke"],
        }
    p4["symmetric_prospective_2009_2023_hcdn6"] = sym_prosp
    print("  Symmetric Prospective 2009-2023 (HCDN-6 DJF):")
    for sname, sdict in sym_prosp.items():
        print(f"    {sname:22s}: Frz={sdict['frozen']['rpss']['point']:+.3f} [{sdict['frozen']['rpss']['ci_lo']:+.3f},{sdict['frozen']['rpss']['ci_hi']:+.3f}] | "
              f"R25={sdict['rolling25']['rpss']['point']:+.3f} [{sdict['rolling25']['rpss']['ci_lo']:+.3f},{sdict['rolling25']['rpss']['ci_hi']:+.3f}] | "
              f"Lin={sdict['causal_expanding_linear']['rpss']['point']:+.3f} [{sdict['causal_expanding_linear']['rpss']['ci_lo']:+.3f},{sdict['causal_expanding_linear']['rpss']['ci_hi']:+.3f}]")

    # P4c: Table 5 Lead-0 Decomposition (exact RPS, RPS_ref, REL/RES, CIs) + Causal Adaptive Normals on NMME T2m!
    lead0_decomp: dict[str, Any] = {}
    for tname, tmap, xmap in [
        ("ERA5_DJF_NAO_T2m_Lead0", obs_djf_t_era5, djf_nao),
        ("Daymet_DJF_NAO_T2m_Lead0", obs_djf_t_day, djf_nao),
        ("ERA5_DJF_ONI_P_Lead1", obs_djf_p_era5, son_oni),
        ("Daymet_DJF_ONI_P_Lead1", obs_djf_p_day, son_oni),
    ]:
        Xm = np.column_stack([[xmap[y] for y in yrs_42]])
        yv = np.array([tmap[y] for y in yrs_42], float)
        sub = {}
        for rname, nmode, mmode in [("frozen", "frozen", "frozen"), ("rolling25", "rolling", "rolling"), ("causal_expanding_linear", "expanding_linear", "expanding")]:
            r = v2.evaluate_prospective_normal_regime(yrs_42, Xm, yv, normal_mode=nmode, model_mode=mmode, model_kind="ordinal", window_years=25, n_boot=5000)
            sub[rname] = {
                "n": r["n"], "rpss": r["rpss"], "bss_multi": r["bss_multi"],
                "rps_mean": r["rps_mean"], "rps_ref_mean": r["rps_ref_mean"],
                "hit": r["hit"], "heidke": r["heidke"], "test_class_counts": r["test_class_counts"],
                "murphy_low": r["murphy_low"], "murphy_high": r["murphy_high"],
            }
        lead0_decomp[tname] = sub
    p4["table5_decomposition_with_cis"] = lead0_decomp
    e_r25 = lead0_decomp["ERA5_DJF_NAO_T2m_Lead0"]["rolling25"]
    e_lin = lead0_decomp["ERA5_DJF_NAO_T2m_Lead0"]["causal_expanding_linear"]
    print(f"  Table 5 ERA5 Lead-0 T2m decomp: Roll-25 RPS={e_r25['rps_mean']:.4f}/Ref={e_r25['rps_ref_mean']:.4f} (RPSS={e_r25['rpss']['point']:+.3f} [{e_r25['rpss']['ci_lo']:+.3f},{e_r25['rpss']['ci_hi']:+.3f}], counts={e_r25['test_class_counts']}) vs "
          f"Causal Lin RPS={e_lin['rps_mean']:.4f}/Ref={e_lin['rps_ref_mean']:.4f} (RPSS={e_lin['rpss']['point']:+.3f} [{e_lin['rpss']['ci_lo']:+.3f},{e_lin['rpss']['ci_hi']:+.3f}], counts={e_lin['test_class_counts']})")

    # Genuine CAUSAL seasonal dynamical T2m adaptive-normal test: May->JJA GFDL-SPEAR & 7-Model NMME T2m!
    causal_t2m_adapt: dict[str, Any] = {}
    pk_spear_jja = pack_models(nmme_store, ["GFDL-SPEAR"], 5, (1, 2, 3), "tref", 0, 1)
    pk_mme7_jja = pack_models(nmme_store, ALL7_MODELS, 5, (1, 2, 3), "tref", 0, 3)
    for label, pk, tmap, tstart, test_s, test_e in [
        ("SPEAR_JJA_ERA5_2009_2023", pk_spear_jja, obs_jja_t_era5, 1991, 2009, 2023),
        ("SPEAR_JJA_Daymet_2009_2023", pk_spear_jja, obs_jja_t_day, 1991, 2009, 2023),
        ("SPEAR_JJA_ERA5_2001_2024", pk_spear_jja, obs_jja_t_era5, 1991, 2001, 2024),
        ("MME7_JJA_ERA5_2009_2023", pk_mme7_jja, obs_jja_t_era5, 1983, 2009, 2023),
        ("MME7_JJA_Daymet_2009_2023", pk_mme7_jja, obs_jja_t_day, 1983, 2009, 2023),
        ("MME7_JJA_ERA5_1998_2024", pk_mme7_jja, obs_jja_t_era5, 1983, 1998, 2024),
    ]:
        sub = {}
        for rname, nmode in [("frozen", "frozen"), ("rolling25", "rolling25"), ("causal_expanding_linear", "expanding_linear")]:
            r = eval_nmme_causal_normal_regime(pk, tmap, normal_mode=nmode, train_start=tstart, train_end_frozen=2007 if test_s == 2009 else test_s - 2, test_start=test_s, test_end=test_e, n_boot=5000, seed=7600)
            sub[rname] = {
                "n": r["n"], "years": r["years_range"], "rpss": r["rpss"], "bss_multi": r["bss_multi"],
                "rps_mean": r["rps_mean"], "rps_ref_mean": r["rps_ref_mean"],
                "hit": r["hit"], "heidke": r["heidke"], "test_class_counts": r["test_class_counts"],
            }
        causal_t2m_adapt[label] = sub
        print(f"  Causal {label:26s}: Frz={sub['frozen']['rpss']['point']:+.3f} (cnt={sub['frozen']['test_class_counts']}) | "
              f"R25={sub['rolling25']['rpss']['point']:+.3f} (cnt={sub['rolling25']['test_class_counts']}) | "
              f"Lin={sub['causal_expanding_linear']['rpss']['point']:+.3f} [{sub['causal_expanding_linear']['rpss']['ci_lo']:+.3f},{sub['causal_expanding_linear']['rpss']['ci_hi']:+.3f}] (cnt={sub['causal_expanding_linear']['test_class_counts']})")
    p4["causal_dynamical_t2m_adaptive_normals"] = causal_t2m_adapt
    results["p4_drift_and_adaptive_normals"] = p4

    # =========================================================================
    # P6/P7: SYNCED SUPPLEMENT TEXT S2 L/K AUDIT, ACF + STATIONARY BOOTSTRAP,
    #        EXACT REV STRICTLY-POSITIVE C/L RANGES, & FIG. 3a BIN COUNTS
    # =========================================================================
    print("\n--- P6/P7: Text S2 Sync, ACF/Stationary Bootstrap, REV C/L Ranges & Fig. 3a Bin Counts ---")
    p7: dict[str, Any] = {}

    # Synced Text S2 L={1..5} & K={4..7} audit on exact v3/v6 HCDN-6 series
    s2_sync = {}
    for pname, Xm in [
        ("ONI_ERA5_Soil", stat_sys["ONI_ERA5_Soil"]),
        ("ONI_CPC_Soil", stat_sys["ONI_CPC_Soil"]),
        ("ONI_Q", stat_sys["ONI_Q"]),
    ]:
        by_L = {}
        for L in (1, 2, 3, 4, 5):
            r = v2.evaluate_blocked_cv_v2(yrs_42, Xm, yv_h6, regime="detrended_xy", n_folds=5, block_len=L, n_boot=5000)
            by_L[f"L{L}"] = r["rpss"]
        by_K = {}
        for K in (4, 5, 6, 7):
            r = v2.evaluate_blocked_cv_v2(yrs_42, Xm, yv_h6, regime="detrended_xy", n_folds=K, block_len=2, n_boot=5000)
            by_K[f"K{K}"] = r["rpss"]
        s2_sync[pname] = {"block_length_L": by_L, "fold_count_K": by_K}
    p7["text_s2_synced_LK_audit"] = s2_sync
    print("  Synced Text S2 (K=5, L=2):", {k: v["block_length_L"]["L2"]["point"] for k, v in s2_sync.items()})

    # Lag-1..5 ACF + Stationary & Circular Block Bootstrap on primary HCDN-6 full-record (det & frz) + 2009-2023 prospective
    boot_audit = {}
    for pname, Xm in [("ONI_CPC_Soil", stat_sys["ONI_CPC_Soil"]), ("ONI_ERA5_Soil", stat_sys["ONI_ERA5_Soil"]), ("ONI_Q", stat_sys["ONI_Q"])]:
        for reg in ("detrended_xy", "frozen"):
            rc = v2.evaluate_blocked_cv_v2(yrs_42, Xm, yv_h6, regime=reg, n_boot=1000)
            boot_audit[f"Full42_{pname}_{reg}"] = rps_acf_and_stationary_boot(
                np.array(rc["oof_years"], int), np.array(rc["oof_y"], int), np.array(rc["oof_proba"], float), n_boot=5000, seed=7701
            )
    # Also prospective 2009-2023 Frozen CPC Soil & Roll-25 ONI+Q
    for label, Xm, nmode, mmode in [
        ("Prosp15_ONI_CPC_Soil_frozen", stat_sys["ONI_CPC_Soil"], "frozen", "frozen"),
        ("Prosp15_ONI_Q_roll25", stat_sys["ONI_Q"], "rolling", "rolling"),
    ]:
        # Reconstruct OOF predictions for the 15 prospective years
        yr_f = yrs_42.astype(float)
        te_y, te_p, te_yr = [], [], []
        for i, ty in enumerate(yrs_42):
            if ty < 2009 or ty > 2023:
                continue
            mask = (yrs_42 <= 2007) if nmode == "frozen" else ((yrs_42 >= ty - 26) & (yrs_42 <= ty - 2))
            ya_s = yv_h6 - float(np.mean(yv_h6[mask]))
            q1, q2 = np.percentile(ya_s[mask], [100.0 / 3.0, 200.0 / 3.0])
            yl_s = np.where(ya_s < q1, 0, np.where(ya_s > q2, 2, 1))
            pi = v2.fit_predict_ordinal_logistic(yrs_42[mask], Xm[mask], yl_s[mask], Xm[i : i + 1], purge_years=1)[0]
            te_yr.append(int(ty)); te_y.append(int(yl_s[i])); te_p.append(pi)
        boot_audit[label] = rps_acf_and_stationary_boot(np.array(te_yr), np.array(te_y), np.array(te_p), n_boot=5000, seed=7720)
    p7["acf_and_stationary_bootstrap"] = boot_audit
    for k, v in boot_audit.items():
        print(f"  ACF/Boot {k:32s}: pt={v['rpss_point']:+.3f} acf1={v['rps_diff_acf']['lag1']} | nonwrapL2=[{v['nonwrap_mbb']['L2']['ci_lo']:+.3f},{v['nonwrap_mbb']['L2']['ci_hi']:+.3f}] | statL2=[{v['stationary_bb']['L2']['ci_lo']:+.3f},{v['stationary_bb']['L2']['ci_hi']:+.3f}] | circL3=[{v['circular_bb']['L3']['ci_lo']:+.3f},{v['circular_bb']['L3']['ci_hi']:+.3f}]")

    # Exact strictly-positive 95% REV C/L ranges + Fig. 3a reliability bin counts from v3 JSON!
    rev_cl = {}
    for k, rd in v3_sum["c9_bootstrapped_rev_and_3cat"].items():
        if k in ("HCDN6_ONI_CPC_Soil_det", "HCDN6_ONI_ERA5_Soil_det", "HCDN6_ONI_Q_det", "HCDN6_Nov1_NMME_Hydro3_det", "HCDN6_Nov1_NMME_P2Q_det"):
            dry = rd["dry_rev"]
            wet = rd["wet_rev"]
            cl = dry["cl_grid"]
            dry_pos = [c for c, lo in zip(cl, dry["ci_lo"]) if lo > 0.0]
            wet_pos = [c for c, lo in zip(cl, wet["ci_lo"]) if lo > 0.0]
            rev_cl[k] = {
                "dry_iREV": dry["integrated_pos_rev"], "dry_iREV_ci": dry["integrated_pos_rev_ci"],
                "dry_strictly_pos_CL": dry_pos, "dry_sig_pos_cl_range": dry["sig_pos_cl_range"],
                "wet_iREV": wet["integrated_pos_rev"], "wet_iREV_ci": wet["integrated_pos_rev_ci"],
                "wet_strictly_pos_CL": wet_pos, "wet_sig_pos_cl_range": wet["sig_pos_cl_range"],
                "murphy_dry_bins": rd["murphy_dry"]["bins"],
                "reservoir_3cat": rd["reservoir_3cat"],
            }
            print(f"  REV {k:28s}: dry iREV={dry['integrated_pos_rev']:+.3f} (strict CI>0 C/L={dry['sig_pos_cl_range']}) | wet iREV={wet['integrated_pos_rev']:+.3f} (strict CI>0 C/L={wet['sig_pos_cl_range']})")
    p7["rev_strict_cl_ranges_and_fig3a_bins"] = rev_cl
    results["p7_si_and_robustness"] = p7

    results["metadata"]["elapsed_sec"] = round(time.time() - t0, 1)
    out_path = OUT_DIR / "v7_r1_addendum.json"
    out_path.write_text(json.dumps(strip_priv(results), indent=2))
    print(f"\nDONE! Wrote {out_path} in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
