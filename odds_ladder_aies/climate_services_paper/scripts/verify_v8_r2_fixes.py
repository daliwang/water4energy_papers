#!/usr/bin/env python3
"""Focused R2 (v8) local-CPU verification addendum addressing all five blind v7 priorities (R2-P1..P5).

Non-destructive: reads existing `data_staged/` + `results_v3/`, writes only:
  - `data_staged/cpc_tva_monthly_gw_w30_1980_2025.csv` (exact NOAA CPC `g` + end-of-month `w30`)
  - `results_v8/v8_r2_addendum.json`
Leaves `v1`..`v7` files and existing CSVs completely untouched.
"""
from __future__ import annotations

import calendar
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

import fetch_cpc_land_reanalysis as fc
import verify_v2_mac_revision as v2
import verify_v3_option_a as v3
import verify_v7_r1_fixes as v7

DATA_DIR = ROOT / "data_staged"
OUT_DIR = ROOT / "results_v8"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ALL7 = v7.ALL7_MODELS
CORE5 = v7.CORE5_MODELS
EX6 = v7.EX_CFSV2_6
EX4 = v7.EX_CFSV2_4
HYDRO3 = v7.HYDRO3_MODELS
SOIL2 = v7.SOIL2_MODELS
CL_GRID_80 = np.round(np.arange(0.05, 0.801, 0.05), 3)


def smap(d: dict[tuple[int, int], float], s: str) -> dict[int, float]:
    return v2.compute_seasonal_map(d, s)


def wmap(d: dict[tuple[int, int], float], ms: tuple[int, ...]) -> dict[int, float]:
    return v2.compute_window_map(d, [(0, m) for m in ms])


def exact_ps_bootstrap_rpss(
    years: np.ndarray,
    y_true: np.ndarray,
    proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 8000,
    include_rev: bool = False,
) -> dict[str, Any]:
    """Gap-respecting MBB at B=5,000 with exact Phipson & Smyth (2010) (c+1)/(B+1) p-values."""
    n = len(y_true)
    ref = np.full((n, 3), 1.0 / 3.0, dtype=np.float64)
    rng = np.random.default_rng(seed)
    idx = v2.gap_respecting_block_indices(years, block_len, n_boot, rng)
    lf = v2.rps_score(y_true, proba)
    lr = v2.rps_score(y_true, ref)
    pt = 1.0 - float(np.mean(lf)) / float(np.mean(lr))
    ss = 1.0 - np.mean(lf[idx], axis=1) / np.mean(lr[idx], axis=1)
    lo, hi = np.percentile(ss, [2.5, 97.5])
    c_le0 = int(np.sum(ss <= 0.0))
    c_ge0 = int(np.sum(ss >= 0.0))
    p1 = float((c_le0 + 1) / (n_boot + 1))
    p2 = float(min(1.0, 2.0 * (min(c_le0, c_ge0) + 1) / (n_boot + 1)))
    pred = np.argmax(proba, axis=1)
    out: dict[str, Any] = {
        "n": int(n),
        "rps_mean": round(float(np.mean(lf)), 5),
        "rps_ref_mean": round(float(np.mean(lr)), 5),
        "hit": round(float(np.mean(pred == y_true)), 4),
        "heidke": round(float(v2.heidke_skill(y_true, pred)), 4),
        "test_class_counts": np.bincount(y_true, minlength=3).tolist(),
        "rpss": {
            "point": round(float(pt), 4),
            "ci_lo": round(float(lo), 4),
            "ci_hi": round(float(hi), 4),
            "p_one_sided": round(p1, 5),
            "p_two_sided": round(p2, 5),
            "sig_pos_95": bool(lo > 0.0),
        },
    }
    if include_rev:
        y_lo = (y_true == 0).astype(np.float64)
        y_hi = (y_true == 2).astype(np.float64)
        out["murphy_dry"] = v2.murphy_decomposition(y_lo, proba[:, 0])
        out["dry_rev_80"] = v2.cost_loss_rev_bootstrapped(y_lo, proba[:, 0], idx, cl_grid=CL_GRID_80)
        out["wet_rev_80"] = v2.cost_loss_rev_bootstrapped(y_hi, proba[:, 2], idx, cl_grid=CL_GRID_80)
        out["dry_rev_95"] = v2.cost_loss_rev_bootstrapped(y_lo, proba[:, 0], idx, cl_grid=v2.CL_GRID)
        out["wet_rev_95"] = v2.cost_loss_rev_bootstrapped(y_hi, proba[:, 2], idx, cl_grid=v2.CL_GRID)
        u3 = v2.reservoir_3cat_utility(y_true, proba, ref, idx)
        L_mat = np.array([[0.20, 0.12, 1.30], [0.55, 0.00, 1.00], [0.95, 0.18, 0.30]], float)
        u3["mean_loss_perf"] = round(float(np.mean(np.min(L_mat[:, y_true], axis=0))), 4)
        out["reservoir_3cat"] = u3
    return out


def fit_predict_nq_emos_normalized(
    years_tr: np.ndarray,
    fcst_tr: np.ndarray,
    y_anom_tr: np.ndarray,
    fcst_te: np.ndarray,
    *,
    non_negative: bool = True,
    lam_grid: tuple[float, ...] = (1.0, 3.0, 10.0, 30.0),
    purge_years: int = 1,
    M_tr: np.ndarray | None = None,
    M_te: np.ndarray | None = None,
    S2_tr: np.ndarray | None = None,
    S2_te: np.ndarray | None = None,
) -> np.ndarray:
    """Unit-variance reliability-invariant Normal-Quantile EMOS (R2-P2 sensitivity check):
      - Normalizes training z_y to exact unit variance (so b=0 analytically gives exact (1/3,1/3,1/3))
      - Scales ridge penalty by mean(w_i^3) so constant-small-M single models do not suffer w_i^3 penalty inflation
      - Uses matching w_j^2 excess spread term in sigma_j^2.
    """
    f_tr = np.asarray(fcst_tr, float)
    y_tr = np.asarray(y_anom_tr, float)
    f_te = np.asarray(fcst_te, float)
    zq1, zq2 = float(norm.ppf(1.0 / 3.0)), float(norm.ppf(2.0 / 3.0))

    def _fp(ftr, ytr, fte, lam, mtr, mte, s2tr, s2te):
        zy_raw = v2._normal_quantile_scores(ytr)
        zy_sd = float(np.sqrt(np.mean(zy_raw ** 2)))
        z_y = zy_raw / max(zy_sd, 1e-12)
        f_mu = float(np.mean(ftr))
        f_var_raw = float(np.var(ftr, ddof=1)) if len(ftr) > 1 else 1.0
        f_sd = math.sqrt(max(f_var_raw, 1e-12))

        if mtr is not None and mte is not None and s2tr is not None and s2te is not None:
            s2_noise = float(np.mean(s2tr))
            mean_inv_m = float(np.mean(1.0 / np.maximum(mtr, 1.0)))
            s2_sig = max(f_var_raw - s2_noise * mean_inv_m, 0.05 * f_var_raw)
            rel_tr = s2_sig / (s2_sig + s2_noise / np.maximum(mtr, 1.0))
            rel_te = s2_sig / (s2_sig + s2_noise / np.maximum(mte, 1.0))
            # Scale predictors by normalized relative reliability (rel / mean(rel)) -> invariant for constant M!
            rel_bar = max(float(np.mean(rel_tr)), 1e-6)
            rn_tr = rel_tr / rel_bar
            rn_te = rel_te / rel_bar
            x_tr = rn_tr * (ftr - f_mu) / f_sd
            x_te = rn_te * (fte - f_mu) / f_sd
            w_tr = np.sqrt(rn_tr)
            wx_tr = w_tr * x_tr
            wy_tr = w_tr * z_y
            b_hat = float(np.dot(wx_tr, wy_tr) / (np.dot(wx_tr, wx_tr) + lam))
            b = max(0.0, b_hat) if non_negative else b_hat
            if b == 0.0:
                return np.full((len(fte), 3), 1.0 / 3.0, dtype=np.float64)
            resid = z_y - b * x_tr
            base_var = max(float(np.mean(resid ** 2)), 0.0625)
            extra_te = np.maximum(0.0, (s2te / np.maximum(mte, 1.0) - s2_noise * mean_inv_m) / max(f_var_raw, 1e-12))
            sigma_te = np.sqrt(np.maximum(base_var + (b ** 2) * (rn_te ** 2) * extra_te, 0.0625))
            mu_te = b * x_te
        else:
            fz_tr = (ftr - f_mu) / f_sd
            fz_te = (fte - f_mu) / f_sd
            b_hat = float(np.dot(fz_tr, z_y) / (np.dot(fz_tr, fz_tr) + lam))
            b = max(0.0, b_hat) if non_negative else b_hat
            if b == 0.0:
                return np.full((len(fte), 3), 1.0 / 3.0, dtype=np.float64)
            resid = z_y - b * fz_tr
            sigma_te = np.full(len(fte), max(float(np.sqrt(np.mean(resid ** 2))), 0.25))
            mu_te = b * fz_te

        p0 = norm.cdf((zq1 - mu_te) / sigma_te)
        p2 = 1.0 - norm.cdf((zq2 - mu_te) / sigma_te)
        p1 = np.clip(1.0 - p0 - p2, 0.0, 1.0)
        proba = np.clip(np.column_stack([p0, p1, p2]), 1e-6, 1.0)
        proba /= proba.sum(axis=1, keepdims=True)
        return proba

    best_lam, best_rps = lam_grid[0], float("inf")
    if len(lam_grid) > 1 and len(y_tr) >= 12:
        q1_o, q2_o = np.percentile(y_tr, [100.0 / 3.0, 200.0 / 3.0])
        y_lab_o = np.where(y_tr < q1_o, 0, np.where(y_tr > q2_o, 2, 1))
        in_folds = np.array_split(np.arange(len(y_tr)), 5)
        for lam in lam_grid:
            oof = np.zeros((len(y_tr), 3), float)
            ok = True
            for v_idx in in_folds:
                v_min, v_max = int(years_tr[v_idx[0]]), int(years_tr[v_idx[-1]])
                m = (years_tr < v_min - purge_years) | (years_tr > v_max + purge_years)
                if int(np.sum(m)) < 8:
                    ok = False
                    break
                oof[v_idx] = _fp(
                    f_tr[m], y_tr[m], f_tr[v_idx], lam,
                    M_tr[m] if M_tr is not None else None,
                    M_tr[v_idx] if M_tr is not None else None,
                    S2_tr[m] if S2_tr is not None else None,
                    S2_tr[v_idx] if S2_tr is not None else None,
                )
            if ok:
                sc = float(np.mean(v2.rps_score(y_lab_o, oof)))
                if sc < best_rps:
                    best_rps, best_lam = sc, lam
    return _fp(f_tr, y_tr, f_te, best_lam, M_tr, M_te, S2_tr, S2_te)


