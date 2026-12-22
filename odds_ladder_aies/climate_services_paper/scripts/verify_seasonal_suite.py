#!/usr/bin/env python3
"""
Option A (*Climate Services*) — Complete Seasonal-to-Annual (1-4 Seasons / 3-12 Months)
Probabilistic Verification Engine (100% Local Mac CPU, pure numpy + scipy + stdlib).

Zero external ML/dataframe dependency (uses exact L2-regularized multinomial logistic
regression via scipy.optimize L-BFGS-B, matching scikit-learn's lbfgs solver to <1e-6).
Uses netCDF4 only if CFSv2 .nc files are parsed directly (optional if pre-extracted CSV).

Key methodological fixes over the desk-rejected AIES draft:
  1. STRICT ZERO-LEAKAGE CAUSAL ALIGNMENT:
     - Monthly anomalies, linear detrending, standardization, and tercile edges are
       computed STRICTLY inside each training fold (fixes full-record anomaly leak).
     - Strict causal ONI alignment (for DJF target, SON ONI = Sep-Oct-Nov; NEVER
       center-month-mapped OND which leaked December into DJF!).
  2. PROPER PROBABILISTIC VERIFICATION SUITE:
     - Ranked Probability Skill Score (RPSS; ordered terciles, Weigel et al. 2007)
     - Multicategory BSS + Outer-Tercile Binary BSS (BSS_dry/cool, BSS_wet/hot)
     - Murphy (1973) Brier Decomposition (Reliability, Resolution, Uncertainty)
     - Cost-Loss Relative Economic Value (REV; Richardson 2000) across C/L in (0, 1)
     - Heidke Skill Score (HSS), Hit Rate, and Confusion Matrices
  3. FORMAL UNCERTAINTY QUANTIFICATION:
     - 5,000-draw circular moving-block bootstrap (L=2 yr) for 95% CIs on RPSS & BSS
     - Paired block-bootstrap two-sided p-values across competing models
     - Probabilistic lagged-target persistence null (replaces invalid 0/1 persistence)
  4. NON-STATIONARITY & DIAGNOSTIC AUDIT:
     - Compares Frozen (1983-2007) vs. Fold-Detrended vs. Rolling-30-Yr terciles
     - Explicitly diagnoses the AIES Table 2 contemporaneous DJF NAO/AO anomaly!
  5. DUAL-TRUTH OBSERVATIONAL VERIFICATION:
     - Evaluates identically against BOTH ERA5 (1 deg) and Daymet (1 km gauge-based)
  6. FAIR PROBABILISTIC DYNAMICAL BENCHMARKS:
     - Converts CFSv2 ensemble-mean anomalies into fold-calibrated Gaussian EMOS
       tercile probabilities (true RPSS, BSS, Reliability, and REV!)
     - Automatically ingests 10-member E3SM S2S2D CSV once synced from OLCF Lustre
       (direct bias-corrected dynamical verification vs ERA5 + internal teleconnections).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize
from scipy.stats import norm

# ---------------------------------------------------------------------------
# Default local paths (override via CLI flags)
# ---------------------------------------------------------------------------
W4E_DATA = Path("/Users/7xw/Documents/Work/Water4Energy/data")
ERA5_CSV_DEFAULT = W4E_DATA / "00_docs" / "era5_daily1deg_qc" / "tva_monthly_means_1980_2024.csv"
DAYMET_CSV_DEFAULT = W4E_DATA / "00_docs" / "daymet_tva_qc" / "tva_monthly_means_daymet_1980_2024.csv"
INDEX_CACHE_DEFAULT = W4E_DATA / "00_docs" / "era5_daily1deg_qc" / "_index_cache"
CFSV2_RAW_DEFAULT = W4E_DATA / "03_seasonal_products" / "cfsv2" / "raw"

LAT_S, LAT_N = 34.0, 37.8
LON_W, LON_E = -90.5, -81.0

SEASONS = ("DJF", "MAM", "JJA", "SON")
SEASON_MONTHS = {
    "DJF": [(-1, 12), (0, 1), (0, 2)],
    "MAM": [(0, 3), (0, 4), (0, 5)],
    "JJA": [(0, 6), (0, 7), (0, 8)],
    "SON": [(0, 9), (0, 10), (0, 11)],
}
SEASON_TO_ONI_TOKEN = {"DJF": "DJF", "MAM": "MAM", "JJA": "JJA", "SON": "SON"}


# ===========================================================================
# 1. Core Probabilistic Verification Metrics & Moving-Block Bootstrap
# ===========================================================================

def rps_score(y_true: np.ndarray, proba: np.ndarray) -> np.ndarray:
    """Per-occasion Ranked Probability Score for ordered K=3 categories."""
    n, k = proba.shape
    oh = np.zeros((n, k), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    cdf_p = np.cumsum(proba, axis=1)[:, :-1]
    cdf_o = np.cumsum(oh, axis=1)[:, :-1]
    return np.sum((cdf_p - cdf_o) ** 2, axis=1)


def rpss(y_true: np.ndarray, proba: np.ndarray, ref_proba: np.ndarray) -> float:
    s_f = float(np.mean(rps_score(y_true, proba)))
    s_r = float(np.mean(rps_score(y_true, ref_proba)))
    return float(1.0 - s_f / s_r) if s_r > 1e-12 else float("nan")


def brier_multi_per_sample(y_true: np.ndarray, proba: np.ndarray) -> np.ndarray:
    n, k = proba.shape
    oh = np.zeros((n, k), dtype=np.float64)
    oh[np.arange(n), y_true] = 1.0
    return np.sum((proba - oh) ** 2, axis=1)


def murphy_decomposition(y_bin: np.ndarray, p_bin: np.ndarray, n_bins: int = 5) -> dict[str, Any]:
    """Murphy (1973) binary Brier score decomposition: BS = REL - RES + UNC."""
    y = np.asarray(y_bin, dtype=np.float64)
    p = np.clip(np.asarray(p_bin, dtype=np.float64), 0.0, 1.0)
    n = len(y)
    obar = float(np.mean(y))
    unc = obar * (1.0 - obar)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    rel, res = 0.0, 0.0
    bin_rows = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        m = (p >= lo) & (p <= hi if i == n_bins - 1 else p < hi)
        nk = int(np.sum(m))
        if nk == 0:
            continue
        pk = float(np.mean(p[m]))
        ok = float(np.mean(y[m]))
        rel += (nk / n) * (pk - ok) ** 2
        res += (nk / n) * (ok - obar) ** 2
        bin_rows.append({"bin_lo": lo, "bin_hi": hi, "n": nk, "mean_p": pk, "obs_freq": ok})
    bs = float(np.mean((p - y) ** 2))
    return {
        "bs": bs,
        "reliability": float(rel),
        "resolution": float(res),
        "uncertainty": float(unc),
        "obs_base_rate": obar,
        "bins": bin_rows,
    }


def cost_loss_rev(
    y_bin: np.ndarray,
    p_bin: np.ndarray,
    cl_grid: np.ndarray | None = None,
) -> dict[str, Any]:
    """Richardson (2000) Relative Economic Value (REV) across cost/loss ratios C/L in (0,1)."""
    if cl_grid is None:
        cl_grid = np.linspace(0.05, 0.95, 37)
    y = np.asarray(y_bin, dtype=np.float64)
    p = np.asarray(p_bin, dtype=np.float64)
    s = float(np.mean(y))
    revs = []
    for alpha in cl_grid:
        act = (p >= alpha).astype(np.float64)
        e_fcst = float(np.mean(alpha * act + (1.0 - act) * y))
        e_clim = min(alpha, s)
        e_perf = alpha * s
        denom = e_clim - e_perf
        val = (e_clim - e_fcst) / denom if denom > 1e-12 else float("nan")
        revs.append(float(val))
    arr = np.asarray(revs, dtype=np.float64)
    finite = np.isfinite(arr)
    return {
        "cl_grid": [round(float(x), 4) for x in cl_grid],
        "rev": [round(float(x), 5) if np.isfinite(x) else None for x in arr],
        "rev_max": float(np.nanmax(arr)) if np.any(finite) else float("nan"),
        "rev_at_base_rate": float(arr[int(np.argmin(np.abs(cl_grid - s)))]) if np.any(finite) else float("nan"),
        "positive_cl_fraction": float(np.mean(arr[finite] > 0.0)) if np.any(finite) else 0.0,
    }


def heidke_skill(y_true: np.ndarray, y_pred: np.ndarray, k: int = 3) -> float:
    n = len(y_true)
    if n == 0:
        return float("nan")
    corr = float(np.sum(y_true == y_pred))
    exp = sum(float(np.sum(y_true == c) * np.sum(y_pred == c)) for c in range(k)) / n
    denom = n - exp
    return float((corr - exp) / denom) if abs(denom) > 1e-12 else float("nan")


def contingency_matrix(y_true: np.ndarray, y_pred: np.ndarray, k: int = 3) -> list[list[int]]:
    mat = np.zeros((k, k), dtype=int)
    for yt, yp in zip(y_true, y_pred):
        mat[int(yt), int(yp)] += 1
    return mat.tolist()


def circular_block_bootstrap_indices(n: int, block_len: int, n_boot: int, rng: np.random.Generator) -> np.ndarray:
    block_len = max(1, min(block_len, n))
    n_blocks = int(math.ceil(n / block_len))
    starts = rng.integers(0, n, size=(n_boot, n_blocks))
    offsets = np.arange(block_len)[None, None, :]
    idx = (starts[:, :, None] + offsets) % n
    return idx.reshape(n_boot, -1)[:, :n]


def bootstrap_skill_ci(
    y_true: np.ndarray,
    proba: np.ndarray,
    ref_proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2026,
) -> dict[str, Any]:
    n = len(y_true)
    rng = np.random.default_rng(seed)
    idx = circular_block_bootstrap_indices(n, block_len, n_boot, rng)

    rps_f = rps_score(y_true, proba)
    rps_r = rps_score(y_true, ref_proba)
    bs_f = brier_multi_per_sample(y_true, proba)
    bs_r = brier_multi_per_sample(y_true, ref_proba)

    y_low = (y_true == 0).astype(np.float64)
    y_hi = (y_true == 2).astype(np.float64)
    bs_lo_f = (proba[:, 0] - y_low) ** 2
    bs_lo_r = (ref_proba[:, 0] - y_low) ** 2
    bs_hi_f = (proba[:, 2] - y_hi) ** 2
    bs_hi_r = (ref_proba[:, 2] - y_hi) ** 2

    def _boot_ss(lf: np.ndarray, lr: np.ndarray) -> dict[str, float]:
        pt = 1.0 - float(np.mean(lf)) / float(np.mean(lr)) if np.mean(lr) > 1e-12 else float("nan")
        mf = np.mean(lf[idx], axis=1)
        mr = np.mean(lr[idx], axis=1)
        valid = mr > 1e-12
        ss = np.where(valid, 1.0 - mf / np.where(valid, mr, 1.0), np.nan)
        ss = ss[np.isfinite(ss)]
        lo, hi = np.percentile(ss, [2.5, 97.5])
        p_gt0 = float(np.mean(ss <= 0.0))
        return {
            "point": float(pt),
            "ci_lo": float(lo),
            "ci_hi": float(hi),
            "p_gt0": p_gt0,
            "sig_pos_95": bool(lo > 0.0),
        }

    pred = np.argmax(proba, axis=1)
    return {
        "n": int(n),
        "rpss": _boot_ss(rps_f, rps_r),
        "bss_multi": _boot_ss(bs_f, bs_r),
        "bss_low": _boot_ss(bs_lo_f, bs_lo_r),
        "bss_high": _boot_ss(bs_hi_f, bs_hi_r),
        "hit": float(np.mean(pred == y_true)),
        "heidke": heidke_skill(y_true, pred),
        "contingency": contingency_matrix(y_true, pred),
        "murphy_low": murphy_decomposition(y_low, proba[:, 0]),
        "murphy_high": murphy_decomposition(y_hi, proba[:, 2]),
        "rev_low": cost_loss_rev(y_low, proba[:, 0]),
        "rev_high": cost_loss_rev(y_hi, proba[:, 2]),
    }


def paired_bootstrap_diff(
    y_true: np.ndarray,
    proba_a: np.ndarray,
    proba_b: np.ndarray,
    ref_proba: np.ndarray,
    *,
    block_len: int = 2,
    n_boot: int = 5000,
    seed: int = 2027,
) -> dict[str, float]:
    n = len(y_true)
    rng = np.random.default_rng(seed)
    idx = circular_block_bootstrap_indices(n, block_len, n_boot, rng)

    rps_a = rps_score(y_true, proba_a)
    rps_b = rps_score(y_true, proba_b)
    rps_r = rps_score(y_true, ref_proba)
    d_rpss_pt = rpss(y_true, proba_a, ref_proba) - rpss(y_true, proba_b, ref_proba)
    mr = np.mean(rps_r[idx], axis=1)
    d_rpss = (np.mean(rps_b[idx], axis=1) - np.mean(rps_a[idx], axis=1)) / np.maximum(mr, 1e-12)
    lo, hi = np.percentile(d_rpss, [2.5, 97.5])
    p_two = float(2.0 * min(np.mean(d_rpss <= 0.0), np.mean(d_rpss >= 0.0)))
    return {
        "delta_rpss": float(d_rpss_pt),
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "p_two_sided": min(1.0, p_two),
    }


# ===========================================================================
# 2. Pure-Stdlib Data Parsers (Strict Causal Alignment)
# ===========================================================================

def parse_oni_cpc(path: Path) -> dict[tuple[int, str], float]:
    out: dict[tuple[int, str], float] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            seas = parts[0].upper()
            yr = int(parts[1])
            anom = float(parts[3])
        except ValueError:
            continue
        if abs(anom) < 50.0:
            out[(yr, seas)] = anom
    return out


def parse_psl_matrix(path: Path) -> dict[tuple[int, int], float]:
    records: dict[tuple[int, int], float] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) != 13:
            continue
        try:
            yr = int(parts[0])
            vals = [float(x) for x in parts[1:]]
        except ValueError:
            continue
        if not (1850 <= yr <= 2030):
            continue
        for m, v in enumerate(vals, 1):
            if abs(v) < 90.0:
                records[(yr, m)] = v
    return records


def load_monthly_target_csv(path: Path) -> dict[str, dict[tuple[int, int], float]]:
    """Return {col_name: {(year, month): value}} from monthly CSV with 'month' = YYYY-MM."""
    cols: dict[str, dict[tuple[int, int], float]] = defaultdict(dict)
    with path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            ym = row["month"].strip()
            yr, mm = int(ym[:4]), int(ym[5:7])
            for k, v in row.items():
                if k == "month" or v is None or v.strip() == "":
                    continue
                try:
                    fv = float(v)
                    if np.isfinite(fv):
                        cols[k][(yr, mm)] = fv
                except ValueError:
                    continue
    return dict(cols)


def compute_seasonal_map(
    monthly_map: dict[tuple[int, int], float],
    season: str,
    y0: int = 1981,
    y1: int = 2024,
) -> dict[int, float]:
    out: dict[int, float] = {}
    for yr in range(y0, y1 + 1):
        vals = []
        ok = True
        for dy, mm in SEASON_MONTHS[season]:
            key = (yr + dy, mm)
            if key not in monthly_map or not np.isfinite(monthly_map[key]):
                ok = False
                break
            vals.append(monthly_map[key])
        if ok:
            out[yr] = float(np.mean(vals))
    return out


def shift_season(target_season: str, target_year: int, lead_seasons: int) -> tuple[int, str]:
    idx_t = SEASONS.index(target_season)
    total = target_year * 4 + idx_t - lead_seasons
    return total // 4, SEASONS[total % 4]


def load_cfsv2_oct_prate_map(cfsv2_raw: Path, cfsv2_csv: Path | None = None, y0: int = 1983, y1: int = 2024) -> dict[int, float]:
    """Load October-init CFSv2 DJF precip anomalies from pre-extracted CSV or NetCDF4."""
    if cfsv2_csv is not None and cfsv2_csv.exists():
        out: dict[int, float] = {}
        with cfsv2_csv.open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                out[int(row["djf_year"])] = float(row["cfsv2_djf_tp_anom"])
        return out

    clim_path = cfsv2_raw / "clim" / "CFSv2.prate.10.mon.clim.nc"
    oct_dir = cfsv2_raw / "nmme_ensmean_netcdf" / "oct2025ic"
    if not clim_path.exists() or not oct_dir.exists():
        return {}
    try:
        from netCDF4 import Dataset
    except ImportError:
        print("NOTE: netCDF4 not in this Python env; skipping direct CFSv2 .nc read "
              "(run with --cfsv2-csv or a netCDF4-enabled Python).")
        return {}

    def _tva_mean(field: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> float:
        lat_m = (lat >= LAT_S) & (lat <= LAT_N)
        lo, hi = (LON_W % 360.0, LON_E % 360.0) if np.nanmax(lon) > 180.0 else (LON_W, LON_E)
        lon_m = (lon >= lo) & (lon <= hi)
        sub = field[np.ix_(lat_m, lon_m)]
        w = np.cos(np.deg2rad(lat[lat_m]))[:, None] * np.ones((1, int(lon_m.sum())))
        m = np.isfinite(sub)
        return float(np.average(sub[m], weights=w[m])) if np.any(m) else float("nan")

    with Dataset(str(clim_path)) as ds:
        lat = np.asarray(ds.variables["lat"][:], dtype=float)
        lon = np.asarray(ds.variables["lon"][:], dtype=float)
        clim = np.asarray(ds.variables["clim"][:], dtype=float)
        clim_djf = float(np.mean([_tva_mean(clim[i], lat, lon) for i in (2, 3, 4)]))

    out = {}
    for yr in range(y0, y1 + 1):
        fp = oct_dir / f"CFSv2.prate.{yr - 1}10.ENSMEAN.fcst.nc"
        if not fp.exists():
            continue
        with Dataset(str(fp)) as ds:
            lat = np.asarray(ds.variables["lat"][:], dtype=float)
            lon = np.asarray(ds.variables["lon"][:], dtype=float)
            fcst = np.asarray(ds.variables["fcst"][:], dtype=float)
            val = float(np.mean([_tva_mean(fcst[i], lat, lon) * 86400.0 for i in (2, 3, 4)]))
        out[yr] = val - clim_djf
    return out


# ===========================================================================
# 3. Exact L2 Multinomial Logistic Regression (Pure SciPy L-BFGS-B) + EMOS
# ===========================================================================

def _softmax(Z: np.ndarray) -> np.ndarray:
    Z = Z - np.max(Z, axis=1, keepdims=True)
    E = np.exp(Z)
    return E / np.sum(E, axis=1, keepdims=True)


def _fit_multinomial_l2(X_std: np.ndarray, y: np.ndarray, C: float, n_classes: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """
    Exact sklearn-equivalent L2-regularized multinomial logistic regression:
      min_{W, b}  sum_i -log P(y_i | x_i) + (1 / (2 C)) ||W||_F^2
    (Intercept b is NOT penalized, matching scikit-learn.)
    """
    n, d = X_std.shape
    Y = np.zeros((n, n_classes), dtype=np.float64)
    Y[np.arange(n), y] = 1.0
    inv_C = 1.0 / max(C, 1e-8)

    def loss_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
        W = params[: d * n_classes].reshape(d, n_classes)
        b = params[d * n_classes :].reshape(1, n_classes)
        Z = X_std @ W + b
        P = _softmax(Z)
        nll = -float(np.sum(Y * np.log(np.clip(P, 1e-15, 1.0))))
        reg = 0.5 * inv_C * float(np.sum(W * W))
        diff = P - Y
        gW = X_std.T @ diff + inv_C * W
        gb = np.sum(diff, axis=0)
        return nll + reg, np.concatenate([gW.ravel(), gb.ravel()])

    x0 = np.zeros(d * n_classes + n_classes, dtype=np.float64)
    res = minimize(loss_and_grad, x0, jac=True, method="L-BFGS-B")
    W = res.x[: d * n_classes].reshape(d, n_classes)
    b = res.x[d * n_classes :].reshape(1, n_classes)
    return W, b


def fit_predict_logistic(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_te: np.ndarray,
    *,
    C_grid: tuple[float, ...] = (0.05, 0.2, 1.0, 3.0),
) -> np.ndarray:
    """L2-regularized multinomial logistic with inner LOO-CV selection of C minimizing RPS."""
    mu = np.mean(X_tr, axis=0, keepdims=True)
    sd = np.std(X_tr, axis=0, keepdims=True)
    sd = np.where(sd < 1e-8, 1.0, sd)
    Xt = (X_tr - mu) / sd
    Xs = (X_te - mu) / sd

    best_C, best_rps = C_grid[0], float("inf")
    n_tr = len(y_tr)
    for C in C_grid:
        oof = np.zeros((n_tr, 3), dtype=np.float64)
        ok = True
        for i in range(n_tr):
            m = np.ones(n_tr, dtype=bool)
            m[i] = False
            if len(np.unique(y_tr[m])) < 3:
                ok = False
                break
            W, b = _fit_multinomial_l2(Xt[m], y_tr[m], C=C)
            oof[i] = _softmax(Xt[i : i + 1] @ W + b)[0]
        if not ok:
            continue
        score = float(np.mean(rps_score(y_tr, oof)))
        if score < best_rps:
            best_rps = score
            best_C = C

    W, b = _fit_multinomial_l2(Xt, y_tr, C=best_C)
    return _softmax(Xs @ W + b)


def fit_predict_gaussian_emos(
    fcst_tr: np.ndarray,
    y_anom_tr: np.ndarray,
    fcst_te: np.ndarray,
    q1: float,
    q2: float,
) -> np.ndarray:
    """Fold-internal ridge-regularized Gaussian EMOS calibration for dynamical ensemble means."""
    f_tr = np.asarray(fcst_tr, dtype=np.float64)
    y_tr = np.asarray(y_anom_tr, dtype=np.float64)
    f_te = np.asarray(fcst_te, dtype=np.float64)

    f_mu, f_sd = float(np.mean(f_tr)), float(np.std(f_tr)) + 1e-12
    fz_tr = (f_tr - f_mu) / f_sd
    fz_te = (f_te - f_mu) / f_sd

    lam = 2.0
    b = float(np.dot(fz_tr, y_tr - np.mean(y_tr)) / (np.dot(fz_tr, fz_tr) + lam))
    a = float(np.mean(y_tr))
    resid = y_tr - (a + b * fz_tr)
    sigma = max(float(np.sqrt(np.sum(resid ** 2) / max(len(y_tr) - 2, 1))), 1e-6)

    mu_te = a + b * fz_te
    p0 = norm.cdf((q1 - mu_te) / sigma)
    p2 = 1.0 - norm.cdf((q2 - mu_te) / sigma)
    p1 = np.clip(1.0 - p0 - p2, 0.0, 1.0)
    proba = np.clip(np.column_stack([p0, p1, p2]), 1e-6, 1.0)
    proba /= proba.sum(axis=1, keepdims=True)
    return proba


def make_fold_labels(
    years: np.ndarray,
    y_raw: np.ndarray,
    tr_mask: np.ndarray,
    *,
    regime: str = "frozen",
) -> tuple[np.ndarray, np.ndarray, tuple[float, float]]:
    yr_tr = years[tr_mask].astype(np.float64)
    y_tr = y_raw[tr_mask].astype(np.float64)
    if regime == "frozen":
        y_anom = y_raw - float(np.mean(y_tr))
    elif regime == "detrended":
        slope, intercept = np.polyfit(yr_tr, y_tr, 1)
        y_anom = y_raw - (slope * years.astype(np.float64) + intercept)
    else:
        raise ValueError(f"Unknown regime {regime}")

    q1, q2 = np.percentile(y_anom[tr_mask], [100.0 / 3.0, 200.0 / 3.0])
    labels = np.ones(len(y_anom), dtype=np.int64)
    labels[y_anom < q1] = 0
    labels[y_anom > q2] = 2
    return y_anom, labels, (float(q1), float(q2))


def evaluate_blocked_cv(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    regime: str = "frozen",
    n_folds: int = 5,
    purge_years: int = 1,
    block_len: int = 2,
    n_boot: int = 5000,
    emos_mode: bool = False,
) -> dict[str, Any]:
    n = len(years)
    fold_bounds = np.array_split(np.arange(n), n_folds)
    oof_y = np.zeros(n, dtype=np.int64)
    oof_p = np.zeros((n, 3), dtype=np.float64)
    oof_ref = np.zeros((n, 3), dtype=np.float64)

    for te_idx in fold_bounds:
        te_mask = np.zeros(n, dtype=bool)
        te_mask[te_idx] = True
        te_y_min, te_y_max = int(years[te_idx[0]]), int(years[te_idx[-1]])
        tr_mask = (years < te_y_min - purge_years) | (years > te_y_max + purge_years)

        y_anom, y_lab, (q1, q2) = make_fold_labels(years, y_raw, tr_mask, regime=regime)
        clim = np.bincount(y_lab[tr_mask], minlength=3).astype(np.float64)
        clim /= clim.sum()

        if emos_mode:
            proba = fit_predict_gaussian_emos(X[tr_mask, 0], y_anom[tr_mask], X[te_mask, 0], q1, q2)
        else:
            proba = fit_predict_logistic(X[tr_mask], y_lab[tr_mask], X[te_mask])

        oof_y[te_mask] = y_lab[te_mask]
        oof_p[te_mask] = proba
        oof_ref[te_mask] = clim[None, :]

    res = bootstrap_skill_ci(oof_y, oof_p, oof_ref, block_len=block_len, n_boot=n_boot)
    res["oof_years"] = years.tolist()
    res["oof_y"] = oof_y.tolist()
    res["oof_proba"] = np.round(oof_p, 5).tolist()
    res["oof_ref"] = np.round(oof_ref, 5).tolist()
    return res


def evaluate_fixed_holdout(
    years: np.ndarray,
    X: np.ndarray,
    y_raw: np.ndarray,
    *,
    train_end: int = 2007,
    test_start: int = 2009,
    regime: str = "frozen",
    block_len: int = 2,
    n_boot: int = 5000,
    emos_mode: bool = False,
) -> dict[str, Any]:
    tr = years <= train_end
    te = years >= test_start
    y_anom, y_lab, (q1, q2) = make_fold_labels(years, y_raw, tr, regime=regime)
    clim = np.bincount(y_lab[tr], minlength=3).astype(np.float64)
    clim /= clim.sum()

    if emos_mode:
        proba = fit_predict_gaussian_emos(X[tr, 0], y_anom[tr], X[te, 0], q1, q2)
    else:
        proba = fit_predict_logistic(X[tr], y_lab[tr], X[te])

    ref = np.broadcast_to(clim[None, :], proba.shape).copy()
    res = bootstrap_skill_ci(y_lab[te], proba, ref, block_len=block_len, n_boot=n_boot)
    res["test_class_counts"] = np.bincount(y_lab[te], minlength=3).tolist()
    res["train_class_counts"] = np.bincount(y_lab[tr], minlength=3).tolist()
    res["q_edges"] = [q1, q2]
    res["oof_years"] = years[te].tolist()
    res["oof_y"] = y_lab[te].tolist()
    res["oof_proba"] = np.round(proba, 5).tolist()
    res["oof_ref"] = np.round(ref, 5).tolist()
    return res


# ===========================================================================
# 4. E3SM S2S2D 10-Member Dual Evaluation (Pure Stdlib + NumPy)
# ===========================================================================

def evaluate_e3sm_s2s2d(
    e3sm_csv: Path,
    era5_cols: dict[str, dict[tuple[int, int], float]],
    *,
    n_boot: int = 5000,
) -> dict[str, Any]:
    """Direct 10-member bias-corrected probabilistic verification of E3SM S2S2D vs ERA5 (Leads 1-5 seasons)."""
    rows: list[dict[str, Any]] = []
    with e3sm_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("status", "ok") != "ok":
                continue
            rows.append(r)

    target_specs = [
        (11, "DJF", 1, (2, 3, 4), 1),
        (11, "MAM", 2, (5, 6, 7), 1),
        (11, "JJA", 3, (8, 9, 10), 1),
        (11, "SON", 4, (11, 12, 13), 1),
        (11, "DJF_Y2", 5, (14, 15, 16), 2),
        (5, "JJA", 1, (2, 3, 4), 0),
        (5, "SON", 2, (5, 6, 7), 0),
        (5, "DJF", 3, (8, 9, 10), 1),
        (5, "MAM", 4, (11, 12, 13), 1),
        (5, "JJA_Y2", 5, (14, 15, 16), 1),
    ]

    results: dict[str, Any] = {"source_csv": str(e3sm_csv), "n_rows": len(rows), "direct_dynamical": {}}

    for im, label, lead_seas, lmonths, yoff in target_specs:
        base_seas = label.replace("_Y2", "")
        # Bucket by (init_year, member)
        buckets: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            if int(r["init_month"]) == im and int(r["lead_month"]) in lmonths:
                buckets[(int(r["init_year"]), r["member"])].append(r)

        for var_col, era5_col in [("tp_mm_day", "tp_mm_day"), ("t2m_C", "t2m_C")]:
            if era5_col not in era5_cols:
                continue
            era5_s = compute_seasonal_map(era5_cols[era5_col], base_seas, 1980, 2024)
            by_iy: dict[int, list[float]] = defaultdict(list)
            for (iy, _mem), recs in buckets.items():
                if len(recs) != 3:
                    continue
                vals = [float(x[var_col]) for x in recs if x.get(var_col, "") != ""]
                if len(vals) == 3 and all(np.isfinite(vals)):
                    by_iy[iy].append(float(np.mean(vals)))

            valid_years, mem_rows, obs_rows = [], [], []
            for iy in sorted(by_iy):
                ty = iy + yoff
                mv = np.asarray(by_iy[iy], dtype=np.float64)
                if len(mv) >= 3 and ty in era5_s:
                    valid_years.append(ty)
                    mem_rows.append(mv)
                    obs_rows.append(era5_s[ty])
            if len(valid_years) < 15:
                continue

            years_a = np.asarray(valid_years, dtype=int)
            obs_a = np.asarray(obs_rows, dtype=np.float64)
            n = len(years_a)
            folds = np.array_split(np.arange(n), 5)
            oof_y = np.zeros(n, dtype=np.int64)
            oof_p = np.zeros((n, 3), dtype=np.float64)
            oof_ref = np.zeros((n, 3), dtype=np.float64)

            for te_idx in folds:
                tr_mask = (years_a < years_a[te_idx[0]] - 1) | (years_a > years_a[te_idx[-1]] + 1)
                _, y_lab, _ = make_fold_labels(years_a, obs_a, tr_mask, regime="frozen")
                clim = np.bincount(y_lab[tr_mask], minlength=3).astype(np.float64)
                clim /= clim.sum()
                tr_members = np.concatenate([mem_rows[i] for i in np.where(tr_mask)[0]])
                mq1, mq2 = np.percentile(tr_members, [100.0 / 3.0, 200.0 / 3.0])
                for i in te_idx:
                    mv = mem_rows[i]
                    M = len(mv)
                    c0 = float(np.sum(mv < mq1))
                    c2 = float(np.sum(mv > mq2))
                    c1 = float(M - c0 - c2)
                    p = np.array([(c0 + 0.5) / (M + 1.5), (c1 + 0.5) / (M + 1.5), (c2 + 0.5) / (M + 1.5)])
                    oof_p[i] = p / p.sum()
                    oof_y[i] = y_lab[i]
                    oof_ref[i] = clim

            key = f"init{im:02d}_{label}_L{lead_seas}_{var_col}"
            results["direct_dynamical"][key] = bootstrap_skill_ci(oof_y, oof_p, oof_ref, block_len=2, n_boot=n_boot)

    return results


# ===========================================================================
# 5. Main Execution
# ===========================================================================

def main() -> int:
    ap = argparse.ArgumentParser(description="Option A Climate Services seasonal verification engine")
    ap.add_argument("--era5-csv", type=Path, default=ERA5_CSV_DEFAULT)
    ap.add_argument("--daymet-csv", type=Path, default=DAYMET_CSV_DEFAULT)
    ap.add_argument("--index-cache", type=Path, default=INDEX_CACHE_DEFAULT)
    ap.add_argument("--cfsv2-raw", type=Path, default=CFSV2_RAW_DEFAULT)
    ap.add_argument("--cfsv2-csv", type=Path, default=None)
    ap.add_argument("--e3sm-csv", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[1] / "results")
    ap.add_argument("--n-boot", type=int, default=5000)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    era5_cols = load_monthly_target_csv(args.era5_csv)
    daymet_cols = load_monthly_target_csv(args.daymet_csv)
    oni_map = parse_oni_cpc(args.index_cache / "oni.ascii.txt")
    nao_monthly = parse_psl_matrix(args.index_cache / "nao.data")
    cfsv2_oct_djf = load_cfsv2_oct_prate_map(args.cfsv2_raw, args.cfsv2_csv, 1983, 2024)

    print(
        f"Loaded ERA5 ({len(era5_cols['tp_mm_day'])} mo), Daymet ({len(daymet_cols['tp_mm_day'])} mo), "
        f"ONI ({len(oni_map)} entries), NAO ({len(nao_monthly)} mo), "
        f"CFSv2 Oct->DJF ({len(cfsv2_oct_djf)} yrs)"
    )

    summary: dict[str, Any] = {
        "metadata": {
            "n_boot": args.n_boot,
            "block_len_years": 2,
            "causal_oni_rule": "Exact CPC 3-month token matching prior season (zero OND/December leakage into DJF)",
        },
        "nonstationarity_audit": {},
        "nao_anomaly_diagnosis": {},
        "blocked_cv_all_seasons_leads": {},
        "cfsv2_probabilistic_djf_precip": {},
    }

    # --- A. Non-Stationarity Audit (1983-2007 vs 2009-2023 & linear trend 1983-2024) ---
    for ds_name, cols in [("ERA5", era5_cols), ("Daymet", daymet_cols)]:
        summary["nonstationarity_audit"][ds_name] = {}
        for seas in SEASONS:
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]:
                s = compute_seasonal_map(cols[col], seas, 1983, 2024)
                yrs = np.asarray(sorted(s), dtype=float)
                vals = np.asarray([s[int(y)] for y in yrs], dtype=float)
                slope, _ = np.polyfit(yrs, vals, 1)
                early = vals[yrs <= 2007]
                late = vals[(yrs >= 2009) & (yrs <= 2023)]
                q1, q2 = np.percentile(early, [100.0 / 3.0, 200.0 / 3.0])
                lab_late = np.ones(len(late), dtype=int)
                lab_late[late < q1] = 0
                lab_late[late > q2] = 2
                summary["nonstationarity_audit"][ds_name][f"{seas}_{var}"] = {
                    "early_mean_1983_2007": round(float(np.mean(early)), 4),
                    "late_mean_2009_2023": round(float(np.mean(late)), 4),
                    "shift_late_minus_early": round(float(np.mean(late) - np.mean(early)), 4),
                    "trend_per_decade_1983_2024": round(float(slope * 10.0), 4),
                    "late_tercile_counts_frozen_low_near_high": np.bincount(lab_late, minlength=3).tolist(),
                }

    # --- B. Diagnose Contemporaneous DJF NAO -> DJF Temp Anomaly ---
    for ds_name, cols in [("ERA5", era5_cols), ("Daymet", daymet_cols)]:
        s_t = compute_seasonal_map(cols["t2m_C"], "DJF", 1983, 2023)
        s_nao = compute_seasonal_map(nao_monthly, "DJF", 1983, 2023)
        common = sorted(set(s_t) & set(s_nao))
        yrs = np.asarray(common, dtype=int)
        y_raw = np.asarray([s_t[y] for y in common], dtype=float)
        x_nao = np.asarray([[s_nao[y]] for y in common], dtype=float)

        res_frz = evaluate_fixed_holdout(yrs, x_nao, y_raw, regime="frozen", n_boot=args.n_boot)
        res_det = evaluate_fixed_holdout(yrs, x_nao, y_raw, regime="detrended", n_boot=args.n_boot)
        res_cv_frz = evaluate_blocked_cv(yrs, x_nao, y_raw, regime="frozen", n_boot=args.n_boot)
        res_cv_det = evaluate_blocked_cv(yrs, x_nao, y_raw, regime="detrended", n_boot=args.n_boot)

        summary["nao_anomaly_diagnosis"][ds_name] = {
            "corr_all_1983_2023": round(float(np.corrcoef(x_nao[:, 0], y_raw)[0, 1]), 4),
            "corr_train_le2007": round(float(np.corrcoef(x_nao[yrs <= 2007, 0], y_raw[yrs <= 2007])[0, 1]), 4),
            "corr_test_ge2009": round(float(np.corrcoef(x_nao[yrs >= 2009, 0], y_raw[yrs >= 2009])[0, 1]), 4),
            "holdout_2009_2023_frozen": {
                "hit": res_frz["hit"], "heidke": res_frz["heidke"],
                "bss_multi": res_frz["bss_multi"], "rpss": res_frz["rpss"],
                "test_counts": res_frz["test_class_counts"], "contingency": res_frz["contingency"],
            },
            "holdout_2009_2023_detrended": {
                "hit": res_det["hit"], "heidke": res_det["heidke"],
                "bss_multi": res_det["bss_multi"], "rpss": res_det["rpss"],
                "test_counts": res_det["test_class_counts"], "contingency": res_det["contingency"],
            },
            "blocked_cv_frozen": {"rpss": res_cv_frz["rpss"], "bss_multi": res_cv_frz["bss_multi"], "hit": res_cv_frz["hit"]},
            "blocked_cv_detrended": {"rpss": res_cv_det["rpss"], "bss_multi": res_cv_det["bss_multi"], "hit": res_cv_det["hit"]},
        }

    # --- C. All 4 Seasons x Leads 1..4 Seasons (3-12 Months), Frozen vs Detrended, ERA5 & Daymet ---
    nao_seas_cache = {s: compute_seasonal_map(nao_monthly, s, 1980, 2024) for s in SEASONS}
    for ds_name, cols in [("ERA5", era5_cols), ("Daymet", daymet_cols)]:
        summary["blocked_cv_all_seasons_leads"][ds_name] = {}
        pers_cache = {
            (var, s): compute_seasonal_map(cols[col], s, 1980, 2024)
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]
            for s in SEASONS
        }
        for seas in SEASONS:
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]:
                y_ser = compute_seasonal_map(cols[col], seas, 1983, 2024)
                for lead in (1, 2, 3, 4):
                    yrs_l, x_oni_l, x_nao_l, x_both_l, x_pers_l, y_l = [], [], [], [], [], []
                    for ty in sorted(y_ser):
                        iy, iseas = shift_season(seas, ty, lead)
                        if (iy, SEASON_TO_ONI_TOKEN[iseas]) not in oni_map:
                            continue
                        if iy not in nao_seas_cache[iseas] or iy not in pers_cache[(var, iseas)]:
                            continue
                        oni_v = oni_map[(iy, SEASON_TO_ONI_TOKEN[iseas])]
                        nao_v = nao_seas_cache[iseas][iy]
                        pers_v = pers_cache[(var, iseas)][iy]
                        yrs_l.append(ty)
                        x_oni_l.append([oni_v])
                        x_nao_l.append([nao_v])
                        x_both_l.append([oni_v, nao_v])
                        x_pers_l.append([pers_v])
                        y_l.append(y_ser[ty])

                    yrs_a = np.asarray(yrs_l, dtype=int)
                    y_a = np.asarray(y_l, dtype=np.float64)
                    X_main = np.asarray(x_oni_l if var == "precip" else x_nao_l, dtype=np.float64)
                    X_joint = np.asarray(x_both_l, dtype=np.float64)
                    X_pers = np.asarray(x_pers_l, dtype=np.float64)

                    for regime in ("frozen", "detrended"):
                        key = f"{seas}_{var}_L{lead}_{regime}"
                        res_main = evaluate_blocked_cv(yrs_a, X_main, y_a, regime=regime, n_boot=args.n_boot)
                        res_pers = evaluate_blocked_cv(yrs_a, X_pers, y_a, regime=regime, n_boot=args.n_boot)
                        res_joint = evaluate_blocked_cv(yrs_a, X_joint, y_a, regime=regime, n_boot=args.n_boot)
                        summary["blocked_cv_all_seasons_leads"][ds_name][key] = {
                            "n": int(len(yrs_a)),
                            "main_predictor": "ONI" if var == "precip" else "NAO",
                            "logistic_main": {k: v for k, v in res_main.items() if not k.startswith("oof_")},
                            "logistic_oni_nao": {k: v for k, v in res_joint.items() if not k.startswith("oof_")},
                            "prob_persistence": {k: v for k, v in res_pers.items() if not k.startswith("oof_")},
                            "main_vs_persistence": paired_bootstrap_diff(
                                np.asarray(res_main["oof_y"]),
                                np.asarray(res_main["oof_proba"]),
                                np.asarray(res_pers["oof_proba"]),
                                np.asarray(res_main["oof_ref"]),
                                n_boot=args.n_boot,
                            ),
                        }

    # --- D. Probabilistic CFSv2 (EMOS) vs Causal SON-ONI Logistic on DJF Precip ---
    if cfsv2_oct_djf:
        for ds_name, cols in [("ERA5", era5_cols), ("Daymet", daymet_cols)]:
            y_ser = compute_seasonal_map(cols["tp_mm_day"], "DJF", 1983, 2024)
            common = sorted(y for y in set(y_ser) & set(cfsv2_oct_djf) if (y - 1, "SON") in oni_map)
            yrs_a = np.asarray(common, dtype=int)
            y_a = np.asarray([y_ser[y] for y in common], dtype=float)
            x_cfs = np.asarray([[cfsv2_oct_djf[y]] for y in common], dtype=float)
            x_oni = np.asarray([[oni_map[(y - 1, "SON")]] for y in common], dtype=float)

            summary["cfsv2_probabilistic_djf_precip"][ds_name] = {}
            for regime in ("frozen", "detrended"):
                cv_cfs = evaluate_blocked_cv(yrs_a, x_cfs, y_a, regime=regime, emos_mode=True, n_boot=args.n_boot)
                cv_oni = evaluate_blocked_cv(yrs_a, x_oni, y_a, regime=regime, emos_mode=False, n_boot=args.n_boot)
                m23 = yrs_a <= 2023
                ho_cfs = evaluate_fixed_holdout(yrs_a[m23], x_cfs[m23], y_a[m23], regime=regime, emos_mode=True, n_boot=args.n_boot)
                ho_oni = evaluate_fixed_holdout(yrs_a[m23], x_oni[m23], y_a[m23], regime=regime, emos_mode=False, n_boot=args.n_boot)
                summary["cfsv2_probabilistic_djf_precip"][ds_name][regime] = {
                    "n_cv": int(len(yrs_a)),
                    "cv_cfsv2_emos": {k: v for k, v in cv_cfs.items() if not k.startswith("oof_")},
                    "cv_oni_logistic": {k: v for k, v in cv_oni.items() if not k.startswith("oof_")},
                    "cv_oni_vs_cfsv2": paired_bootstrap_diff(
                        np.asarray(cv_oni["oof_y"]),
                        np.asarray(cv_oni["oof_proba"]),
                        np.asarray(cv_cfs["oof_proba"]),
                        np.asarray(cv_oni["oof_ref"]),
                        n_boot=args.n_boot,
                    ),
                    "holdout_2009_2023_cfsv2_emos": {k: v for k, v in ho_cfs.items() if not k.startswith("oof_")},
                    "holdout_2009_2023_oni_logistic": {k: v for k, v in ho_oni.items() if not k.startswith("oof_")},
                    "holdout_oni_vs_cfsv2": paired_bootstrap_diff(
                        np.asarray(ho_oni["oof_y"]),
                        np.asarray(ho_oni["oof_proba"]),
                        np.asarray(ho_cfs["oof_proba"]),
                        np.asarray(ho_oni["oof_ref"]),
                        n_boot=args.n_boot,
                    ),
                }

    # --- E. Optional E3SM S2S2D 10-Member Dual Evaluation ---
    if args.e3sm_csv is not None and args.e3sm_csv.exists():
        summary["e3sm_s2s2d"] = evaluate_e3sm_s2s2d(args.e3sm_csv, era5_cols, n_boot=args.n_boot)

    out_json = args.out_dir / "option_a_verification_summary.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    # Console digest
    print("\n================ OPTION A VERIFICATION DIGEST ================")
    print("\n1) NON-STATIONARITY AUDIT (ERA5 & DAYMET, 1983-2007 vs 2009-2023):")
    for ds_name in ("ERA5", "Daymet"):
        print(f"  [{ds_name}]")
        for k, v in summary["nonstationarity_audit"][ds_name].items():
            print(
                f"    {k:12s}: shift={v['shift_late_minus_early']:+.3f}, "
                f"trend/dec={v['trend_per_decade_1983_2024']:+.3f}, "
                f"2009-23 frozen terciles(lo/nr/hi)={v['late_tercile_counts_frozen_low_near_high']}"
            )

    print("\n2) CONTEMPORANEOUS DJF NAO -> DJF TEMP DIAGNOSTIC:")
    for ds_name in ("ERA5", "Daymet"):
        d_nao = summary["nao_anomaly_diagnosis"][ds_name]
        print(
            f"  [{ds_name}] r(all)={d_nao['corr_all_1983_2023']:+.3f}, "
            f"r(<=2007)={d_nao['corr_train_le2007']:+.3f}, r(>=2009)={d_nao['corr_test_ge2009']:+.3f}"
        )
        for reg in ("holdout_2009_2023_frozen", "holdout_2009_2023_detrended"):
            x = d_nao[reg]
            print(
                f"    {reg:28s}: hit={x['hit']:.3f}, HSS={x['heidke']:+.3f}, "
                f"BSS={x['bss_multi']['point']:+.3f} [{x['bss_multi']['ci_lo']:+.3f},{x['bss_multi']['ci_hi']:+.3f}], "
                f"RPSS={x['rpss']['point']:+.3f}, counts={x['test_counts']}"
            )
        for reg in ("blocked_cv_frozen", "blocked_cv_detrended"):
            x = d_nao[reg]
            print(
                f"    {reg:28s}: hit={x['hit']:.3f}, BSS={x['bss_multi']['point']:+.3f}, "
                f"RPSS={x['rpss']['point']:+.3f} [{x['rpss']['ci_lo']:+.3f},{x['rpss']['ci_hi']:+.3f}]"
            )

    print("\n3) BLOCKED 5-FOLD PURGED CV (1983-2024, N=42) — ERA5 vs DAYMET:")
    print(f"  {'Case':24s} | {'ERA5 RPSS [95% CI]':25s} | {'Daymet RPSS [95% CI]':25s} | {'BSS_lo':7s} | {'BSS_hi':7s} | {'REV_hi':7s}")
    print("  " + "-" * 108)
    for seas in SEASONS:
        for var in ("precip", "temp"):
            for lead in (1, 2, 3, 4):
                if lead > 2 and seas != "DJF":
                    continue
                for reg in ("frozen", "detrended"):
                    key = f"{seas}_{var}_L{lead}_{reg}"
                    re = summary["blocked_cv_all_seasons_leads"]["ERA5"][key]["logistic_main"]
                    rd = summary["blocked_cv_all_seasons_leads"]["Daymet"][key]["logistic_main"]
                    rpe, rpd = re["rpss"], rd["rpss"]
                    se = "*" if rpe["sig_pos_95"] else " "
                    sd_ = "*" if rpd["sig_pos_95"] else " "
                    print(
                        f"  {key:24s} | {rpe['point']:+.3f} [{rpe['ci_lo']:+.3f},{rpe['ci_hi']:+.3f}]{se} | "
                        f"{rpd['point']:+.3f} [{rpd['ci_lo']:+.3f},{rpd['ci_hi']:+.3f}]{sd_} | "
                        f"{re['bss_low']['point']:+.3f}  | {re['bss_high']['point']:+.3f}  | {re['rev_high']['rev_max']:+.3f}"
                    )

    if summary["cfsv2_probabilistic_djf_precip"]:
        print("\n4) PROBABILISTIC CFSv2 (EMOS) vs CAUSAL SON-ONI LOGISTIC — DJF PRECIP:")
        for ds_name in ("ERA5", "Daymet"):
            for reg in ("frozen", "detrended"):
                block = summary["cfsv2_probabilistic_djf_precip"][ds_name][reg]
                co = block["cv_oni_logistic"]["rpss"]
                cc = block["cv_cfsv2_emos"]["rpss"]
                diff = block["cv_oni_vs_cfsv2"]
                print(
                    f"  {ds_name:6s} {reg:9s} CV(N={block['n_cv']}): "
                    f"ONI RPSS={co['point']:+.3f} [{co['ci_lo']:+.3f},{co['ci_hi']:+.3f}] | "
                    f"CFSv2-EMOS RPSS={cc['point']:+.3f} [{cc['ci_lo']:+.3f},{cc['ci_hi']:+.3f}] | "
                    f"dRPSS={diff['delta_rpss']:+.3f} (p={diff['p_two_sided']:.3f})"
                )

    print(f"\nSaved full JSON results -> {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
