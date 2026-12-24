#!/usr/bin/env python3
"""Reproduce atmospheric teleconnection CV, Lead-0 winter NAO 2x2 factorial
ablation, trailing-window vs. causal expanding linear-trend normal benchmarks,
non-stationarity audits, and ERA5 boundary-free sensitivity checks.

Writes: ../results/atmospheric_and_normals_summary.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verification_core import (
    CUSTOM_WINDOWS,
    DAYMET_CSV,
    ERA5_EXACT_CSV,
    ERA5_HYDRO_CSV,
    NAO_TXT,
    ONI_TXT,
    OUT_DIR,
    SEASONS,
    USGS_EXPANDED_CSV,
    USGS_SITES,
    bh_fdr,
    build_additional_usgs_composites,
    compute_seasonal_map,
    compute_window_map,
    evaluate_blocked_cv_v2,
    evaluate_prospective_normal_regime,
    gap_respecting_block_indices,
    load_monthly_csv,
    paired_bootstrap_diff,
    parse_oni_cpc,
    parse_psl_matrix,
    run_c3_boundary_audit,
    shift_season,
    strip_oof,
)


def main() -> int:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n_boot = 5000

    era5_exact = load_monthly_csv(ERA5_EXACT_CSV)
    era5_hydro = load_monthly_csv(ERA5_HYDRO_CSV)
    daymet_cols = load_monthly_csv(DAYMET_CSV)
    usgs_cols = build_additional_usgs_composites(load_monthly_csv(USGS_EXPANDED_CSV))
    oni_cpc, oni_causal30 = parse_oni_cpc(ONI_TXT)
    nao_monthly = parse_psl_matrix(NAO_TXT)

    print(f"[{time.time()-t0:5.1f}s] Loaded staged observational datasets (8 USGS gauges + ERA5 + Daymet + ONI/NAO).")

    summary: dict[str, Any] = {
        "metadata": {
            "version": "v3_public_operational_atmospheric_and_normals",
            "n_boot": n_boot,
            "bootstrap": "gap_respecting_moving_block (no circular wrap, no gap bridging)",
            "stat_model": "L2_ordinal_proportional_odds_logistic (purged 5-fold inner blocked CV, inner-fold scaling)",
            "reference_clim": "exact_uniform_terciles_(1/3,1/3,1/3)",
            "emos_dynamical": "M_i_and_spread_aware_Normal_Quantile_EMOS_b_ge_0_exact_b0_invariance",
            "box_area_km2": 361497.0,
            "tva_watershed_km2": 105930.0,
            "box_to_tva_ratio": 3.41,
        },
        "c3_boundary_audit": run_c3_boundary_audit(era5_exact, era5_hydro),
        "nonstationarity_audit": {},
        "c1_nao_factorial_and_normals": {},
        "c1_all_seasons_normal_lag_bias": {},
        "blocked_cv_atmospheric": {},
        "c7_oni_causal30_check": {},
        "blocked_cv_era5_runoff": {},
        "c3_boundary_free_sensitivity": {},
    }

    # =========================================================================
    # A. Non-Stationarity Audit (ERA5, Daymet, ERA5_Hydro, + ALL 8 USGS Gauges & Composites) [C2]
    # =========================================================================
    def _audit_series(monthly_map: dict[tuple[int, int], float], seas: str) -> dict[str, Any]:
        s = compute_seasonal_map(monthly_map, seas, 1983, 2024)
        yrs = np.asarray(sorted(s), dtype=np.int64)
        vals = np.asarray([s[int(y)] for y in yrs], dtype=np.float64)
        slope, _ = np.polyfit(yrs.astype(float), vals, 1)
        # Bootstrap CI for decadal slope
        rng_s = np.random.default_rng(2040)
        bidx = gap_respecting_block_indices(yrs, 2, 2000, rng_s)
        sl_b = []
        for row in bidx:
            yb = yrs[row].astype(float)
            vb = vals[row]
            if np.std(yb) > 1e-8:
                sl_b.append(float(np.polyfit(yb, vb, 1)[0] * 10.0))
        slo_lo, slo_hi = np.percentile(sl_b, [2.5, 97.5])
        early = vals[yrs <= 2007]
        late = vals[(yrs >= 2009) & (yrs <= 2023)]
        q1, q2 = np.percentile(early, [100.0 / 3.0, 200.0 / 3.0])
        lab = np.where(late < q1, 0, np.where(late > q2, 2, 1))
        return {
            "n_total": int(len(yrs)),
            "n_early": int(len(early)),
            "n_late": int(len(late)),
            "early_mean_1983_2007": round(float(np.mean(early)), 4),
            "late_mean_2009_2023": round(float(np.mean(late)), 4),
            "shift_late_minus_early": round(float(np.mean(late) - np.mean(early)), 4),
            "trend_per_decade": round(float(slope * 10.0), 4),
            "trend_ci_95": [round(float(slo_lo), 4), round(float(slo_hi), 4)],
            "late_frozen_counts": np.bincount(lab, minlength=3).tolist(),
        }

    for ds_name, cols, vlist in [
        ("ERA5_Exact", era5_exact, [("precip", "tp_mm_day"), ("temp", "t2m_C")]),
        ("Daymet", daymet_cols, [("precip", "tp_mm_day"), ("temp", "t2m_C")]),
        ("ERA5_Hydro", era5_hydro, [("ro_tot", "ro_tot_mm_day"), ("ssro", "ssro_mm_day"), ("sro", "sro_mm_day"), ("soil_root", "soil_root"), ("sw4", "sw4_tva")]),
    ]:
        summary["nonstationarity_audit"][ds_name] = {
            f"{seas}_{v}": _audit_series(cols[c], seas) for seas in SEASONS for v, c in vlist
        }

    usgs_audit_targets = [(s["short"], f"r_{s['id']}_mm_day") for s in USGS_SITES] + [
        ("Comp_3Gauge_Eq", "r_3gauge_eq_mm_day"),
        ("Comp_3Gauge_AW", "r_3gauge_aw_mm_day"),
        ("Comp_HCDN6_AW", "r_hcdn6_aw_mm_day"),
        ("Comp_All8_Avail_AW", "r_all8_avail_aw_mm_day"),
        ("Subbasin_East_AW", "r_east_aw_mm_day"),
        ("Subbasin_CentralWest_AW", "r_central_west_aw_mm_day"),
    ]
    summary["nonstationarity_audit"]["USGS"] = {
        f"{seas}_{gname}": _audit_series(usgs_cols[gcol], seas)
        for seas in SEASONS for gname, gcol in usgs_audit_targets
    }
    print(f"[{time.time()-t0:5.1f}s] Completed non-stationarity audit (incl. 8 USGS gauges & ERA5 drift contrast).")

    # =========================================================================
    # B. C1: 2x2 Factorial Ablation (Multinomial vs Ordinal vs EMOS) + W=10..30 vs Expanding Linear
    # =========================================================================
    nao_djf = compute_seasonal_map(nao_monthly, "DJF", 1983, 2023)
    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        s_t = compute_seasonal_map(cols["t2m_C"], "DJF", 1983, 2023)
        s_p = compute_seasonal_map(cols["tp_mm_day"], "DJF", 1983, 2023)
        c_t = sorted(set(s_t) & set(nao_djf))
        yrs_t = np.asarray(c_t, dtype=np.int64)
        yt = np.asarray([s_t[y] for y in c_t])
        xt = np.asarray([[nao_djf[y]] for y in c_t])

        c_p = sorted(y for y in s_p if (y - 1, "SON") in oni_cpc)
        yrs_p = np.asarray(c_p, dtype=np.int64)
        yp = np.asarray([s_p[y] for y in c_p])
        xp = np.asarray([[oni_cpc[(y - 1, "SON")]] for y in c_p])

        # 2x2 factorial for DJF Lead-0 NAO -> T2m across all 3 model specifications (consistent 1-yr purge!)
        fact: dict[str, Any] = {}
        for mkind in ("multinomial", "ordinal", "emos"):
            fact[mkind] = {
                "FF_FrozenNorm_FrozenModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="frozen", model_mode="frozen", model_kind=mkind, purge_years=1, n_boot=n_boot),
                "FR_FrozenNorm_RollingModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="frozen", model_mode="rolling", model_kind=mkind, window_years=25, purge_years=1, n_boot=n_boot),
                "RF_RollingNorm_FrozenModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="rolling", model_mode="frozen", model_kind=mkind, window_years=25, purge_years=1, n_boot=n_boot),
                "RR_RollingNorm_RollingModel": evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="rolling", model_mode="rolling", model_kind=mkind, window_years=25, purge_years=1, n_boot=n_boot),
            }

        # Window sweep W in {10, 15, 20, 25, 30} + Static Detrend vs Causal Expanding Linear-Trend (Ordinal!)
        sweep_nao, sweep_oni = {}, {}
        for W in (10, 15, 20, 25, 30):
            sweep_nao[f"rolling_W{W}"] = evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="rolling", model_mode="rolling", model_kind="ordinal", window_years=W, purge_years=1, n_boot=n_boot)
            sweep_oni[f"rolling_W{W}"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="rolling", model_mode="rolling", model_kind="ordinal", window_years=W, purge_years=1, n_boot=n_boot)

        sweep_nao["frozen_1983_2007"] = fact["ordinal"]["FF_FrozenNorm_FrozenModel"]
        sweep_nao["static_detrend_1983_2007"] = evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="static_detrend", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot)
        sweep_nao["causal_expanding_linear"] = evaluate_prospective_normal_regime(yrs_t, xt, yt, normal_mode="expanding_linear", model_mode="expanding", model_kind="ordinal", purge_years=1, n_boot=n_boot)

        sweep_oni["frozen_1983_2007"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="frozen", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot)
        sweep_oni["static_detrend_1983_2007"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="static_detrend", model_mode="frozen", model_kind="ordinal", purge_years=1, n_boot=n_boot)
        sweep_oni["causal_expanding_linear"] = evaluate_prospective_normal_regime(yrs_p, xp, yp, normal_mode="expanding_linear", model_mode="expanding", model_kind="ordinal", purge_years=1, n_boot=n_boot)

        summary["c1_nao_factorial_and_normals"][ds_name] = {
            "corr_all_1983_2023": round(float(np.corrcoef(xt[:, 0], yt)[0, 1]), 4),
            "corr_train_le2007": round(float(np.corrcoef(xt[yrs_t <= 2007, 0], yt[yrs_t <= 2007])[0, 1]), 4),
            "corr_test_ge2009": round(float(np.corrcoef(xt[yrs_t >= 2009, 0], yt[yrs_t >= 2009])[0, 1]), 4),
            "factorial_2x2_djf_nao_lead0": fact,
            "normal_sweep_djf_nao_lead0_ordinal": sweep_nao,
            "normal_sweep_djf_oni_precip_lead1_ordinal": sweep_oni,
        }

        # Aggregate 60-season-year lag-bias count check (2009-2023 x 4 seasons) for T2m & Precip
        lag_blk: dict[str, Any] = {}
        for var, col in [("temp", "t2m_C"), ("precip", "tp_mm_day")]:
            tot_counts = {k: np.zeros(3, dtype=int) for k in ("frozen", "rolling_W10", "rolling_W15", "rolling_W20", "rolling_W25", "rolling_W30", "expanding_linear")}
            for seas in SEASONS:
                s_map = compute_seasonal_map(cols[col], seas, 1983, 2023)
                syrs = np.asarray(sorted(s_map), dtype=np.int64)
                svals = np.asarray([s_map[int(y)] for y in syrs], dtype=float)
                for i, ty in enumerate(syrs):
                    if not (2009 <= ty <= 2023):
                        continue
                    # Frozen
                    mf = syrs <= 2007
                    qf1, qf2 = np.percentile(svals[mf], [100 / 3, 200 / 3])
                    tot_counts["frozen"][0 if svals[i] < qf1 else (2 if svals[i] > qf2 else 1)] += 1
                    # Rolling W (purged [t-W-1, t-2])
                    for W in (10, 15, 20, 25, 30):
                        mr = (syrs >= ty - W - 1) & (syrs <= ty - 2)
                        qr1, qr2 = np.percentile(svals[mr], [100 / 3, 200 / 3])
                        tot_counts[f"rolling_W{W}"][0 if svals[i] < qr1 else (2 if svals[i] > qr2 else 1)] += 1
                    # Causal expanding linear trend (purged <= t-2)
                    me = syrs <= ty - 2
                    sl, ic = np.polyfit(syrs[me].astype(float), svals[me], 1)
                    an = svals - (sl * syrs.astype(float) + ic)
                    qe1, qe2 = np.percentile(an[me], [100 / 3, 200 / 3])
                    tot_counts["expanding_linear"][0 if an[i] < qe1 else (2 if an[i] > qe2 else 1)] += 1
            lag_blk[var] = {k: v.tolist() for k, v in tot_counts.items()}
        summary["c1_all_seasons_normal_lag_bias"][ds_name] = lag_blk

    print(f"[{time.time()-t0:5.1f}s] Completed C1 2x2 factorial & W=10..30 / causal linear-trend normal benchmarks.")

    # =========================================================================
    # C. Atmospheric Blocked CV (All 4 Seasons x Leads 1..4, Ordinal Logistic + BH-FDR + Causal ONI Check)
    # =========================================================================
    nao_seas_cache = {s: compute_seasonal_map(nao_monthly, s, 1980, 2025) for s in SEASONS}
    sw_root_cache = {s: compute_seasonal_map(era5_hydro["soil_root"], s, 1980, 2025) for s in SEASONS}
    sw4_cache = {s: compute_seasonal_map(era5_hydro["sw4_tva"], s, 1980, 2025) for s in SEASONS}

    for ds_name, cols in [("ERA5", era5_exact), ("Daymet", daymet_cols)]:
        summary["blocked_cv_atmospheric"][ds_name] = {}
        pers_cache = {
            (var, s): compute_seasonal_map(cols[col], s, 1980, 2024)
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")] for s in SEASONS
        }
        fdr_keys, fdr_p1, fdr_p2 = [], [], []
        for seas in SEASONS:
            for var, col in [("precip", "tp_mm_day"), ("temp", "t2m_C")]:
                y_ser = compute_seasonal_map(cols[col], seas, 1983, 2024)
                for lead in (1, 2, 3, 4):
                    yrs_l, xm_l, xp_l, y_l = [], [], [], []
                    for ty in sorted(y_ser):
                        iy, iseas = shift_season(seas, ty, lead)
                        if (iy, iseas) not in oni_cpc or iy not in nao_seas_cache[iseas] or iy not in pers_cache[(var, iseas)]:
                            continue
                        yrs_l.append(ty)
                        xm_l.append([oni_cpc[(iy, iseas)] if var == "precip" else nao_seas_cache[iseas][iy]])
                        xp_l.append([pers_cache[(var, iseas)][iy]])
                        y_l.append(y_ser[ty])
                    yrs_a = np.asarray(yrs_l, dtype=np.int64)
                    y_a = np.asarray(y_l, dtype=np.float64)
                    Xm = np.asarray(xm_l, dtype=np.float64)
                    Xp = np.asarray(xp_l, dtype=np.float64)
                    for reg in ("frozen", "detrended_xy"):
                        k = f"{seas}_{var}_L{lead}_{reg}"
                        rm = evaluate_blocked_cv_v2(yrs_a, Xm, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=(lead == 1 or (seas == "DJF" and var == "precip")))
                        rp = evaluate_blocked_cv_v2(yrs_a, Xp, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                        summary["blocked_cv_atmospheric"][ds_name][k] = {
                            "n": int(len(yrs_a)),
                            "main_predictor": "ONI" if var == "precip" else "NAO",
                            "ordinal_main": strip_oof(rm),
                            "ordinal_persistence": strip_oof(rp),
                            "main_vs_persistence": paired_bootstrap_diff(yrs_a, np.array(rm["oof_y"]), np.array(rm["oof_proba"]), np.array(rp["oof_proba"]), np.array(rm["oof_ref"]), n_boot=n_boot),
                        }
                        if reg == "detrended_xy":
                            fdr_keys.append(k)
                            fdr_p1.append(rm["rpss"]["p_one_sided"])
                            fdr_p2.append(rm["rpss"]["p_two_sided"])
        q1s, q2s = bh_fdr(fdr_p1), bh_fdr(fdr_p2)
        for k, q1, q2 in zip(fdr_keys, q1s, q2s):
            summary["blocked_cv_atmospheric"][ds_name][k]["bh_fdr_m32"] = {"rpss_q_one": q1, "rpss_q_two": q2}

    # C7: Strictly causal trailing-30yr Niño-3.4 vs centered CPC ONI sensitivity check on DJF Precip & USGS DJF Q
    for lbl, m_map in [
        ("ERA5_DJF_Precip_L1", era5_exact["tp_mm_day"]),
        ("Daymet_DJF_Precip_L1", daymet_cols["tp_mm_day"]),
        ("USGS_HCDN6_AW_DJF_Q_L1", usgs_cols["r_hcdn6_aw_mm_day"]),
    ]:
        s_map = compute_seasonal_map(m_map, "DJF", 1983, 2024)
        common = sorted(y for y in s_map if (y - 1, "SON") in oni_cpc and (y - 1, "SON") in oni_causal30)
        ya = np.asarray(common, dtype=np.int64)
        yv = np.asarray([s_map[y] for y in common])
        x_cpc = np.asarray([[oni_cpc[(y - 1, "SON")]] for y in common])
        x_c30 = np.asarray([[oni_causal30[(y - 1, "SON")]] for y in common])
        r_cpc = evaluate_blocked_cv_v2(ya, x_cpc, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        r_c30 = evaluate_blocked_cv_v2(ya, x_c30, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        summary["c7_oni_causal30_check"][lbl] = {
            "r_cpc_vs_causal30": round(float(np.corrcoef(x_cpc[:, 0], x_c30[:, 0])[0, 1]), 5),
            "cpc_oni_rpss": r_cpc["rpss"],
            "causal30_nino34_rpss": r_c30["rpss"],
        }
    print(f"[{time.time()-t0:5.1f}s] Completed atmospheric CV + BH-FDR + causal trailing-30yr ONI check.")

    # =========================================================================
    # D. ERA5 Runoff Blocked CV (4 Seasons x 3 Vars x 4 Leads, Ordinal + Symmetric Detrend + BH-FDR)
    # =========================================================================
    runoff_vars = [("ro_tot", "ro_tot_mm_day"), ("ssro", "ssro_mm_day"), ("sro", "sro_mm_day")]
    runoff_cache = {(v, s): compute_seasonal_map(era5_hydro[c], s, 1980, 2025) for v, c in runoff_vars for s in SEASONS}
    ro_fdr_keys, ro_soil_p1, ro_comb_p1, ro_comb_p2, ro_vsoni_p, ro_vspers_p = [], [], [], [], [], []
    for seas in SEASONS:
        for var, col in runoff_vars:
            y_ser = compute_seasonal_map(era5_hydro[col], seas, 1983, 2024)
            for lead in (1, 2, 3, 4):
                yrs_l, xo_l, xs_l, xb_l, xp_l, y_l = [], [], [], [], [], []
                for ty in sorted(y_ser):
                    iy, iseas = shift_season(seas, ty, lead)
                    if (iy, iseas) not in oni_cpc or iy not in sw_root_cache[iseas] or iy not in sw4_cache[iseas] or iy not in runoff_cache[(var, iseas)]:
                        continue
                    yrs_l.append(ty)
                    xo_l.append([oni_cpc[(iy, iseas)]])
                    xs_l.append([sw_root_cache[iseas][iy], sw4_cache[iseas][iy]])
                    xb_l.append([oni_cpc[(iy, iseas)], sw_root_cache[iseas][iy], sw4_cache[iseas][iy]])
                    xp_l.append([runoff_cache[(var, iseas)][iy]])
                    y_l.append(y_ser[ty])
                yrs_a = np.asarray(yrs_l, dtype=np.int64)
                y_a = np.asarray(y_l, dtype=np.float64)
                Xo, Xs, Xb, Xp = np.asarray(xo_l), np.asarray(xs_l), np.asarray(xb_l), np.asarray(xp_l)
                for reg in ("frozen", "detrended_xy"):
                    k = f"{seas}_{var}_L{lead}_{reg}"
                    inc_rev = (lead == 1)
                    ro = evaluate_blocked_cv_v2(yrs_a, Xo, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    rs = evaluate_blocked_cv_v2(yrs_a, Xs, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    rb = evaluate_blocked_cv_v2(yrs_a, Xb, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=inc_rev)
                    rp = evaluate_blocked_cv_v2(yrs_a, Xp, y_a, regime=reg, model_kind="ordinal", n_boot=n_boot, include_rev=False)
                    p_oni = paired_bootstrap_diff(yrs_a, np.array(rb["oof_y"]), np.array(rb["oof_proba"]), np.array(ro["oof_proba"]), np.array(rb["oof_ref"]), n_boot=n_boot)
                    p_pers = paired_bootstrap_diff(yrs_a, np.array(rb["oof_y"]), np.array(rb["oof_proba"]), np.array(rp["oof_proba"]), np.array(rb["oof_ref"]), n_boot=n_boot)
                    summary["blocked_cv_era5_runoff"][k] = {
                        "n": int(len(yrs_a)),
                        "oni_only": strip_oof(ro),
                        "soil_only": strip_oof(rs),
                        "oni_plus_soil": strip_oof(rb),
                        "prob_persistence": strip_oof(rp),
                        "oni_soil_vs_oni": p_oni,
                        "oni_soil_vs_persistence": p_pers,
                    }
                    if reg == "detrended_xy":
                        ro_fdr_keys.append(k)
                        ro_soil_p1.append(rs["rpss"]["p_one_sided"])
                        ro_comb_p1.append(rb["rpss"]["p_one_sided"])
                        ro_comb_p2.append(rb["rpss"]["p_two_sided"])
                        ro_vsoni_p.append(p_oni["p_two_sided"])
                        ro_vspers_p.append(p_pers["p_two_sided"])
    qs1, qc1, qc2, qvo, qvp = bh_fdr(ro_soil_p1), bh_fdr(ro_comb_p1), bh_fdr(ro_comb_p2), bh_fdr(ro_vsoni_p), bh_fdr(ro_vspers_p)
    for k, a, b, c, d, e in zip(ro_fdr_keys, qs1, qc1, qc2, qvo, qvp):
        summary["blocked_cv_era5_runoff"][k]["bh_fdr_m48"] = {
            "soil_q_one": a, "oni_soil_q_one": b, "oni_soil_q_two": c, "vs_oni_q_two": d, "vs_pers_q_two": e
        }

    # C3 Boundary-Free Sensitivity Check (Sep-Oct vs SON for DJF; Mar-Apr vs MAM for JJA)
    so_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["SO_prev"], 1980, 2025)
    so_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["SO_prev"], 1980, 2025)
    son_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["SON_prev"], 1980, 2025)
    son_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["SON_prev"], 1980, 2025)
    ma_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["MA_curr"], 1980, 2025)
    ma_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["MA_curr"], 1980, 2025)
    mam_swr = compute_window_map(era5_hydro["soil_root"], CUSTOM_WINDOWS["MAM_curr"], 1980, 2025)
    mam_sw4 = compute_window_map(era5_hydro["sw4_tva"], CUSTOM_WINDOWS["MAM_curr"], 1980, 2025)

    for tag, seas, m_map, w_full, w_bf in [
        ("ERA5_DJF_ro_tot", "DJF", era5_hydro["ro_tot_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("ERA5_DJF_ssro", "DJF", era5_hydro["ssro_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("ERA5_JJA_ssro", "JJA", era5_hydro["ssro_mm_day"], (mam_swr, mam_sw4), (ma_swr, ma_sw4)),
        ("USGS_HCDN6_AW_DJF", "DJF", usgs_cols["r_hcdn6_aw_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("USGS_3Gauge_AW_DJF", "DJF", usgs_cols["r_3gauge_aw_mm_day"], (son_swr, son_sw4), (so_swr, so_sw4)),
        ("USGS_HCDN6_AW_JJA", "JJA", usgs_cols["r_hcdn6_aw_mm_day"], (mam_swr, mam_sw4), (ma_swr, ma_sw4)),
    ]:
        ym = compute_seasonal_map(m_map, seas, 1983, 2024)
        yrs = sorted(y for y in ym if y in w_full[0] and y in w_bf[0])
        ya = np.asarray(yrs, dtype=np.int64)
        yv = np.asarray([ym[y] for y in yrs])
        xf = np.asarray([[w_full[0][y], w_full[1][y]] for y in yrs])
        xb = np.asarray([[w_bf[0][y], w_bf[1][y]] for y in yrs])
        rf = evaluate_blocked_cv_v2(ya, xf, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        rb = evaluate_blocked_cv_v2(ya, xb, yv, regime="detrended_xy", model_kind="ordinal", n_boot=n_boot, include_rev=False)
        summary["c3_boundary_free_sensitivity"][tag] = {
            "n": len(yrs),
            "full_3mo_soil_rpss": rf["rpss"],
            "boundary_free_2mo_soil_rpss": rb["rpss"],
        }

    print(f"[{time.time()-t0:5.1f}s] Completed ERA5 runoff CV + BH-FDR + C3 boundary-free sensitivity.")


    out_path = OUT_DIR / "atmospheric_and_normals_summary.json"
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"[{time.time()-t0:5.1f}s] Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