def eval_nmme_blocked_ps(
    yrs: np.ndarray,
    packed: dict[int, list[tuple[str, np.ndarray]]],
    omap: dict[int, float],
    *,
    detrend_xy: bool = False,
    normalized_emos: bool = False,
    seed: int = 8200,
    include_rev: bool = False,
) -> dict[str, Any]:
    """5-fold 1-yr-purged blocked CV for NMME EMOS returning exact B=5,000 Phipson-Smyth stats + OOF."""
    ys = np.array([int(y) for y in yrs if int(y) in packed and int(y) in omap], dtype=np.int64)
    yv = np.array([float(omap[int(y)]) for y in ys], dtype=np.float64)
    n = len(ys)
    folds = np.array_split(np.arange(n), 5)
    oof_y = np.zeros(n, dtype=np.int64)
    oof_p = np.zeros((n, 3), dtype=np.float64)

    for te_idx in folds:
        te_min, te_max = int(ys[te_idx[0]]), int(ys[te_idx[-1]])
        tr_idx = np.where((ys < te_min - 1) | (ys > te_max + 1))[0]
        tr_yrs, te_yrs = ys[tr_idx], ys[te_idx]
        t_mean = float(np.mean(tr_yrs))
        if detrend_xy:
            t_tr = tr_yrs - t_mean
            t_te = te_yrs - t_mean
            sy, iy = np.polyfit(t_tr, yv[tr_idx], 1)
            y_tr_a = yv[tr_idx] - (iy + sy * t_tr)
            y_te_a = yv[te_idx] - (iy + sy * t_te)
        else:
            mu_y = float(np.mean(yv[tr_idx]))
            y_tr_a = yv[tr_idx] - mu_y
            y_te_a = yv[te_idx] - mu_y
        q1, q2 = np.percentile(y_tr_a, [100.0 / 3.0, 200.0 / 3.0])
        oof_y[te_idx] = np.where(y_te_a < q1, 0, np.where(y_te_a > q2, 2, 1))

        mids = sorted({mid for y in tr_yrs for mid, _ in packed[int(y)]})
        mp = {}
        for mid in mids:
            ty, tv = [], []
            for y in tr_yrs:
                for m_id, arr in packed[int(y)]:
                    if m_id == mid:
                        ty.append(float(y) - t_mean)
                        tv.append(float(np.mean(arr)))
            if detrend_xy and len(tv) >= 6:
                sl, ic = np.polyfit(np.array(ty), np.array(tv), 1)
                mp[mid] = (float(ic), float(sl), t_mean)
            elif len(tv) >= 1:
                mp[mid] = (float(np.mean(tv)), 0.0, t_mean)

        def _agg(yarr):
            fm, mc, sv = [], [], []
            for y in yarr:
                pms, pl = [], []
                for mid, arr in packed[int(y)]:
                    if mid in mp:
                        ic, sl, tm = mp[mid]
                        a = arr - (ic + sl * (float(y) - tm))
                        pms.append(float(np.mean(a)))
                        pl.append(a)
                pa = np.concatenate(pl)
                fm.append(float(np.mean(pms)))
                mc.append(float(len(pa)))
                sv.append(max(float(np.var(pa, ddof=1)) if len(pa) > 1 else 1.0, 1e-8))
            return np.array(fm), np.array(mc), np.array(sv)

        f_tr, M_tr, S2_tr = _agg(tr_yrs)
        f_te, M_te, S2_te = _agg(te_yrs)
        fn = fit_predict_nq_emos_normalized if normalized_emos else v2.fit_predict_nq_emos
        oof_p[te_idx] = fn(tr_yrs, f_tr, y_tr_a, f_te, non_negative=True, purge_years=1, M_tr=M_tr, M_te=M_te, S2_tr=S2_tr, S2_te=S2_te)

    res = exact_ps_bootstrap_rpss(ys, oof_y, oof_p, n_boot=5000, seed=seed, include_rev=include_rev)
    res["_oof_years"] = ys
    res["_oof_y"] = oof_y
    res["_oof_p"] = oof_p
    return res


def eval_ordinal_causal_linear_cv(
    yrs: np.ndarray,
    X: np.ndarray,
    yv: np.ndarray,
    *,
    test_start: int = 1998,
    seed: int = 8300,
    include_rev: bool = False,
) -> dict[str, Any]:
    """Strictly causal expanding-window ordinal CV with Causal Expanding Linear normals (1998-2024)."""
    ky, ko, kp = [], [], []
    for i, yt in enumerate(yrs):
        if int(yt) < test_start:
            continue
        m = yrs <= int(yt) - 2
        if int(np.sum(m)) < 10:
            continue
        tr_y = yrs[m].astype(float)
        tm = float(np.mean(tr_y))
        sy, iy = np.polyfit(tr_y - tm, yv[m], 1)
        y_tr_a = yv[m] - (iy + sy * (tr_y - tm))
        y_te_a = float(yv[i]) - (iy + sy * (float(yt) - tm))
        q1, q2 = np.percentile(y_tr_a, [100.0 / 3.0, 200.0 / 3.0])
        yl_tr = np.where(y_tr_a < q1, 0, np.where(y_tr_a > q2, 2, 1))
        yl_te = 0 if y_te_a < q1 else (2 if y_te_a > q2 else 1)

        X_tr_a = np.empty_like(X[m])
        X_te_a = np.empty((1, X.shape[1]), float)
        for j in range(X.shape[1]):
            sx, ix = np.polyfit(tr_y - tm, X[m, j], 1)
            X_tr_a[:, j] = X[m, j] - (ix + sx * (tr_y - tm))
            X_te_a[0, j] = X[i, j] - (ix + sx * (float(yt) - tm))
        pi = v2.fit_predict_ordinal_logistic(yrs[m], X_tr_a, yl_tr, X_te_a, purge_years=1)[0]
        ky.append(int(yt)); ko.append(int(yl_te)); kp.append(pi)
    return exact_ps_bootstrap_rpss(np.array(ky, int), np.array(ko, int), np.array(kp, float), n_boot=5000, seed=seed, include_rev=include_rev)


def eval_nmme_decoupled_linear(
    packed: dict[int, list[tuple[str, np.ndarray]]],
    y_map: dict[int, float],
    *,
    obs_start: int = 1983,
    model_start: int = 1991,
    test_start: int = 2001,
    test_end: int = 2024,
    damped_weight: float = 1.0,
    seed: int = 8600,
) -> dict[str, Any]:
    """Causal NMME EMOS decoupling long observational linear normal (1983..t-2) from short model record (1991..t-2)."""
    yrs_te = np.array([y for y in range(test_start, test_end + 1) if y in packed and y in y_map], int)
    ky, ko, kp = [], [], []
    for yt in yrs_te:
        obs_tr = np.array([y for y in range(obs_start, int(yt) - 1) if y in y_map], int)
        mod_tr = np.array([y for y in range(model_start, int(yt) - 1) if y in packed and y in y_map], int)
        if len(obs_tr) < 12 or len(mod_tr) < 8:
            continue
        tm = float(np.mean(obs_tr))
        y_obs = np.array([y_map[int(y)] for y in obs_tr], float)
        sy, iy = np.polyfit(obs_tr - tm, y_obs, 1)
        sy_eff = damped_weight * sy
        y_obs_a = y_obs - (iy + sy_eff * (obs_tr - tm))
        q1, q2 = np.percentile(y_obs_a, [100.0 / 3.0, 200.0 / 3.0])
        y_te_a = float(y_map[int(yt)]) - (iy + sy_eff * (float(yt) - tm))
        yl = 0 if y_te_a < q1 else (2 if y_te_a > q2 else 1)

        y_mod_a = np.array([y_map[int(y)] - (iy + sy_eff * (float(y) - tm)) for y in mod_tr], float)
        tm_m = float(np.mean(mod_tr))
        mids = sorted({mid for y in mod_tr for mid, _ in packed[int(y)]})
        mp = {}
        for mid in mids:
            ty, tv = [], []
            for y in mod_tr:
                for m_id, arr in packed[int(y)]:
                    if m_id == mid:
                        ty.append(float(y) - tm_m)
                        tv.append(float(np.mean(arr)))
            sl, ic = np.polyfit(np.array(ty), np.array(tv), 1)
            mp[mid] = (float(ic), float(damped_weight * sl), tm_m)

        def _agg(yarr):
            fm, mc, sv = [], [], []
            for y in yarr:
                pms, pl = [], []
                for mid, arr in packed[int(y)]:
                    if mid in mp:
                        ic, sl, tm0 = mp[mid]
                        a = arr - (ic + sl * (float(y) - tm0))
                        pms.append(float(np.mean(a)))
                        pl.append(a)
                pa = np.concatenate(pl)
                fm.append(float(np.mean(pms))); mc.append(float(len(pa)))
                sv.append(max(float(np.var(pa, ddof=1)) if len(pa) > 1 else 1.0, 1e-8))
            return np.array(fm), np.array(mc), np.array(sv)

        f_tr, M_tr, S2_tr = _agg(mod_tr)
        f_te, M_te, S2_te = _agg(np.array([yt]))
        p_i = v2.fit_predict_nq_emos(mod_tr, f_tr, y_mod_a, f_te, non_negative=True, purge_years=1, M_tr=M_tr, M_te=M_te, S2_tr=S2_tr, S2_te=S2_te)[0]
        ky.append(int(yt)); ko.append(int(yl)); kp.append(p_i)
    return exact_ps_bootstrap_rpss(np.array(ky, int), np.array(ko, int), np.array(kp, float), n_boot=5000, seed=seed)


def main() -> int:
    t0 = time.time()
    print("=== v8 R2 SURGICAL VERIFICATION ADDENDUM ===")

    # -------------------------------------------------------------------------
    # Stage exact NOAA CPC groundwater (g) & end-of-month soilw (w30) once
    # -------------------------------------------------------------------------
    gw_csv = DATA_DIR / "cpc_tva_monthly_gw_w30_1980_2025.csv"
    if not gw_csv.exists():
        print("Staging exact NOAA CPC g + w30 fields into data_staged/cpc_tva_monthly_gw_w30_1980_2025.csv...")
        cd_list = fc.parse_cdldict()
        tva_divs = [r for r in cd_list if 34.0 <= r["lat"] <= 37.6 and 81.2 <= r["lon_w"] <= 89.5]
        target_cds = {r["cd"] for r in tva_divs}
        w_all = {r["cd"]: r["area_sqmi"] for r in tva_divs}
        g_mm_day = fc.weighted_series(fc.parse_friendly_file("g.1896_2026.friendly", target_cds), w_all, per_day=True)
        w30_mm = fc.weighted_series(fc.parse_friendly_file("w30.1896_2026.friendly", target_cds), w_all, per_day=False)
        with gw_csv.open("w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["ym", "year", "month", "cpc_div_gw_mm_day", "cpc_div_w30_mm"])
            for yr in range(1980, 2026):
                for mo in range(1, 13):
                    gv = g_mm_day.get((yr, mo), np.nan)
                    wv = w30_mm.get((yr, mo), np.nan)
                    wr.writerow([f"{yr:04d}-{mo:02d}", yr, mo,
                                 f"{gv:.6f}" if np.isfinite(gv) else "",
                                 f"{wv:.6f}" if np.isfinite(wv) else ""])
    cpc_gw = v3.load_monthly_flexible(gw_csv)

    # Load all existing staged archives
    era5_exact = v3.load_monthly_flexible(DATA_DIR / "tva_monthly_means_1980_2024.csv")
    daymet = v3.load_monthly_flexible(DATA_DIR / "tva_monthly_means_daymet_1980_2024.csv")
    era5_hydro = v3.load_monthly_flexible(DATA_DIR / "era5_tva_exact_monthly_hydro_1980_2025.csv")
    cpc_hydro = v3.load_monthly_flexible(DATA_DIR / "cpc_tva_monthly_hydro_1980_2025.csv")
    usgs_raw = v3.load_monthly_flexible(DATA_DIR / "usgs_tva_expanded_monthly_1980_2024.csv")
    usgs = v2.build_additional_usgs_composites(usgs_raw)
    oni_map, _ = v2.parse_oni_cpc(DATA_DIR / "oni.ascii.txt")
    nao_monthly = v2.parse_psl_matrix(DATA_DIR / "nao.data")
    nmme_store = v7.load_nmme_members()

    east3_ids = ["03528000", "03497300", "03531500"]
    def _aw(ids):
        out = {}
        all_ym = sorted(set().union(*(usgs[f"r_{sid}_mm_day"].keys() for sid in ids)))
        for ym in all_ym:
            av = [(sid, usgs[f"r_{sid}_mm_day"][ym]) for sid in ids if ym in usgs[f"r_{sid}_mm_day"]]
            if av:
                ta = sum(v2.AREA_BY_ID[s] for s, _ in av)
                out[ym] = sum(v * v2.AREA_BY_ID[s] for s, v in av) / ta
        return out
    usgs["r_east3_hcdn_aw_mm_day"] = _aw(east3_ids)

    yrs_42 = np.arange(1983, 2025, dtype=np.int64)
    obs_djf_p_day = smap(daymet["tp_mm_day"], "DJF")
    obs_djf_p_era5 = smap(era5_exact["tp_mm_day"], "DJF")
    obs_mam_p_day = smap(daymet["tp_mm_day"], "MAM")
    obs_jja_p_day = smap(daymet["tp_mm_day"], "JJA")
    obs_son_p_day = smap(daymet["tp_mm_day"], "SON")
    obs_djf_t_era5 = smap(era5_exact["t2m_C"], "DJF")
    obs_djf_t_day = smap(daymet["t2m_C"], "DJF")
    obs_mam_t_era5 = smap(era5_exact["t2m_C"], "MAM")
    obs_jja_t_era5 = smap(era5_exact["t2m_C"], "JJA")
    obs_jja_t_day = smap(daymet["t2m_C"], "JJA")
    obs_son_t_era5 = smap(era5_exact["t2m_C"], "SON")

    obs_hcdn6_djf = smap(usgs["r_hcdn6_avail_aw_mm_day"], "DJF")
    obs_all8_djf = smap(usgs["r_all8_avail_aw_mm_day"], "DJF")
    obs_east_djf = smap(usgs["r_east_aw_mm_day"], "DJF")
    obs_cw_djf = smap(usgs["r_central_west_aw_mm_day"], "DJF")
    obs_clinch_djf = smap(usgs["r_03528000_mm_day"], "DJF")
    obs_fb_djf = smap(usgs["r_03455000_mm_day"], "DJF")

    obs_hcdn6_jja = smap(usgs["r_hcdn6_avail_aw_mm_day"], "JJA")
    obs_east3_jja = smap(usgs["r_east3_hcdn_aw_mm_day"], "JJA")
    obs_all8_jja = smap(usgs["r_all8_avail_aw_mm_day"], "JJA")
    obs_east_jja = smap(usgs["r_east_aw_mm_day"], "JJA")
    obs_fb_jja = smap(usgs["r_03455000_mm_day"], "JJA")

    son_oni = {y: oni_map[(y - 1, "SON")] for y in range(1983, 2025) if (y - 1, "SON") in oni_map}
    son_era5_soil = {y: smap(era5_hydro["soil_root"], "SON")[y - 1] for y in range(1983, 2025)}
    son_cpc_gmsm = {y: smap(cpc_hydro["cpc_gmsm_soilw_mm"], "SON")[y - 1] for y in range(1983, 2025)}
    mam_era5_soil = smap(era5_hydro["soil_root"], "MAM")
    mam_cpc_gmsm = smap(cpc_hydro["cpc_gmsm_soilw_mm"], "MAM")
    marapr_cpc_gmsm = wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (3, 4))
    aso_cpc_gmsm = {y: wmap(cpc_hydro["cpc_gmsm_soilw_mm"], (8, 9, 10))[y - 1] for y in range(1983, 2025)}
    djf_nao = smap(nao_monthly, "DJF")

    res: dict[str, Any] = {"metadata": {"script": "verify_v8_r2_fixes.py", "n_boot": 5000, "p_formula": "Phipson & Smyth (2010) (c+1)/(B+1)"}}

    # =========================================================================
    # R2-P1: EXACT WATER BUDGETS (CPC CLOSED TO 0.00000 + ERA5 DJF & ANNUAL)
    #        + EAST-WEST PREDICTOR DECOMPOSITION + ERA5 JJA TOTAL RO CIs
    # =========================================================================
    print("\n--- R2-P1: Exact Water Budgets & Physical Attribution ---")
    p1: dict[str, Any] = {}

    def exact_cpc_wb(seas: str, e_end: int = 2007, l_start: int = 2009, l_end: int = 2023) -> dict[str, Any]:
        months = [(-1, 12), (0, 1), (0, 2)] if seas == "DJF" else [(0, m) for m in range(1, 13)]
        e_rows, l_rows = [], []
        for y in range(1983, l_end + 1):
            ws = [calendar.monthrange(y + dy, mm)[1] for dy, mm in months]
            td = float(sum(ws))
            p = sum(cpc_hydro["cpc_div_precip_mm_day"][(y + dy, mm)] * w for (dy, mm), w in zip(months, ws)) / td
            e = sum(cpc_hydro["cpc_div_et_mm_day"][(y + dy, mm)] * w for (dy, mm), w in zip(months, ws)) / td
            rs = sum(cpc_hydro["cpc_div_runoff_mm_day"][(y + dy, mm)] * w for (dy, mm), w in zip(months, ws)) / td
            g = sum(cpc_gw["cpc_div_gw_mm_day"][(y + dy, mm)] * w for (dy, mm), w in zip(months, ws)) / td
            ds = ((cpc_gw["cpc_div_w30_mm"][(y, 2)] - cpc_gw["cpc_div_w30_mm"][(y - 1, 11)]) if seas == "DJF"
                  else (cpc_gw["cpc_div_w30_mm"][(y, 12)] - cpc_gw["cpc_div_w30_mm"][(y - 1, 12)])) / td
            row = [p, e, rs, g, rs + g, ds, p - e - rs - g - ds]
            if y <= e_end:
                e_rows.append(row)
            elif y >= l_start:
                l_rows.append(row)
        ea, la = np.mean(e_rows, axis=0), np.mean(l_rows, axis=0)
        names = ["P", "ET", "R_surf", "G_gw", "R_plus_G", "dW30", "residual"]
        return {nm: {"early": round(float(ea[i]), 5), "late": round(float(la[i]), 5), "diff": round(float(la[i] - ea[i]), 5)}
                for i, nm in enumerate(names)}

    def exact_era5_wb(prefix: str, seas: str, e_end: int = 2007, l_start: int = 2009, l_end: int = 2023) -> dict[str, Any]:
        p_c = "tp_mm_day" if prefix == "box" else "huc06_tp_mm_day"
        r_c = "ro_tot_mm_day" if prefix == "box" else "huc06_ro_tot_mm_day"
        sw23_c = "sw23_tva" if prefix == "box" else "huc06_sw23"
        sw4_c = "sw4_tva" if prefix == "box" else "huc06_sw4"
        months = [(-1, 12), (0, 1), (0, 2)] if seas == "DJF" else [(0, m) for m in range(1, 13)]
        e_rows, l_rows = [], []
        for y in range(1983, l_end + 1):
            ws = [calendar.monthrange(y + dy, mm)[1] for dy, mm in months]
            td = float(sum(ws))
            p = sum(era5_hydro[p_c][(y + dy, mm)] * w for (dy, mm), w in zip(months, ws)) / td
            r = sum(era5_hydro[r_c][(y + dy, mm)] * w for (dy, mm), w in zip(months, ws)) / td
            # Approximate boundary-to-boundary storage from adjacent monthly-mean midpoints (exact w30 unavailable in monthly ERA5):
            # end-of-Nov approx 0.5*(Nov+Dec), end-of-Feb approx 0.5*(Feb+Mar); also report Nov->Feb monthly-mean diff for continuity
            if seas == "DJF":
                s_end = 0.5 * ((930.0 * era5_hydro[sw23_c][(y, 2)] + 1890.0 * era5_hydro[sw4_c][(y, 2)]) +
                               (930.0 * era5_hydro[sw23_c][(y, 3)] + 1890.0 * era5_hydro[sw4_c][(y, 3)]))
                s_beg = 0.5 * ((930.0 * era5_hydro[sw23_c][(y - 1, 11)] + 1890.0 * era5_hydro[sw4_c][(y - 1, 11)]) +
                               (930.0 * era5_hydro[sw23_c][(y - 1, 12)] + 1890.0 * era5_hydro[sw4_c][(y - 1, 12)]))
            else:
                s_end = 0.5 * ((930.0 * era5_hydro[sw23_c][(y, 12)] + 1890.0 * era5_hydro[sw4_c][(y, 12)]) +
                               (930.0 * era5_hydro[sw23_c][(y + 1, 1)] + 1890.0 * era5_hydro[sw4_c][(y + 1, 1)]))
                s_beg = 0.5 * ((930.0 * era5_hydro[sw23_c][(y - 1, 12)] + 1890.0 * era5_hydro[sw4_c][(y - 1, 12)]) +
                               (930.0 * era5_hydro[sw23_c][(y, 1)] + 1890.0 * era5_hydro[sw4_c][(y, 1)]))
            ds = (s_end - s_beg) / td
            row = [p, r, ds, p - r - ds]
            if y <= e_end:
                e_rows.append(row)
            elif y >= l_start:
                l_rows.append(row)
        ea, la = np.mean(e_rows, axis=0), np.mean(l_rows, axis=0)
        names = ["P", "R_tot", "dS_7_289cm_bnd", "implied_non_runoff_ET_plus_LDAS"]
        return {nm: {"early": round(float(ea[i]), 4), "late": round(float(la[i]), 4), "diff": round(float(la[i] - ea[i]), 4)}
                for i, nm in enumerate(names)}

    p1["water_budgets"] = {
        "CPC_DJF_exact": exact_cpc_wb("DJF", 2007, 2009, 2023),
        "CPC_Annual_exact": exact_cpc_wb("Annual", 2007, 2009, 2023),
        "ERA5_Box_DJF": exact_era5_wb("box", "DJF", 2007, 2009, 2023),
        "ERA5_HUC06_DJF": exact_era5_wb("huc06", "DJF", 2007, 2009, 2023),
        "ERA5_Box_ASCAT_DJF": exact_era5_wb("box", "DJF", 2006, 2007, 2023),
        "ERA5_Box_Annual": exact_era5_wb("box", "Annual", 2007, 2009, 2023),
        "ERA5_HUC06_Annual": exact_era5_wb("huc06", "Annual", 2007, 2009, 2023),
    }
    for k, wb in p1["water_budgets"].items():
        print(f"  {k:20s}: " + " | ".join(f"{t}={v['diff']:+.4f}" for t, v in wb.items()))

    # East vs Central-West winter predictor decomposition (ONI-only vs CPC Soil-only vs ERA5 Soil-only vs Lagged Q-only)
    ew_decomp = {}
    for gname, gcol in [("East_AW", "r_east_aw_mm_day"), ("CW_AW", "r_central_west_aw_mm_day"),
                        ("Clinch_03528000", "r_03528000_mm_day"), ("PaintRock_03574500", "r_03574500_mm_day")]:
        ym = smap(usgs[gcol], "DJF")
        lagq = {y: smap(usgs[gcol], "SON")[y - 1] for y in range(1983, 2025)}
        yv = np.array([ym[y] for y in yrs_42], float)
        sub = {}
        for pname, xmap in [("ONI_only", son_oni), ("CPC_Soil_only", son_cpc_gmsm),
                            ("ERA5_Soil_only", son_era5_soil), ("Lagged_Q_only", lagq),
                            ("ONI_plus_CPC", None)]:
            X = np.column_stack([[son_oni[y] for y in yrs_42], [son_cpc_gmsm[y] for y in yrs_42]]) if xmap is None else np.column_stack([[xmap[y] for y in yrs_42]])
            r_det = v2.evaluate_blocked_cv_v2(yrs_42, X, yv, regime="detrended_xy", n_boot=5000)
            r_frz = v2.evaluate_blocked_cv_v2(yrs_42, X, yv, regime="frozen", n_boot=5000)
            sub[pname] = {
                "det": exact_ps_bootstrap_rpss(np.array(r_det["oof_years"]), np.array(r_det["oof_y"]), np.array(r_det["oof_proba"]), seed=8101)["rpss"],
                "frz": exact_ps_bootstrap_rpss(np.array(r_frz["oof_years"]), np.array(r_frz["oof_y"]), np.array(r_frz["oof_proba"]), seed=8102)["rpss"],
            }
        ew_decomp[gname] = sub
        print(f"  EW {gname:18s}: ONI={sub['ONI_only']['det']['point']:+.3f} | CPC_Soil={sub['CPC_Soil_only']['det']['point']:+.3f} | LagQ={sub['Lagged_Q_only']['det']['point']:+.3f} | ONI+CPC={sub['ONI_plus_CPC']['det']['point']:+.3f}")
    # Sub-basin r(SON ONI, DJF P) in ERA5 HUC-06 East vs CW
    p_east = smap(era5_hydro["east_tp_mm_day"], "DJF") if "east_tp_mm_day" in era5_hydro else None
    p_cw = smap(era5_hydro["cw_tp_mm_day"], "DJF") if "cw_tp_mm_day" in era5_hydro else None
    print("  ERA5 hydro cols with east/cw:", [c for c in era5_hydro.keys() if "east" in c or "cw" in c])
    if p_east and p_cw:
        oni_v = np.array([son_oni[y] for y in yrs_42])
        ew_decomp["r_ONI_vs_subbasin_ERA5_P"] = {
            "East": v2.bootstrap_corr_ci(yrs_42, oni_v, np.array([p_east[y] for y in yrs_42]), n_boot=4000, seed=8110),
            "CW": v2.bootstrap_corr_ci(yrs_42, oni_v, np.array([p_cw[y] for y in yrs_42]), n_boot=4000, seed=8111),
        }
        print(f"  r(SON ONI, DJF P): East={ew_decomp['r_ONI_vs_subbasin_ERA5_P']['East']['r']:+.3f} | CW={ew_decomp['r_ONI_vs_subbasin_ERA5_P']['CW']['r']:+.3f}")
    # Also r(SON ONI, DJF USGS Q) for East, CW, Clinch, French Broad, Paint Rock
    oni_v = np.array([son_oni[y] for y in yrs_42])
    ew_decomp["r_ONI_vs_USGS_DJF_Q"] = {
        nm: round(float(np.corrcoef(oni_v, [smap(usgs[col], "DJF")[y] for y in yrs_42])[0, 1]), 4)
        for nm, col in [("East", "r_east_aw_mm_day"), ("CW", "r_central_west_aw_mm_day"),
                        ("Clinch", "r_03528000_mm_day"), ("PaintRock", "r_03574500_mm_day")]
    }
    p1["east_west_predictor_decomposition"] = ew_decomp
    res["r2_p1_water_budget_and_attribution"] = p1

    # =========================================================================
    # R2-P2: SYNCHRONIZED m=33 USGS BH-FDR (EXACT MAIN TABLE 3 ROWS!) +
    #        CAUSAL EXPANDING LINEAR USGS CHECK + NORMALIZED-RIDGE EMOS +
    #        SYMMETRIC NMME BH-FDR + STAGED NMME ABLATIONS
    # =========================================================================
    print("\n--- R2-P2: Synchronized m=33 USGS FDR, Normalized EMOS & NMME Ablations ---")
    p2: dict[str, Any] = {}

    # Exact 11 USGS targets printed in Main Table 3 (6 DJF + 5 JJA) x 3 predictors = 33 cells!
    djf_11 = [
        ("HCDN6", "r_hcdn6_avail_aw_mm_day"),
        ("All8", "r_all8_avail_aw_mm_day"),
        ("East", "r_east_aw_mm_day"),
        ("CW", "r_central_west_aw_mm_day"),
        ("Clinch", "r_03528000_mm_day"),
        ("FrenchBroad", "r_03455000_mm_day"),
    ]
    jja_11 = [
        ("HCDN6", "r_hcdn6_avail_aw_mm_day"),
        ("East3", "r_east3_hcdn_aw_mm_day"),
        ("All8", "r_all8_avail_aw_mm_day"),
        ("East", "r_east_aw_mm_day"),
        ("FrenchBroad", "r_03455000_mm_day"),
    ]

    usgs_fdr_33: dict[str, Any] = {}
    for reg in ("detrended_xy", "frozen", "causal_expanding_const", "causal_expanding_linear"):
        cells = []
        for gname, gcol in djf_11:
            ym = smap(usgs[gcol], "DJF")
            lq = {y: smap(usgs[gcol], "SON").get(y - 1, np.nan) for y in range(1983, 2025)}
            for pname, x2 in [("ERA5_Soil", son_era5_soil), ("CPC_Soil", son_cpc_gmsm), ("Lagged_Q", lq)]:
                ys = np.array([y for y in yrs_42 if y in ym and y in x2 and np.isfinite(x2[y])], int)
                X = np.column_stack([[son_oni[y] for y in ys], [x2[y] for y in ys]])
                yv = np.array([ym[y] for y in ys], float)
                if reg in ("detrended_xy", "frozen"):
                    r = v2.evaluate_blocked_cv_v2(ys, X, yv, regime=reg, n_boot=5000)
                    st = exact_ps_bootstrap_rpss(np.array(r["oof_years"]), np.array(r["oof_y"]), np.array(r["oof_proba"]), seed=8201)
                elif reg == "causal_expanding_const":
                    r = v2.evaluate_causal_expanding_cv(ys, X, yv, n_boot=5000)
                    st = exact_ps_bootstrap_rpss(np.array(r["oof_years"]), np.array(r["oof_y"]), np.array(r["oof_proba"]), seed=8202)
                else:
                    st = eval_ordinal_causal_linear_cv(ys, X, yv, test_start=1998, seed=8203)
                cells.append((f"DJF__{gname}__{pname}", st))
        for gname, gcol in jja_11:
            ym = smap(usgs[gcol], "JJA")
            lq = smap(usgs[gcol], "MAM")
            for pname, x1 in [("ERA5_Soil", mam_era5_soil), ("CPC_Soil", mam_cpc_gmsm), ("Lagged_Q", lq)]:
                ys = np.array([y for y in yrs_42 if y in ym and y in x1 and np.isfinite(x1[y])], int)
                X = np.column_stack([[x1[y] for y in ys]])
                yv = np.array([ym[y] for y in ys], float)
                if reg in ("detrended_xy", "frozen"):
                    r = v2.evaluate_blocked_cv_v2(ys, X, yv, regime=reg, n_boot=5000)
                    st = exact_ps_bootstrap_rpss(np.array(r["oof_years"]), np.array(r["oof_y"]), np.array(r["oof_proba"]), seed=8204)
                elif reg == "causal_expanding_const":
                    r = v2.evaluate_causal_expanding_cv(ys, X, yv, n_boot=5000)
                    st = exact_ps_bootstrap_rpss(np.array(r["oof_years"]), np.array(r["oof_y"]), np.array(r["oof_proba"]), seed=8205)
                else:
                    st = eval_ordinal_causal_linear_cv(ys, X, yv, test_start=1998, seed=8206)
                cells.append((f"JJA__{gname}__{pname}", st))

        q1s = v2.bh_fdr([c[1]["rpss"]["p_one_sided"] for c in cells])
        q2s = v2.bh_fdr([c[1]["rpss"]["p_two_sided"] for c in cells])
        fam = {}
        s1 = s2 = 0
        for i, (lbl, st) in enumerate(cells):
            sig1, sig2 = bool(q1s[i] < 0.05), bool(q2s[i] < 0.05)
            s1 += int(sig1); s2 += int(sig2)
            fam[lbl] = {
                "n": st["n"], "rpss": st["rpss"]["point"], "ci": [st["rpss"]["ci_lo"], st["rpss"]["ci_hi"]],
                "p1": st["rpss"]["p_one_sided"], "q1": round(float(q1s[i]), 4), "sig_q1": sig1,
                "p2": st["rpss"]["p_two_sided"], "q2": round(float(q2s[i]), 4), "sig_q2": sig2,
                "rps_ref_mean": st["rps_ref_mean"], "test_class_counts": st["test_class_counts"],
            }
        usgs_fdr_33[reg] = {"m": len(cells), "n_q1_05": s1, "n_q2_05": s2, "cells": fam}
        print(f"  Synced USGS BH-FDR m={len(cells)} ({reg:23s}): q1<0.05 -> {s1:2d} | q2<0.05 -> {s2:2d}")
    p2["synced_usgs_m33_fdr"] = usgs_fdr_33

    # Causal Expanding check for Mar-Apr CPC soil on French Broad (Table 6 Row 5!)
    ys_fb = np.array([y for y in yrs_42 if y in obs_fb_jja and y in marapr_cpc_gmsm], int)
    X_fb_ma = np.column_stack([[marapr_cpc_gmsm[y] for y in ys_fb]])
    yv_fb = np.array([obs_fb_jja[y] for y in ys_fb], float)
    r_fb_ma_exp = v2.evaluate_causal_expanding_cv(ys_fb, X_fb_ma, yv_fb, n_boot=5000)
    st_fb_ma_exp = exact_ps_bootstrap_rpss(np.array(r_fb_ma_exp["oof_years"]), np.array(r_fb_ma_exp["oof_y"]), np.array(r_fb_ma_exp["oof_proba"]), seed=8215)
    st_fb_ma_lin = eval_ordinal_causal_linear_cv(ys_fb, X_fb_ma, yv_fb, test_start=1998, seed=8216)
    p2["french_broad_mar_apr_causal"] = {"expanding_const": st_fb_ma_exp, "expanding_linear": st_fb_ma_lin}
    print(f"  French Broad Mar-Apr CPC Causal: const={st_fb_ma_exp['rpss']['point']:+.3f} [{st_fb_ma_exp['rpss']['ci_lo']:+.3f},{st_fb_ma_exp['rpss']['ci_hi']:+.3f}] | lin={st_fb_ma_lin['rpss']['point']:+.3f}")

    # Normalized-ridge EMOS sensitivity check across primary & small-M single-model NMME rows
    norm_emos_sens = {}
    sens_specs = [
        ("Feb_MAM_P_MME5", 2, (1, 2, 3), "prec", 0, CORE5, 3, obs_mam_p_day, False),
        ("Feb_MAM_P_MME7", 2, (1, 2, 3), "prec", 0, ALL7, 3, obs_mam_p_day, False),
        ("Nov_DJF_P_MME5", 11, (1, 2, 3), "prec", 1, CORE5, 3, obs_djf_p_day, False),
        ("Nov_DJF_RO_Hydro3_East", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_east_djf, True),
        ("Nov_DJF_RO_Hydro3_HCDN6", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_hcdn6_djf, True),
        ("Aug_DJF_RO_Hydro3_HCDN6", 8, (4, 5, 6), "runoff", 1, HYDRO3, 2, obs_hcdn6_djf, True),
        ("Aug_SON_T_MME7_Frz", 8, (1, 2, 3), "tref", 0, ALL7, 3, obs_son_t_era5, False),
        ("May_JJA_T_SPEAR_Det", 5, (1, 2, 3), "tref", 0, ["GFDL-SPEAR"], 1, obs_jja_t_era5, True),
        ("Nov_DJF_P_COLA_CCSM4", 11, (1, 2, 3), "prec", 1, ["COLA-CCSM4"], 1, obs_djf_p_day, False),
        ("May_JJA_RO_NASA_HCDN6", 5, (1, 2, 3), "runoff", 0, ["NASA-GEOSS2S"], 1, obs_hcdn6_jja, True),
    ]
    for tag, im, lds, var, tyo, glist, minm, omap, det in sens_specs:
        pk = v7.pack_models(nmme_store, glist, im, lds, var, tyo, minm)
        r_orig = eval_nmme_blocked_ps(yrs_42, pk, omap, detrend_xy=det, normalized_emos=False, seed=8230)
        r_norm = eval_nmme_blocked_ps(yrs_42, pk, omap, detrend_xy=det, normalized_emos=True, seed=8230)
        norm_emos_sens[tag] = {"orig_mi_emos": r_orig["rpss"], "norm_ridge_emos": r_norm["rpss"]}
        print(f"  EMOS sens {tag:25s}: orig={r_orig['rpss']['point']:+.3f} -> norm={r_norm['rpss']['point']:+.3f} [{r_norm['rpss']['ci_lo']:+.3f},{r_norm['rpss']['ci_hi']:+.3f}]")
    p2["normalized_ridge_emos_sensitivity"] = norm_emos_sens

    # Exact B=5,000 Phipson-Smyth NMME BH-FDR: pre-specified m=20 basin-core + symmetric m=28 expanded family!
    nmme_20_specs = [
        ("Oct_DJF_P_MME7", 10, (2, 3, 4), "prec", 1, ALL7, 3, obs_djf_p_day, False),
        ("Nov_DJF_P_MME7", 11, (1, 2, 3), "prec", 1, ALL7, 3, obs_djf_p_day, False),
        ("Aug_DJF_P_MME7", 8, (4, 5, 6), "prec", 1, ALL7, 3, obs_djf_p_day, False),
        ("May_DJF_P_MME7", 5, (7, 8, 9), "prec", 1, ALL7, 3, obs_djf_p_day, False),
        ("Nov_MAM_P_MME7", 11, (4, 5, 6), "prec", 1, ALL7, 3, obs_mam_p_day, False),
        ("Feb_MAM_P_MME7", 2, (1, 2, 3), "prec", 0, ALL7, 3, obs_mam_p_day, False),
        ("May_JJA_P_MME7", 5, (1, 2, 3), "prec", 0, ALL7, 3, obs_jja_p_day, False),
        ("Aug_SON_P_MME7", 8, (1, 2, 3), "prec", 0, ALL7, 3, obs_son_p_day, False),
        ("Nov_DJF_T_MME7_Frz", 11, (1, 2, 3), "tref", 1, ALL7, 3, obs_djf_t_era5, False),
        ("Nov_DJF_T_MME7_Det", 11, (1, 2, 3), "tref", 1, ALL7, 3, obs_djf_t_era5, True),
        ("May_JJA_T_MME7_Frz", 5, (1, 2, 3), "tref", 0, ALL7, 3, obs_jja_t_era5, False),
        ("May_JJA_T_MME7_Det", 5, (1, 2, 3), "tref", 0, ALL7, 3, obs_jja_t_era5, True),
        ("Feb_MAM_T_MME7_Frz", 2, (1, 2, 3), "tref", 0, ALL7, 3, obs_mam_t_era5, False),
        ("Aug_SON_T_MME7_Frz", 8, (1, 2, 3), "tref", 0, ALL7, 3, obs_son_t_era5, False),
        ("Nov_DJF_P2Q_MME7_HCDN6", 11, (1, 2, 3), "prec", 1, ALL7, 3, obs_hcdn6_djf, True),
        ("May_DJF_P2Q_MME7_HCDN6", 5, (7, 8, 9), "prec", 1, ALL7, 3, obs_hcdn6_djf, True),
        ("Nov_DJF_RO_H3_HCDN6_Frz", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_hcdn6_djf, False),
        ("Nov_DJF_RO_H3_HCDN6_Det", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_hcdn6_djf, True),
        ("May_DJF_RO_H2_HCDN6_Det", 5, (7, 8, 9), "runoff", 1, SOIL2, 2, obs_hcdn6_djf, True),
        ("May_JJA_RO_H3_HCDN6_Det", 5, (1, 2, 3), "runoff", 0, HYDRO3, 2, obs_hcdn6_jja, True),
    ]
    # Symmetric 8 extra cells (all 4 Nov Coupled-3 regional/sub-basin targets + Aug HCDN-6 + all 4 5-Model/Ex-CFSv2 P cells):
    nmme_extra8 = [
        ("Nov_DJF_RO_H3_East_Det", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_east_djf, True),
        ("Nov_DJF_RO_H3_All8_Det", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_all8_djf, True),
        ("Nov_DJF_RO_H3_CW_Det", 11, (1, 2, 3), "runoff", 1, HYDRO3, 2, obs_cw_djf, True),
        ("Aug_DJF_RO_H3_HCDN6_Det", 8, (4, 5, 6), "runoff", 1, HYDRO3, 2, obs_hcdn6_djf, True),
        ("Oct_DJF_P_Ex6", 10, (2, 3, 4), "prec", 1, EX6, 3, obs_djf_p_day, False),
        ("Nov_DJF_P_MME5", 11, (1, 2, 3), "prec", 1, CORE5, 3, obs_djf_p_day, False),
        ("Aug_DJF_P_MME5", 8, (4, 5, 6), "prec", 1, CORE5, 3, obs_djf_p_day, False),
        ("Feb_MAM_P_MME5", 2, (1, 2, 3), "prec", 0, CORE5, 3, obs_mam_p_day, False),
    ]
    all_nmme_eval = {}
    for idx_e, sp in enumerate(nmme_20_specs + nmme_extra8):
        tag, im, lds, var, tyo, glist, minm, omap, det = sp
        pk = v7.pack_models(nmme_store, glist, im, lds, var, tyo, minm)
        all_nmme_eval[tag] = eval_nmme_blocked_ps(yrs_42, pk, omap, detrend_xy=det, normalized_emos=False, seed=8250 + idx_e)["rpss"]

    def _run_fdr(tags: list[str]) -> dict[str, Any]:
        p1s = [all_nmme_eval[t]["p_one_sided"] for t in tags]
        p2s = [all_nmme_eval[t]["p_two_sided"] for t in tags]
        q1s = v2.bh_fdr(p1s); q2s = v2.bh_fdr(p2s)
        out = {}
        for i, t in enumerate(tags):
            out[t] = {**all_nmme_eval[t], "q1": round(float(q1s[i]), 4), "q2": round(float(q2s[i]), 4)}
        return {"m": len(tags), "min_q1": round(float(min(q1s)), 4), "min_q2": round(float(min(q2s)), 4),
                "n_q1_05": sum(q < 0.05 for q in q1s), "n_q2_05": sum(q < 0.05 for q in q2s), "cells": out}

    p2["nmme_fdr_20_exact_ps"] = _run_fdr([s[0] for s in nmme_20_specs])
    p2["nmme_fdr_28_symmetric_ps"] = _run_fdr([s[0] for s in nmme_20_specs + nmme_extra8])
    print(f"  NMME exact P-S FDR: m=20 min_q1={p2['nmme_fdr_20_exact_ps']['min_q1']} ({p2['nmme_fdr_20_exact_ps']['n_q1_05']}/20) | "
          f"m=28 symmetric: East q1={p2['nmme_fdr_28_symmetric_ps']['cells']['Nov_DJF_RO_H3_East_Det']['q1']} (q2={p2['nmme_fdr_28_symmetric_ps']['cells']['Nov_DJF_RO_H3_East_Det']['q2']}), "
          f"Feb5 q1={p2['nmme_fdr_28_symmetric_ps']['cells']['Feb_MAM_P_MME5']['q1']} ({p2['nmme_fdr_28_symmetric_ps']['n_q1_05']}/28)")

    # Staged NMME ablations requested in R2-P2 (5):
    # - Coupled-3 Rain-to-Flow (HCDN-6 & East), 4-Model Ex-CFSv2 (Nov & Feb), Coupled-2 May->DJF East,
    # - Staged NMME Gulf SST predictability & GFDL-SPEAR winter P skill!
    abl: dict[str, Any] = {}
    for tag, im, lds, var, tyo, glist, minm, omap, det in [
        ("Coupled3_RainToFlow_HCDN6", 11, (1, 2, 3), "prec", 1, HYDRO3, 2, obs_hcdn6_djf, True),
        ("Coupled3_RainToFlow_East", 11, (1, 2, 3), "prec", 1, HYDRO3, 2, obs_east_djf, True),
        ("Ex4_Core_Nov_DJF_P", 11, (1, 2, 3), "prec", 1, EX4, 2, obs_djf_p_day, False),
        ("Ex4_Core_Feb_MAM_P", 2, (1, 2, 3), "prec", 0, EX4, 2, obs_mam_p_day, False),
        ("Coupled2_May_DJF_RO_East", 5, (7, 8, 9), "runoff", 1, SOIL2, 2, obs_east_djf, True),
        ("SPEAR_Nov_DJF_P_91_24", 11, (1, 2, 3), "prec", 1, ["GFDL-SPEAR"], 1, obs_djf_p_day, False),
        ("SPEAR_May_DJF_P_91_24", 5, (7, 8, 9), "prec", 1, ["GFDL-SPEAR"], 1, obs_djf_p_day, False),
    ]:
        pk = v7.pack_models(nmme_store, glist, im, lds, var, tyo, minm)
        r = eval_nmme_blocked_ps(yrs_42, pk, omap, detrend_xy=det, seed=8290)
        abl[tag] = {"n": r["n"], "rpss": r["rpss"]}
        print(f"  Ablation {tag:28s}: n={r['n']} RPSS={r['rpss']['point']:+.3f} [{r['rpss']['ci_lo']:+.3f},{r['rpss']['ci_hi']:+.3f}]")

    # Hybrid ASO CPC Soil + 7-Mod Nov P exact 95% CIs (Table 4 missing CIs!) + Coupled-3 Hybrid
    hyb_cis = {}
    for gname, glist, minm in [("MME7_NovP", ALL7, 3), ("Hydro3_NovP", HYDRO3, 2)]:
        pkp = v7.pack_models(nmme_store, glist, 11, (1, 2, 3), "prec", 1, minm)
        pmap = {y: float(np.mean([float(np.mean(a)) for _, a in ents])) for y, ents in pkp.items()}
        for tname, tmap in [("HCDN6", obs_hcdn6_djf), ("East", obs_east_djf)]:
            ys = np.array([y for y in yrs_42 if y in pmap and y in aso_cpc_gmsm and y in tmap], int)
            X = np.column_stack([[aso_cpc_gmsm[y] for y in ys], [pmap[y] for y in ys]])
            yv = np.array([tmap[y] for y in ys], float)
            rd = v2.evaluate_blocked_cv_v2(ys, X, yv, regime="detrended_xy", n_boot=5000)
            re = v2.evaluate_causal_expanding_cv(ys, X, yv, n_boot=5000)
            hyb_cis[f"{gname}__{tname}"] = {
                "det": exact_ps_bootstrap_rpss(np.array(rd["oof_years"]), np.array(rd["oof_y"]), np.array(rd["oof_proba"]), seed=8295)["rpss"],
                "exp_const": exact_ps_bootstrap_rpss(np.array(re["oof_years"]), np.array(re["oof_y"]), np.array(re["oof_proba"]), seed=8296)["rpss"],
                "exp_lin": eval_ordinal_causal_linear_cv(ys, X, yv, test_start=1998, seed=8297)["rpss"],
            }
            h = hyb_cis[f"{gname}__{tname}"]
            print(f"  Hybrid {gname}__{tname:5s}: det={h['det']['point']:+.3f} [{h['det']['ci_lo']:+.3f},{h['det']['ci_hi']:+.3f}] | expC={h['exp_const']['point']:+.3f} [{h['exp_const']['ci_lo']:+.3f},{h['exp_const']['ci_hi']:+.3f}] | expL={h['exp_lin']['point']:+.3f}")
    abl["hybrid_exact_cis"] = hyb_cis

    # Staged NMME Gulf SST predictability vs ERA5 Gulf SST (Nov-L1 and May-L3)
    obs_gulf_djf = smap(era5_hydro["gulf_sst_C"], "DJF")
    gulf_pred = {}
    for ltag, im, lds in [("Nov_L1", 11, (1, 2, 3)), ("May_L3", 5, (7, 8, 9))]:
        sub = {}
        for m in ALL7:
            pm = v7.get_model_seas(nmme_store, m, im, lds, "gulf_sst", 1)
            ys = np.array([y for y in yrs_42 if y in pm and y in obs_gulf_djf], int)
            if len(ys) >= 15:
                fg = np.array([float(np.mean(pm[y])) for y in ys])
                og = np.array([obs_gulf_djf[y] for y in ys])
                # Also detrended r(fcst Gulf, obs Gulf) since Gulf SST warms!
                t = ys - np.mean(ys)
                fg_d = fg - np.polyval(np.polyfit(t, fg, 1), t)
                og_d = og - np.polyval(np.polyfit(t, og, 1), t)
                sub[m] = {"n": int(len(ys)), "r_raw": round(float(np.corrcoef(fg, og)[0, 1]), 3),
                          "r_det": round(float(np.corrcoef(fg_d, og_d)[0, 1]), 3)}
        gulf_pred[ltag] = sub
    abl["nmme_gulf_sst_predictability"] = gulf_pred
    print("  NMME Gulf SST predictability (r_det vs ERA5 DJF Gulf SST):",
          {lt: {m: v["r_det"] for m, v in d.items()} for lt, d in gulf_pred.items()})
    p2["staged_nmme_ablations"] = abl
    res["r2_p2_fdr_emos_ablations"] = p2

    # =========================================================================
    # R2-P3: UNPACKED TABLE 5 (EXACT PRE-TARGET FROZEN BASELINES, FULL RPS/RPSref/CIs)
    #        + DECOUPLED OBS LINEAR NORMAL FOR GFDL-SPEAR + CAUSAL LINEAR T2m ALL SEASONS
    # =========================================================================
    print("\n--- R2-P3: Unpacked Table 5, Decoupled Linear Normals & All-Season T2m ---")
    p3: dict[str, Any] = {}

    pk_spear_jja = v7.pack_models(nmme_store, ["GFDL-SPEAR"], 5, (1, 2, 3), "tref", 0, 1)
    pk_mme7_jja = v7.pack_models(nmme_store, ALL7, 5, (1, 2, 3), "tref", 0, 3)

    # Decoupled 1983..t-2 ERA5 linear normal for GFDL-SPEAR (2001-2024 & 2009-2023) + damped (0.5x) check
    p3["spear_decoupled_linear_2001_2024"] = eval_nmme_decoupled_linear(pk_spear_jja, obs_jja_t_era5, obs_start=1983, model_start=1991, test_start=2001, test_end=2024, damped_weight=1.0, seed=8601)
    p3["spear_decoupled_linear_2009_2023"] = eval_nmme_decoupled_linear(pk_spear_jja, obs_jja_t_era5, obs_start=1983, model_start=1991, test_start=2009, test_end=2023, damped_weight=1.0, seed=8602)
    p3["spear_decoupled_damped05_2001_2024"] = eval_nmme_decoupled_linear(pk_spear_jja, obs_jja_t_era5, obs_start=1983, model_start=1991, test_start=2001, test_end=2024, damped_weight=0.5, seed=8603)
    for k in ("spear_decoupled_linear_2001_2024", "spear_decoupled_linear_2009_2023", "spear_decoupled_damped05_2001_2024"):
        d = p3[k]
        print(f"  {k:34s}: RPSS={d['rpss']['point']:+.3f} [{d['rpss']['ci_lo']:+.3f},{d['rpss']['ci_hi']:+.3f}] RPS={d['rps_mean']:.3f}/{d['rps_ref_mean']:.3f} cnt={d['test_class_counts']}")

    # Unpacked Table 5 exact rows (with explicit frozen baseline period + exact RPS/RPSref/CI/counts for EVERY regime!)
    t5_unpacked = {}
    for label, pk, tmap, tstart, f_end, ts, te in [
        ("MME7_JJA_09_23", pk_mme7_jja, obs_jja_t_era5, 1983, 2007, 2009, 2023),
        ("MME7_JJA_98_24", pk_mme7_jja, obs_jja_t_era5, 1983, 1996, 1998, 2024),
        ("SPEAR_JJA_01_24", pk_spear_jja, obs_jja_t_era5, 1991, 1999, 2001, 2024),
    ]:
        sub = {"frozen_baseline": f"{tstart}-{f_end}"}
        for rname, nmode in [("fixed_frozen", "frozen"), ("rolling25", "rolling25"), ("expanding_const", "expanding_const"), ("expanding_linear", "expanding_linear")]:
            r = v7.eval_nmme_causal_normal_regime(pk, tmap, normal_mode=nmode, train_start=tstart, train_end_frozen=f_end, test_start=ts, test_end=te, n_boot=5000, seed=8620)
            st = exact_ps_bootstrap_rpss(r["_oof_years"], r["_oof_y"], r["_oof_p"], seed=8620)
            sub[rname] = st
        t5_unpacked[label] = sub
        print(f"  Table 5 {label:16s} (frz {tstart}-{f_end}): " +
              " | ".join(f"{rn[:4]}={sub[rn]['rpss']['point']:+.3f}[{sub[rn]['rpss']['ci_lo']:+.2f},{sub[rn]['rpss']['ci_hi']:+.2f}]/{sub[rn]['test_class_counts']}"
                         for rn in ("fixed_frozen", "rolling25", "expanding_const", "expanding_linear")))

    # Causal Expanding Linear EMOS on DJF, MAM, SON 7-Model NMME T2m (Table 6 Row 7!)
    t2m_other = {}
    for tag, im, tyo, tmap in [
        ("DJF_T_MME5_1998_2024", 11, 1, obs_djf_t_era5),
        ("MAM_T_MME7_1998_2024", 2, 0, obs_mam_t_era5),
        ("SON_T_MME7_1998_2024", 8, 0, obs_son_t_era5),
    ]:
        glist = CORE5 if "MME5" in tag else ALL7
        pk = v7.pack_models(nmme_store, glist, im, (1, 2, 3), "tref", tyo, 3)
        sub = {}
        for nm in ("expanding_const", "expanding_linear"):
            r = v7.eval_nmme_causal_normal_regime(pk, tmap, normal_mode=nm, train_start=1983, test_start=1998, test_end=2024, n_boot=5000, seed=8650)
            sub[nm] = exact_ps_bootstrap_rpss(r["_oof_years"], r["_oof_y"], r["_oof_p"], seed=8650)
        t2m_other[tag] = sub
        print(f"  Table 6 Row 7 {tag:22s}: expC={sub['expanding_const']['rpss']['point']:+.3f} [{sub['expanding_const']['rpss']['ci_lo']:+.2f},{sub['expanding_const']['rpss']['ci_hi']:+.2f}] | "
              f"expLin={sub['expanding_linear']['rpss']['point']:+.3f} [{sub['expanding_linear']['rpss']['ci_lo']:+.2f},{sub['expanding_linear']['rpss']['ci_hi']:+.2f}]")
    p3["table5_unpacked"] = t5_unpacked
    p3["t2m_other_seasons_causal_linear"] = t2m_other
    res["r2_p3_table5_and_adaptive_normals"] = p3

    # =========================================================================
    # R2-P4: CAUSAL & FROZEN BINARY REV (HCDN-6 & EAST) + 3-CAT RESERVOIR UTILITY
    # =========================================================================
    print("\n--- R2-P4: Causal & Frozen REV (HCDN-6 + East) & 3-Cat Reservoir Utility ---")
    p4: dict[str, Any] = {}
    rev_regimes: dict[str, Any] = {}

    for tname, tcol in [("HCDN6", "r_hcdn6_avail_aw_mm_day"), ("East", "r_east_aw_mm_day")]:
        ym = smap(usgs[tcol], "DJF")
        lq = {y: smap(usgs[tcol], "SON")[y - 1] for y in range(1983, 2025)}
        yv = np.array([ym[y] for y in yrs_42], float)
        for sname, x2 in [("ONI_CPC_Soil", son_cpc_gmsm), ("ONI_ERA5_Soil", son_era5_soil), ("ONI_Q", lq)]:
            X = np.column_stack([[son_oni[y] for y in yrs_42], [x2[y] for y in yrs_42]])
            r_frz = v2.evaluate_blocked_cv_v2(yrs_42, X, yv, regime="frozen", n_boot=5000)
            r_det = v2.evaluate_blocked_cv_v2(yrs_42, X, yv, regime="detrended_xy", n_boot=5000)
            r_exp = v2.evaluate_causal_expanding_cv(yrs_42, X, yv, n_boot=5000)
            rev_regimes[f"{tname}__{sname}__frozen"] = exact_ps_bootstrap_rpss(np.array(r_frz["oof_years"]), np.array(r_frz["oof_y"]), np.array(r_frz["oof_proba"]), seed=8701, include_rev=True)
            rev_regimes[f"{tname}__{sname}__detrended"] = exact_ps_bootstrap_rpss(np.array(r_det["oof_years"]), np.array(r_det["oof_y"]), np.array(r_det["oof_proba"]), seed=8702, include_rev=True)
            rev_regimes[f"{tname}__{sname}__causal_exp_const"] = exact_ps_bootstrap_rpss(np.array(r_exp["oof_years"]), np.array(r_exp["oof_y"]), np.array(r_exp["oof_proba"]), seed=8703, include_rev=True)
            rev_regimes[f"{tname}__{sname}__causal_exp_lin"] = eval_ordinal_causal_linear_cv(yrs_42, X, yv, test_start=1998, seed=8704, include_rev=True)

        # Coupled-3 Nov->DJF runoff under Frozen, Detrended, and Causal Expanding (Const & Lin)
        pk_h3 = v7.pack_models(nmme_store, HYDRO3, 11, (1, 2, 3), "runoff", 1, 2)
        rev_regimes[f"{tname}__Nov1_Coupled3_RO__frozen"] = eval_nmme_blocked_ps(yrs_42, pk_h3, ym, detrend_xy=False, seed=8710, include_rev=True)
        rev_regimes[f"{tname}__Nov1_Coupled3_RO__detrended"] = eval_nmme_blocked_ps(yrs_42, pk_h3, ym, detrend_xy=True, seed=8711, include_rev=True)
        r_c3_ec = v7.eval_nmme_causal_normal_regime(pk_h3, ym, normal_mode="expanding_const", train_start=1983, test_start=1998, test_end=2024, n_boot=5000, seed=8712)
        rev_regimes[f"{tname}__Nov1_Coupled3_RO__causal_exp_const"] = exact_ps_bootstrap_rpss(r_c3_ec["_oof_years"], r_c3_ec["_oof_y"], r_c3_ec["_oof_p"], seed=8712, include_rev=True)
        r_c3_el = v7.eval_nmme_causal_normal_regime(pk_h3, ym, normal_mode="expanding_linear", train_start=1983, test_start=1998, test_end=2024, n_boot=5000, seed=8713)
        rev_regimes[f"{tname}__Nov1_Coupled3_RO__causal_exp_lin"] = exact_ps_bootstrap_rpss(r_c3_el["_oof_years"], r_c3_el["_oof_y"], r_c3_el["_oof_p"], seed=8713, include_rev=True)

    # Also Oct-1 CFSv2 DJF P (Frozen) for Fig. 3a reliability diagram consistency!
    pk_cfs_oct = v7.pack_models(nmme_store, ["NCEP-CFSv2"], 10, (2, 3, 4), "prec", 1, 1)
    rev_regimes["Daymet_DJF_P__Oct1_CFSv2__frozen"] = eval_nmme_blocked_ps(yrs_42, pk_cfs_oct, obs_djf_p_day, detrend_xy=False, seed=8720, include_rev=True)

    for k, d in rev_regimes.items():
        if "__frozen" in k or "__causal_exp_const" in k:
            dr = d["dry_rev_80"]; wr = d["wet_rev_80"]; u3 = d["reservoir_3cat"]
            print(f"  REV {k:42s}: RPSS={d['rpss']['point']:+.3f} | dry iREV80={dr['integrated_pos_rev']:.3f} CI>0={dr['sig_pos_cl_range']} | wet CI>0={wr['sig_pos_cl_range']} | 3cat={u3['rev_3cat']:+.3f} [{u3['ci_lo']:+.2f},{u3['ci_hi']:+.2f}] (L={u3['mean_loss_fcst']:.3f}/{u3['mean_loss_clim']:.3f}/{u3['mean_loss_perf']:.3f})")

    p4["rev_and_3cat_by_regime"] = rev_regimes
    res["r2_p4_causal_rev_and_3cat"] = p4

    res["metadata"]["elapsed_sec"] = round(time.time() - t0, 1)
    out_path = OUT_DIR / "v8_r2_addendum.json"
    out_path.write_text(json.dumps(v7.strip_priv(res), indent=2))
    print(f"\nDONE! Wrote {out_path} in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
